"""End-to-end converter tests over synthetic CSV/XLSX inputs."""

from __future__ import annotations

import datetime as dt
import json
import random
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from conftest import BASE_TS, make_bars, write_csv_rows, write_xlsx_rows

from scripts.convert_raw_to_parquet import main

UTC = dt.UTC


def _convert(tmp_path: Path, source: Path, symbol: str = "XAUUSD", **extra: str) -> int:
    out_dir = tmp_path / "data"
    args = ["--input", str(source), "--symbol", symbol]
    args += ["--timeframe", extra.pop("timeframe", "1m"), "--out-dir", str(out_dir)]
    flags = {"force", "no_header"}
    for key, value in extra.items():
        flag = f"--{key.replace('_', '-')}"
        if key in flags:
            args.append(flag)
        else:
            args.extend([flag, value])
    return main(args)


def _table(tmp_path: Path, symbol: str = "XAUUSD") -> pa.Table:
    return pq.read_table(tmp_path / "data" / f"{symbol}.parquet")


def _ts(table: pa.Table) -> list[int]:
    return [int(value.timestamp()) for value in table.column("ts").to_pylist()]


def _report(tmp_path: Path, symbol: str = "XAUUSD") -> dict:
    path = tmp_path / "data" / f"{symbol}.report.json"
    return json.loads(path.read_text(encoding="utf-8"))


def test_tz_conversion_gmt_minus_2(tmp_path: Path) -> None:
    rows = make_bars(10, start=dt.datetime(2024, 1, 2, 0, 0))
    source = write_csv_rows(tmp_path / "raw.csv", rows)
    assert _convert(tmp_path, source, source_tz="Etc/GMT-2") == 0
    table = _table(tmp_path)
    expected0 = int(dt.datetime(2024, 1, 1, 22, 0, tzinfo=UTC).timestamp())
    assert _ts(table) == [expected0 + 60 * i for i in range(10)]
    meta = json.loads((tmp_path / "data" / "XAUUSD.meta.json").read_text(encoding="utf-8"))
    assert (meta["symbol"], meta["timeframe_s"], meta["rows"]) == ("XAUUSD", 60, 10)
    assert (meta["first_ts"], meta["last_ts"]) == (expected0, expected0 + 540)
    assert meta["source_tz"] == "Etc/GMT-2"
    assert meta["converter_version"] and meta["created_at"]
    report = _report(tmp_path)
    assert (report["total_rows"], report["rows_out"], report["drop_ratio"]) == (10, 10, 0.0)
    assert report["timeframe_ok"] is True


def test_schema_is_exact_and_not_null(tmp_path: Path) -> None:
    source = write_csv_rows(tmp_path / "raw.csv", make_bars(15))
    assert _convert(tmp_path, source) == 0
    schema = _table(tmp_path).schema
    assert schema.names == ["ts", "open", "high", "low", "close", "volume"]
    assert schema.field("ts").type == pa.timestamp("us", tz="UTC")
    for name in ("open", "high", "low", "close", "volume"):
        assert schema.field(name).type == pa.float64()
    for name in schema.names:
        assert schema.field(name).nullable is False


def test_column_aliases_extra_columns_ignored(tmp_path: Path) -> None:
    rows = []
    for index in range(12):
        moment = BASE_TS + dt.timedelta(minutes=index)
        base = 50.0 + index
        rows.append((moment, base, base + 1, base - 1, base + 0.5, 7.0, 0.25))
    source = write_csv_rows(
        tmp_path / "aliases.csv",
        rows,
        header=["Timestamp", "o", "h", "l", "c", "tick_volume", "spread"],
    )
    assert _convert(tmp_path, source) == 0
    table = _table(tmp_path)
    assert table.num_rows == 12
    assert table.column("close").to_pylist()[0] == 50.5
    assert table.column("volume").to_pylist()[0] == 7.0


def test_missing_volume_defaults_to_zero(tmp_path: Path) -> None:
    rows = [(moment, o, h, low, close) for moment, o, h, low, close, _v in make_bars(8)]
    source = write_csv_rows(
        tmp_path / "novol.csv",
        rows,
        header=["time", "open", "high", "low", "close"],
    )
    assert _convert(tmp_path, source) == 0
    assert _table(tmp_path).column("volume").to_pylist() == [0.0] * 8


