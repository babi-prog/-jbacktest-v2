"""ParquetStore windowed-read tests over a small converted dataset."""

from __future__ import annotations

import datetime as dt
import shutil
from pathlib import Path

import numpy as np
import pytest
from conftest import make_bars, write_csv_rows

from backend.store.parquet_store import ParquetStore
from scripts.convert_raw_to_parquet import main

UTC = dt.UTC
XAU_START = int(dt.datetime(2024, 1, 2, tzinfo=UTC).timestamp())
BTC_START = int(dt.datetime(2024, 1, 2, 21, 0, tzinfo=UTC).timestamp())
XAU_END = XAU_START + 179 * 60
BTC_END = BTC_START + 2899 * 60


@pytest.fixture(scope="module")
def data_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("store-data")
    raw = tmp_path_factory.mktemp("store-raw")
    xau = write_csv_rows(
        raw / "xau.csv", make_bars(180, start=dt.datetime(2024, 1, 2, 0, 0))
    )
    btc = write_csv_rows(
        raw / "btc.csv", make_bars(2900, start=dt.datetime(2024, 1, 2, 21, 0))
    )
    for source, symbol in ((xau, "XAUUSD"), (btc, "BTCUSD")):
        code = main(
            [
                "--input",
                str(source),
                "--symbol",
                symbol,
                "--source-tz",
                "UTC",
                "--timeframe",
                "1m",
                "--out-dir",
                str(out),
            ]
        )
        assert code == 0
    return out


@pytest.fixture(scope="module")
def store(data_dir: Path):
    instance = ParquetStore(data_dir)
    try:
        yield instance
    finally:
        instance.close()


def test_list_symbols_and_meta(store: ParquetStore) -> None:
    metas = {meta.symbol: meta for meta in store.list_symbols()}
    assert set(metas) == {"XAUUSD", "BTCUSD"}
    assert metas["XAUUSD"].rows == 180
    assert metas["XAUUSD"].timeframe_s == 60
    assert metas["XAUUSD"].first_ts == XAU_START
    assert metas["XAUUSD"].last_ts == XAU_END
    assert store.meta("XAUUSD") == metas["XAUUSD"]
    with pytest.raises(KeyError):
        store.meta("NOPE")


def test_meta_fallback_without_sidecar(tmp_path: Path, data_dir: Path) -> None:
    shutil.copy(data_dir / "XAUUSD.parquet", tmp_path / "XAUUSD.parquet")
    fallback = ParquetStore(tmp_path)
    try:
        meta = fallback.meta("XAUUSD")
        assert meta.rows == 180
        assert meta.timeframe_s == 60
        assert meta.first_ts == XAU_START
        assert meta.last_ts == XAU_END
        assert [item.symbol for item in fallback.list_symbols()] == ["XAUUSD"]
    finally:
        fallback.close()


def test_first_ts_at_or_after(store: ParquetStore) -> None:
    assert store.first_ts_at_or_after("XAUUSD", XAU_START) == XAU_START
    assert store.first_ts_at_or_after("XAUUSD", XAU_START + 1) == XAU_START + 60
    assert store.first_ts_at_or_after("XAUUSD", XAU_START - 500) == XAU_START
    assert store.first_ts_at_or_after("XAUUSD", XAU_END + 1) is None


def test_iter_bars_chunk_boundary_continuity(store: ParquetStore) -> None:
    expected = [XAU_START + 60 * index for index in range(180)]
    chunks = list(store.iter_bars("XAUUSD", XAU_START, chunk_rows=7))
    assert len(chunks) == 26
    assert all(1 <= len(chunk) <= 7 for chunk in chunks)
    ts = np.concatenate([chunk.ts for chunk in chunks])
    assert ts.tolist() == expected
    assert np.all(np.diff(ts) == 60)
    opens = np.concatenate([chunk.o for chunk in chunks])
    assert opens[0] == 100.0
    assert opens[-1] == 279.0
    volumes = np.concatenate([chunk.v for chunk in chunks])
    assert volumes[0] == 100.0
    assert volumes[-1] == 279.0


