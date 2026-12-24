"""Trade journal endpoints: sessions, trades, stats, equity and CSV export."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Literal

from fastapi import APIRouter, Query
from fastapi.responses import StreamingResponse

from backend.api.deps import JournalRepoDep
from backend.api.errors import ApiError
from backend.api.schemas import (
    JournalEquityOut,
    JournalSessionOut,
    JournalStatsOut,
    JournalTradeListOut,
    JournalTradeOut,
    JournalTradePatch,
)

router = APIRouter(prefix="/api/journal", tags=["journal"])
SortField = Literal["exit_ts", "entry_ts", "pnl_net"]
SortOrder = Literal["asc", "desc"]
MAX_TRADE_LIMIT = 500


@router.get("/sessions", response_model=list[JournalSessionOut])
def list_sessions(repo: JournalRepoDep) -> list[JournalSessionOut]:
    return [JournalSessionOut.model_validate(item) for item in repo.sessions()]


@router.get("/trades", response_model=JournalTradeListOut)
def list_trades(
    repo: JournalRepoDep,
    session_id: str | None = None,
    symbol: str | None = None,
    limit: int = Query(default=100, ge=1, le=MAX_TRADE_LIMIT),
    offset: int = Query(default=0, ge=0),
    sort: SortField = "exit_ts",
    order: SortOrder = "desc",
) -> JournalTradeListOut:
    items, total = repo.list_trades(
        session_id=session_id,
        symbol=symbol,
        limit=limit,
        offset=offset,
        sort=sort,
        order=order,
    )
    return JournalTradeListOut(
        items=[JournalTradeOut.model_validate(item) for item in items],
        total=total,
    )


@router.get("/trades/{trade_id}", response_model=JournalTradeOut)
def get_trade(trade_id: int, repo: JournalRepoDep) -> JournalTradeOut:
    item = repo.get_trade(trade_id)
    if item is None:
        raise ApiError(404, f"trade not found: {trade_id}", "trade_not_found")
    return JournalTradeOut.model_validate(item)


@router.patch("/trades/{trade_id}", response_model=JournalTradeOut)
def patch_trade(
    trade_id: int, body: JournalTradePatch, repo: JournalRepoDep
) -> JournalTradeOut:
    updated = repo.update_trade_meta(trade_id, notes=body.notes, tags=body.tags)
    if updated is None:
        raise ApiError(404, f"trade not found: {trade_id}", "trade_not_found")
    return JournalTradeOut.model_validate(updated)


@router.get("/stats", response_model=JournalStatsOut)
def get_stats(
    repo: JournalRepoDep,
    session_id: str | None = None,
    symbol: str | None = None,
) -> JournalStatsOut:
    return JournalStatsOut(**repo.stats(session_id=session_id, symbol=symbol))


@router.get("/equity", response_model=JournalEquityOut)
def get_equity(
    repo: JournalRepoDep,
    session_id: str | None = None,
    max_points: int = Query(default=1500, ge=1, le=10_000),
) -> JournalEquityOut:
    points = repo.equity_series(session_id=session_id, max_points=max_points)
    return JournalEquityOut(points=points)


def _csv_chunks(repo: JournalRepoDep, session_id: str | None) -> Iterator[str]:
    yield from repo.export_csv_iter(session_id=session_id)


@router.get("/export.csv")
def export_csv(
    repo: JournalRepoDep, session_id: str | None = None
) -> StreamingResponse:
    headers = {"Content-Disposition": 'attachment; filename="journal.csv"'}
    return StreamingResponse(
        _csv_chunks(repo, session_id),
        media_type="text/csv; charset=utf-8",
        headers=headers,
    )
