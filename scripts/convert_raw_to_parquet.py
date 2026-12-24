#!/usr/bin/env python
"""Convert raw OHLCV .csv/.xlsx files into one normalized UTC parquet per symbol."""

from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path

import duckdb

# Allow running this file directly (python scripts/convert_raw_to_parquet.py).
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from backend.store.schema import TF_SECONDS  # noqa: E402
from scripts._converter import normalize, readers, validate, writer  # noqa: E402
from scripts._converter.normalize import SourceZone  # noqa: E402
from scripts._converter.readers import ConverterError  # noqa: E402
from scripts._converter.validate import ValidationReport  # noqa: E402

DEFAULT_OUT_DIR = Path("output/data")
SUPPORTED_SUFFIXES = (".csv", ".xlsx")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path, help="raw .csv/.xlsx file or dir")
    parser.add_argument("--symbol", required=True, help="symbol name, e.g. XAUUSD")
    parser.add_argument("--source-tz", default="UTC", help="IANA zone of naive timestamps")
    parser.add_argument(
        "--timeframe", default="1m", choices=list(TF_SECONDS), help="expected bar size (default 1m)"
    )
    parser.add_argument("--no-header", action="store_true", help="headerless input (positional)")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR, help="output directory")
    parser.add_argument(
        "--max-drop-ratio", type=float, default=0.01, help="max dropped-row ratio (default 0.01)"
    )
    parser.add_argument("--force", action="store_true", help="proceed despite validation failure")
    return parser


def collect_input_files(path: Path) -> list[Path]:
    if path.is_dir():
        files = sorted(
            (p for p in path.iterdir() if p.is_file() and p.suffix.lower() in SUPPORTED_SUFFIXES),
            key=lambda p: p.name,
        )
        if not files:
            raise ConverterError(f"no .csv/.xlsx files in {path}")
        return files
    if not path.is_file():
        raise ConverterError(f"input not found: {path}")
    if path.suffix.lower() not in SUPPORTED_SUFFIXES:
        raise ConverterError(f"unsupported input type: {path}")
    return [path]


def _apply_dst_warning(
    report: ValidationReport, zone: SourceZone, ambiguous: int, nonexistent: int
) -> None:
    if not zone.observes_dst:
        return
    report.ambiguous_local_times = ambiguous
    report.nonexistent_local_times = nonexistent
    message = (
        f"WARN: source zone {zone.name!r} observes DST "
        f"(ambiguous_local_times={ambiguous}, nonexistent_local_times={nonexistent}); "
        "prefer a fixed-offset zone such as 'Etc/GMT-2'"
    )
    report.warnings.append(message)
    print(message, file=sys.stderr)


def _print_failure(symbol: str, report: ValidationReport) -> None:
    for warning in report.warnings:
        print(f"WARN: {warning}", file=sys.stderr)
    print(
        f"validation failed for {symbol}: rows_out={report.rows_out}/"
        f"{report.total_rows}, drop_ratio={report.drop_ratio:.6f}"
    )


def run(args: argparse.Namespace) -> int:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", args.symbol):
        raise ConverterError(f"invalid symbol: {args.symbol!r}")
    files = collect_input_files(args.input)
    zone = normalize.resolve_source_zone(args.source_tz)
    out_dir: Path = args.out_dir
    staging_root = out_dir.parent / ".staging"
    staging_dir = staging_root / args.symbol
    shutil.rmtree(staging_dir, ignore_errors=True)
    staging_dir.mkdir(parents=True, exist_ok=True)
    con = readers.open_converter_connection(out_dir.parent / ".duckdb_tmp")
    try:
        parts = readers.stage_files(con, files, staging_dir, args.no_header)
        validate.create_norm_view(con, normalize.build_norm_sql(parts))
        ambiguous, nonexistent = normalize.count_dst_anomalies(con, zone)
        timeframe_s = TF_SECONDS[args.timeframe]
        outcome = validate.run_validation(
            con,
            symbol=args.symbol,
            source_tz=zone.name,
            timeframe_s=timeframe_s,
            max_drop_ratio=args.max_drop_ratio,
            force=args.force,
        )
        report = outcome.report
        _apply_dst_warning(report, zone, ambiguous, nonexistent)
        if not outcome.ok:
            _print_failure(args.symbol, report)
            return 2
        final = writer.write_symbol_parquet(
            con,
            out_dir=out_dir,
            symbol=args.symbol,
            timeframe_s=timeframe_s,
            source_tz=zone.name,
            report=report,
        )
        print(
            f"converted {args.symbol}: {report.rows_out} rows -> {final} "
            f"(dropped={report.dropped_total}, drop_ratio={report.drop_ratio:.6f})"
        )
        return 0
    finally:
        con.close()
        shutil.rmtree(staging_dir, ignore_errors=True)
        if staging_root.exists() and not any(staging_root.iterdir()):
            staging_root.rmdir()


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return run(args)
    except (ConverterError, duckdb.Error) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