def test_duplicate_timestamp_keeps_last(tmp_path: Path) -> None:
    rows = make_bars(5)
    duplicate = (rows[2][0], 101.0, 106.0, 100.0, 104.0, 7.0)
    source = write_csv_rows(tmp_path / "dups.csv", [*rows, duplicate])
    assert _convert(tmp_path, source, max_drop_ratio="0.5") == 0
    table = _table(tmp_path)
    assert table.num_rows == 5
    assert table.column("close").to_pylist()[2] == 104.0
    assert table.column("volume").to_pylist()[2] == 7.0
    report = _report(tmp_path)
    assert report["dropped_duplicate_ts"] == 1
    assert report["rows_out"] == 5


def test_invalid_rows_dropped_and_counted(tmp_path: Path) -> None:
    good = make_bars(20)
    last = good[-1][0]
    bad = [
        ("not-a-date", 1.0, 2.0, 0.5, 1.5, 10.0),
        (last + dt.timedelta(minutes=1), 1.0, 2.0, 0.5, None, 10.0),
        (last + dt.timedelta(minutes=2), 1.0, 2.0, 0.5, 0.0, 10.0),
        (last + dt.timedelta(minutes=3), 100.0, 105.0, 99.0, 106.0, 10.0),
    ]
    source = write_csv_rows(tmp_path / "bad.csv", [*good, *bad])
    assert _convert(tmp_path, source, max_drop_ratio="0.2") == 0
    table = _table(tmp_path)
    assert table.num_rows == 20
    report = _report(tmp_path)
    assert report["total_rows"] == 24
    assert report["dropped_bad_timestamp"] == 1
    assert report["dropped_null_ohlc"] == 1
    assert report["dropped_nonpositive_price"] == 1
    assert report["dropped_inconsistent_bar"] == 1
    assert report["rows_out"] == 20
    keys = (
        "dropped_bad_timestamp",
        "dropped_null_ohlc",
        "dropped_nonpositive_price",
        "dropped_inconsistent_bar",
        "dropped_duplicate_ts",
    )
    assert sum(report[key] for key in keys) == 4
    assert pytest.approx(report["drop_ratio"]) == 4 / 24


def test_unsorted_input_is_sorted(tmp_path: Path) -> None:
    rows = make_bars(30)
    shuffled = list(rows)
    random.Random(7).shuffle(shuffled)
    source = write_csv_rows(tmp_path / "shuffled.csv", shuffled)
    assert _convert(tmp_path, source) == 0
    table = _table(tmp_path)
    expected = [int(row[0].replace(tzinfo=UTC).timestamp()) for row in rows]
    assert _ts(table) == expected
    assert table.column("close").to_pylist() == [row[4] for row in rows]


def test_split_date_and_time_columns(tmp_path: Path) -> None:
    rows = []
    for index in range(12):
        moment = dt.datetime(2024, 1, 2) + dt.timedelta(minutes=index)
        base = 100.0 + index
        rows.append(
            (
                moment.strftime("%Y-%m-%d"),
                moment.strftime("%H:%M:%S"),
                base,
                base + 1,
                base - 1,
                base + 0.5,
                10.0,
            )
        )
    source = write_csv_rows(
        tmp_path / "split.csv",
        rows,
        header=["Date", "Time", "Open", "High", "Low", "Close", "Volume"],
    )
    assert _convert(tmp_path, source) == 0
    table = _table(tmp_path)
    expected0 = int(dt.datetime(2024, 1, 2, tzinfo=UTC).timestamp())
    assert _ts(table) == [expected0 + 60 * i for i in range(12)]
    assert table.column("close").to_pylist()[0] == 100.5


def test_xlsx_datetime_and_serial_float_cells(tmp_path: Path) -> None:
    rows = []
    for index in range(12):
        moment = dt.datetime(2024, 1, 2) + dt.timedelta(minutes=index)
        base = 200.0 + index
        timestamp_cell: object
        if index % 2 == 0:
            timestamp_cell = moment
        else:
            timestamp_cell = (moment - dt.datetime(1899, 12, 30)).total_seconds() / 86400.0
        rows.append((timestamp_cell, base, base + 1, base - 1, base + 0.5, 5.0))
    source = write_xlsx_rows(
        tmp_path / "ticks.xlsx",
        ["Timestamp", "Open", "High", "Low", "Close", "Volume"],
        rows,
    )
    assert _convert(tmp_path, source) == 0
    table = _table(tmp_path)
    expected0 = int(dt.datetime(2024, 1, 2, tzinfo=UTC).timestamp())
    assert table.num_rows == 12
    assert _ts(table) == [expected0 + 60 * i for i in range(12)]
    assert table.column("close").to_pylist()[0] == 200.5


