"""Shared Phase 2 fixtures."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from api_helpers import data
from factories import BASE_TS, simple_rows, write_symbol_parquet
from fastapi.testclient import TestClient

from backend.config import DEFAULT_SYMBOLS_PATH, Settings
from backend.main import create_app
from backend.store.parquet_store import ParquetStore
from backend.symbols import SymbolSpec, load_symbol_specs


@pytest.fixture(scope="session")
def specs() -> dict[str, SymbolSpec]:
    return load_symbol_specs()


@pytest.fixture
def xau_spec(specs: dict[str, SymbolSpec]) -> SymbolSpec:
    return specs["XAUUSD"]


@pytest.fixture
def xau_data_dir(tmp_path: Path) -> Path:
    data_dir = tmp_path / "data"
    write_symbol_parquet(data_dir, "XAUUSD", simple_rows(240, start_ts=BASE_TS))
    return data_dir


@pytest.fixture
def store(xau_data_dir: Path) -> Iterator[ParquetStore]:
    instance = ParquetStore(xau_data_dir)
    try:
        yield instance
    finally:
        instance.close()


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    data_dir = tmp_path / "data"
    write_symbol_parquet(data_dir, "XAUUSD", data(), timeframe_s=60)
    settings = Settings(
        data_dir=data_dir,
        symbols_path=DEFAULT_SYMBOLS_PATH,
        chunk_rows=7,
        max_sessions=2,
    )
    with TestClient(create_app(settings)) as test_client:
        yield test_client