def test_iter_bars_respects_end_ts(store: ParquetStore) -> None:
    end_ts = XAU_START + 100 * 60
    chunks = list(store.iter_bars("XAUUSD", XAU_START, end_ts=end_ts, chunk_rows=9))
    ts = np.concatenate([chunk.ts for chunk in chunks])
    assert len(ts) == 101
    assert int(ts[-1]) == end_ts
    assert list(store.iter_bars("XAUUSD", XAU_END + 1)) == []
    with pytest.raises(ValueError):
        list(store.iter_bars("XAUUSD", XAU_START, chunk_rows=0))


def test_query_resampled_15m(store: ParquetStore) -> None:
    chunk = store.query_resampled("XAUUSD", 900, XAU_START, XAU_END, limit=2000)
    assert len(chunk) == 12
    assert chunk.ts.tolist() == [XAU_START + 900 * index for index in range(12)]
    assert chunk.o[0] == 100.0
    assert chunk.c[0] == 115.0
    assert chunk.h[0] == 116.0
    assert chunk.l[0] == 99.0
    assert chunk.v[0] == sum(range(100, 115))
    tail = store.query_resampled("XAUUSD", 900, XAU_START, XAU_END, limit=5)
    assert tail.ts.tolist() == [XAU_START + 900 * index for index in range(7, 12)]
    assert tail.o[0] == 205.0
    assert tail.c[0] == 220.0
    assert tail.v[0] == sum(range(205, 220))


def test_query_resampled_unaligned_start(store: ParquetStore) -> None:
    chunk = store.query_resampled(
        "XAUUSD", 900, XAU_START + 7 * 60, XAU_START + 59 * 60, limit=2000
    )
    assert chunk.ts.tolist() == [XAU_START + 900 * index for index in range(4)]
    assert chunk.o[0] == 107.0
    assert chunk.c[0] == 115.0
    assert chunk.h[0] == 116.0
    assert chunk.l[0] == 106.0
    assert chunk.v[0] == sum(range(107, 115))
    assert chunk.o[3] == 145.0
    assert chunk.c[3] == 160.0


def test_query_resampled_daily_anchor(store: ParquetStore) -> None:
    day0 = int(dt.datetime(2024, 1, 2, tzinfo=UTC).timestamp())
    daily = store.query_resampled("BTCUSD", 86400, BTC_START, BTC_END, limit=10)
    assert daily.ts.tolist() == [day0, day0 + 86400, day0 + 2 * 86400]
    assert daily.o[0] == 100.0
    assert daily.c[0] == 280.0
    assert daily.h[0] == 281.0
    assert daily.l[0] == 99.0
    assert daily.v[0] == sum(range(100, 280))
    assert daily.o[1] == 280.0
    assert daily.c[1] == 1720.0
    assert daily.c[2] == 3000.0
    anchored = store.query_resampled(
        "BTCUSD", 86400, BTC_START, BTC_END, limit=10, anchor_s=3600
    )
    assert anchored.ts.tolist() == [day0 + 3600, day0 + 90000, day0 + 176400]
    for value in anchored.ts.tolist():
        assert (value - 3600) % 86400 == 0


def test_query_resampled_rejects_bad_parameters(store: ParquetStore) -> None:
    with pytest.raises(ValueError):
        store.query_resampled("XAUUSD", 90, XAU_START, XAU_END, limit=10)
    with pytest.raises(ValueError):
        store.query_resampled("XAUUSD", 0, XAU_START, XAU_END, limit=10)
    with pytest.raises(ValueError):
        store.query_resampled("XAUUSD", 900, XAU_START, XAU_END, limit=2001)
    with pytest.raises(ValueError):
        store.query_resampled("XAUUSD", 900, XAU_START, XAU_END, limit=0)


def test_query_resampled_empty_range(store: ParquetStore) -> None:
    empty = store.query_resampled(
        "XAUUSD", 900, XAU_START + 100_000, XAU_START + 100_100, limit=10
    )
    assert len(empty) == 0
    assert empty.ts.dtype == np.int64
    assert empty.o.dtype == np.float64