def test_no_header_positional_columns(tmp_path: Path) -> None:
    rows = make_bars(9)
    source = write_csv_rows(tmp_path / "headerless.csv", rows, header=None)
    assert _convert(tmp_path, source, no_header="") == 0
    table = _table(tmp_path)
    expected0 = int(BASE_TS.replace(tzinfo=UTC).timestamp())
    assert table.num_rows == 9
    assert _ts(table) == [expected0 + 60 * i for i in range(9)]
    assert table.column("open").to_pylist()[0] == 100.0


def test_excess_drops_exit_2_unless_forced(tmp_path: Path) -> None:
    good = make_bars(10)
    bad = []
    moment = good[-1][0]
    for _ in range(10):
        moment += dt.timedelta(minutes=1)
        bad.append((moment, 100.0, 90.0, 99.0, 101.0, 1.0))
    source = write_csv_rows(tmp_path / "mostly_bad.csv", [*good, *bad])
    assert _convert(tmp_path, source) == 2
    assert not (tmp_path / "data" / "XAUUSD.parquet").exists()
    assert _convert(tmp_path, source, force="") == 0
    assert _table(tmp_path).num_rows == 10
    report = _report(tmp_path)
    assert report["dropped_inconsistent_bar"] == 10
    assert report["force"] is True
    assert any("force" in warning for warning in report["warnings"])


def test_timeframe_mismatch_exit_2(tmp_path: Path) -> None:
    rows = make_bars(10, step_minutes=5)
    source = write_csv_rows(tmp_path / "five_min.csv", rows)
    assert _convert(tmp_path, source) == 2
    assert _convert(tmp_path, source, force="") == 0
    assert _table(tmp_path).num_rows == 10


def test_missing_required_column_exit_2(tmp_path: Path) -> None:
    source = write_csv_rows(
        tmp_path / "noclose.csv",
        [(BASE_TS, 1.0, 2.0, 0.5)],
        header=["time", "open", "high", "low"],
    )
    assert _convert(tmp_path, source) == 2
    assert not (tmp_path / "data" / "XAUUSD.parquet").exists()


def test_directory_merges_files_in_name_order(tmp_path: Path) -> None:
    first = make_bars(10)
    second = make_bars(10, start=BASE_TS + dt.timedelta(minutes=5), price=500.0)
    raw = tmp_path / "raw"
    raw.mkdir()
    write_csv_rows(raw / "a_first.csv", first)
    write_csv_rows(raw / "b_second.csv", second)
    (raw / "notes.txt").write_text("ignore me", encoding="utf-8")
    assert _convert(tmp_path, raw, max_drop_ratio="0.5") == 0
    table = _table(tmp_path)
    assert table.num_rows == 15
    expected0 = int(BASE_TS.replace(tzinfo=UTC).timestamp())
    assert _ts(table) == [expected0 + 60 * i for i in range(15)]
    assert table.column("close").to_pylist()[5] == 501.0
    assert _report(tmp_path)["dropped_duplicate_ts"] == 5


def test_dst_zone_warns_and_counts_ambiguous_times(tmp_path: Path) -> None:
    start = dt.datetime(2024, 10, 27, 1, 20)
    source = write_csv_rows(tmp_path / "dst.csv", make_bars(15, start=start))
    assert _convert(tmp_path, source, source_tz="Europe/London") == 0
    report = _report(tmp_path)
    assert report["ambiguous_local_times"] == 15
    assert report["nonexistent_local_times"] == 0
    assert any("DST" in warning for warning in report["warnings"])


def test_weekend_gap_excluded_except_for_crypto(tmp_path: Path) -> None:
    friday = dt.datetime(2024, 1, 5, 21, 54)
    sunday = dt.datetime(2024, 1, 7, 22, 0)
    rows = [*make_bars(6, start=friday), *make_bars(6, start=sunday, price=500.0)]
    source = write_csv_rows(tmp_path / "weekend.csv", rows)
    assert _convert(tmp_path, source) == 0
    assert _report(tmp_path)["gap_count"] == 0
    assert _convert(tmp_path, source, symbol="BTCUSD") == 0
    assert _report(tmp_path, "BTCUSD")["gap_count"] == 1
