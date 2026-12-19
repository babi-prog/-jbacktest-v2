"""Synthetic OHLCV fixtures for Phase 1 tests (no real data required)."""

from __future__ import annotations

import csv
import datetime as dt
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from openpyxl import Workbook

BASE_TS = dt.datetime(2024, 1, 2, 0, 0, 0)
CSV_HEADER = ("time", "open", "high", "low", "close", "volume")


def make_bars(
    n: int,
    start: dt.datetime | None = None,
    step_minutes: int = 1,
    price: float = 100.0,
) -> list[tuple[dt.datetime, float, float, float, float, float]]:
    """Build a clean, increasing OHLCV series with consistent prices."""
    current = start if start is not None else BASE_TS
    rows: list[tuple[dt.datetime, float, float, float, float, float]] = []
    for index in range(n):
        open_ = price + index
        rows.append(
            (
                current,
                open_,
                open_ + 2.0,
                open_ - 1.0,
                open_ + 1.0,
                100.0 + index,
            )
        )
        current += dt.timedelta(minutes=step_minutes)
    return rows


def _csv_cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, dt.datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    return str(value)


def write_csv_rows(
    path: Path,
    rows: Iterable[Sequence[Any]],
    header: Sequence[str] | None = CSV_HEADER,
    delimiter: str = ",",
) -> Path:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, delimiter=delimiter)
        if header is not None:
            writer.writerow(list(header))
        for row in rows:
            writer.writerow([_csv_cell(value) for value in row])
    return path


def write_xlsx_rows(
    path: Path,
    header: Sequence[Any] | None,
    rows: Iterable[Sequence[Any]],
) -> Path:
    workbook = Workbook()
    try:
        sheet = workbook.active
        if header is not None:
            sheet.append(list(header))
        for row in rows:
            sheet.append(list(row))
        workbook.save(path)
    finally:
        workbook.close()
    return path
