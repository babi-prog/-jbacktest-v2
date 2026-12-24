"""Shared Phase 5 fixtures."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from api_helpers import data
from fastapi.testclient import TestClient

from backend.config import DEFAULT_SYMBOLS_PATH, Settings
from backend.journal.repository import JournalRepository
from backend.main import create_app


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    target = tmp_path / "data"
    from factories import write_symbol_parquet
    write_symbol_parquet(target, "XAUUSD", data(), timeframe_s=60)
    return target


@pytest.fixture
def client(data_dir: Path) -> Iterator[TestClient]:
    settings = Settings(
        data_dir=data_dir,
        symbols_path=DEFAULT_SYMBOLS_PATH,
        chunk_rows=7,
        max_sessions=2,
    )
    with TestClient(create_app(settings)) as test_client:
        yield test_client


@pytest.fixture
def repo(tmp_path: Path) -> Iterator[JournalRepository]:
    instance = JournalRepository(tmp_path / "journal.db")
    try:
        yield instance
    finally:
        instance.close()
