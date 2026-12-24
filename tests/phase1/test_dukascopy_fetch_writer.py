"""Offline tests for day-level fetching, writer schema and run skip rule."""

from __future__ import annotations

import argparse
import asyncio
import lzma
import struct
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from scripts.fetch_dukascopy import (
    DEFAULT_OUTPUT_DIR,
    Bar,
    MonthParquetWriter,
    fetch_day_bars,
    run,
)


def _record(offset_ms: int, ask_raw: int, bid_raw: int, ask_vol: float, bid_vol: float) -> bytes:
    return struct.pack(">3I2f", offset_ms, ask_raw, bid_raw, ask_vol, bid_vol)


def _bi5(records: list[bytes]) -> bytes:
    return lzma.compress(b"".join(records), format=lzma.FORMAT_ALONE)


def test_fetch_day_bars_skips_404_and_corrupt_hours() -> None:
    day = datetime(2024, 1, 5, tzinfo=UTC)
    valid_hour = 2
    valid_mid = 2_000_000
    valid_payload = _bi5([_record(0, 2000000, 2000000, 1.0, 0.5)])
    bad_length = lzma.compress(b"\x00" * 21, format=lzma.FORMAT_ALONE)

    def handle(request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[-1]
        hour = int(name[:2])
        if hour == 0:
            return httpx.Response(404, request=request)
        if hour == 1:
            return httpx.Response(200, content=b"not-lzma", request=request)
        if hour == valid_hour:
            return httpx.Response(200, content=valid_payload, request=request)
        if hour == 3:
            return httpx.Response(200, content=bad_length, request=request)
        return httpx.Response(404, request=request)

    failures: list[str] = []
    not_found: list[str] = []

    async def scenario() -> list[Bar]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            return await fetch_day_bars(
                client,
                asyncio.Semaphore(10),
                "XAUUSD",
                day,
                failures=failures,
                not_found=not_found,
            )

    bars = asyncio.run(scenario())
    expected_ts = int(datetime(2024, 1, 5, valid_hour, tzinfo=UTC).timestamp() * 1000)
    assert len(bars) == 1
    assert bars[0].ts == expected_ts
    assert bars[0].open == valid_mid / 1000.0
    assert bars[0].volume == 1.5
    assert len(failures) == 2
    assert len(not_found) == 21


def test_month_writer_schema_atomic_and_sorted(tmp_path: Path) -> None:
    first_ts = int(datetime(2024, 1, 2, tzinfo=UTC).timestamp() * 1000)
    bars = [
        Bar(first_ts, 2000.0, 2001.0, 1999.0, 2000.5, 1.5),
        Bar(first_ts + 60_000, 2000.5, 2002.0, 2000.0, 2001.5, 2.0),
    ]
    writer = MonthParquetWriter(tmp_path, "XAUUSD")
    writer.write_day(bars)
    assert writer.tmp_path.exists()
    assert not writer.final_path.exists()
    writer.close()
    assert writer.final_path.exists()
    assert not writer.tmp_path.exists()

    parquet = pq.ParquetFile(writer.final_path)
    schema = parquet.schema_arrow
    assert schema.names == ["ts", "open", "high", "low", "close", "volume"]
    assert schema.field("ts").type == pa.timestamp("us", tz="UTC")
    for name in ("open", "high", "low", "close", "volume"):
        assert schema.field(name).type == pa.float64()
    assert all(not schema.field(name).nullable for name in schema.names)
    assert parquet.metadata.row_group(0).column(0).compression == "ZSTD"

    table = pq.read_table(writer.final_path)
    assert table.column("ts").to_pylist() == [
        datetime(2024, 1, 2, tzinfo=UTC),
        datetime(2024, 1, 2, 0, 1, tzinfo=UTC),
    ]
    assert table.column("volume").to_pylist() == [1.5, 2.0]

    bad = MonthParquetWriter(tmp_path, "XAUUSD")
    with pytest.raises(AssertionError):
        bad.write_day([bars[1], bars[0]])
    bad.abort()
    assert not bad.tmp_path.exists()
    assert writer.final_path.exists()


def test_run_skips_when_final_parquet_exists(tmp_path: Path) -> None:
    final = tmp_path / "XAUUSD.parquet"
    final.write_bytes(b"existing-partition")
    args = argparse.Namespace(
        symbol="XAUUSD",
        start=date(2024, 1, 1),
        end=date(2024, 1, 3),
        output_dir=tmp_path,
        concurrency=10,
        log_level="INFO",
        dry_run=False,
    )
    assert asyncio.run(run(args)) == 0
    assert final.read_bytes() == b"existing-partition"
    assert not (tmp_path / "XAUUSD.parquet.tmp").exists()


def test_default_output_dir_points_at_output_data() -> None:
    assert Path("output/data") == DEFAULT_OUTPUT_DIR


def test_run_aborts_instead_of_publishing_on_failed_hour(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fake_fetch_day_bars(
        client: object,
        sem: object,
        symbol: str,
        day_utc: datetime,
        *,
        failures: list[str] | None = None,
        not_found: list[str] | None = None,
    ) -> list[Bar]:
        assert failures is not None
        failures.append("https://example.invalid/bad-hour")
        ts = int(day_utc.timestamp() * 1000)
        return [Bar(ts, 2000.0, 2001.0, 1999.0, 2000.5, 1.0)]

    monkeypatch.setattr(
        "scripts.fetch_dukascopy.fetch_day_bars", fake_fetch_day_bars
    )
    args = argparse.Namespace(
        symbol="XAUUSD",
        start=date(2024, 1, 1),
        end=date(2024, 1, 2),
        output_dir=tmp_path,
        concurrency=10,
        log_level="INFO",
        dry_run=False,
    )
    assert asyncio.run(run(args)) == 1
    assert not (tmp_path / "XAUUSD.parquet").exists()
    assert not (tmp_path / "XAUUSD.parquet.tmp").exists()
