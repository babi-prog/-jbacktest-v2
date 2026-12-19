"""Slow memory test: 3M-row CSV conversion must stay under the RSS budget."""

from __future__ import annotations

import datetime as dt
import subprocess
import sys
import threading
import time
from pathlib import Path

import psutil
import pyarrow.parquet as pq
import pytest

ROOT = Path(__file__).resolve().parents[2]
CONVERTER = ROOT / "scripts" / "convert_raw_to_parquet.py"
ROWS = 3_000_000
MAX_DELTA_MB = 600.0


def _write_large_csv(path: Path, rows: int) -> None:
    moment = dt.datetime(2024, 1, 2)
    step = dt.timedelta(minutes=1)
    with path.open("w", encoding="utf-8", newline="") as handle:
        handle.write("time,open,high,low,close,volume\n")
        batch: list[str] = []
        for index in range(rows):
            price = 2000.0 + (index % 1000) * 0.1
            batch.append(
                f"{moment:%Y-%m-%d %H:%M:%S},{price:.2f},{price + 0.5:.2f},"
                f"{price - 0.5:.2f},{price + 0.1:.2f},1\n"
            )
            moment += step
            if len(batch) >= 50_000:
                handle.write("".join(batch))
                batch.clear()
        if batch:
            handle.write("".join(batch))


def _run_sampled(command: list[str]) -> tuple[int, str, str, float, float]:
    baseline = psutil.Process().memory_info().rss
    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    peak = {"rss": 0}
    stop = threading.Event()

    def sample() -> None:
        try:
            child = psutil.Process(process.pid)
        except psutil.Error:
            return
        while not stop.is_set():
            try:
                peak["rss"] = max(peak["rss"], child.memory_info().rss)
            except psutil.Error:
                return
            time.sleep(0.05)

    sampler = threading.Thread(target=sample, daemon=True)
    sampler.start()
    try:
        stdout, stderr = process.communicate(timeout=600)
    finally:
        stop.set()
        sampler.join(timeout=5)
    return (
        int(process.returncode),
        stdout,
        stderr,
        peak["rss"] / (1024 * 1024),
        baseline / (1024 * 1024),
    )


@pytest.mark.slow
def test_converter_peak_rss_under_budget(tmp_path: Path) -> None:
    csv_path = tmp_path / "large.csv"
    _write_large_csv(csv_path, ROWS)
    out_dir = tmp_path / "data"
    command = [
        sys.executable,
        str(CONVERTER),
        "--input",
        str(csv_path),
        "--symbol",
        "XAUUSD",
        "--source-tz",
        "UTC",
        "--timeframe",
        "1m",
        "--out-dir",
        str(out_dir),
    ]
    returncode, stdout, stderr, peak_mb, baseline_mb = _run_sampled(command)
    delta_mb = peak_mb - baseline_mb
    print(
        f"\nPEAK_RSS_MB={peak_mb:.1f} PARENT_BASELINE_MB={baseline_mb:.1f} "
        f"DELTA_MB={delta_mb:.1f} ROWS={ROWS}"
    )
    assert returncode == 0, f"converter failed\nstdout={stdout}\nstderr={stderr}"
    assert delta_mb < MAX_DELTA_MB, f"peak RSS delta {delta_mb:.1f} MB exceeds {MAX_DELTA_MB}"
    parquet = pq.ParquetFile(out_dir / "XAUUSD.parquet")
    assert parquet.metadata.num_rows == ROWS
    assert not (out_dir.parent / ".staging").exists()
