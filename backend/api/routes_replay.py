"""Replay session endpoints: lifecycle, candles, stepping and jumping."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import APIRouter, Request, Response
from starlette.concurrency import run_in_threadpool

from backend.api.converters import (
    resolve_start_ts,
    session_state_out,
    step_response_out,
)
from backend.api.deps import (
    JournalRepoDep,
    RegistryDep,
    SettingsDep,
    SpecsDep,
    StoreDep,
    call_session,
)
from backend.api.errors import ApiError
from backend.api.schemas import (
    CandleListOut,
    CandleOut,
    CreateSessionRequest,
    JumpRequest,
    SessionStateOut,
    StepRequest,
    StepResponseOut,
    ViewTfPatch,
)
from backend.engine.registry import SessionRegistry
from backend.engine.replay import ReplaySession
from backend.engine.timeframes import anchor_for, bucket_start, parse_tf
from backend.journal.listener import JournalListener
from backend.journal.repository import JournalRepository

if TYPE_CHECKING:
    from backend.store.parquet_store import ParquetStore
    from backend.store.schema import BarChunk

router = APIRouter(prefix="/api", tags=["replay"])
MAX_CANDLE_LIMIT = 2_000


def _attach_journal(
    request: Request,
    registry: SessionRegistry,
    repo: JournalRepository,
    session_id: str,
    session: ReplaySession,
    initial_balance: float,
) -> None:
    repo.ensure_session(
        session_id, session.symbol, session.start_ts, initial_balance
    )
    listener = JournalListener(
        repo, session_id, session.symbol, session.start_ts, initial_balance
    )
    session.add_listener(listener)
    listeners: dict[str, JournalListener] = request.app.state.journal_listeners
    listeners[session_id] = listener
    live = set(registry.ids())
    for old_id in [sid for sid in listeners if sid not in live]:
        listeners.pop(old_id).close()


@router.post("/sessions", response_model=SessionStateOut, status_code=201)
async def create_session(
    body: CreateSessionRequest,
    store: StoreDep,
    registry: RegistryDep,
    specs: SpecsDep,
    settings: SettingsDep,
    request: Request,
    repo: JournalRepoDep,
) -> SessionStateOut:
    spec = specs.get(body.symbol)
    if spec is None:
        raise ApiError(404, f"unknown symbol: {body.symbol}", "unknown_symbol")
    try:
        start_ts = resolve_start_ts(body.start_ts)
    except ValueError as exc:
        raise ApiError(400, f"invalid start_ts: {body.start_ts!r}", "invalid_start_ts") from exc
    try:
        view_tf_s = parse_tf(body.view_tf)
        first_ts = store.first_ts_at_or_after(body.symbol, start_ts)
    except KeyError as exc:
        raise ApiError(404, f"no data for symbol: {body.symbol}", "unknown_symbol") from exc
    except ValueError as exc:
        raise ApiError(400, str(exc), "invalid_view_tf") from exc
    if first_ts is None:
        raise ApiError(400, "no bars at or after start_ts", "no_data")
    try:
        session = await run_in_threadpool(
            ReplaySession,
            store=store,
            spec=spec,
            symbol=body.symbol,
            start_ts=first_ts,
            view_tf_s=view_tf_s,
            initial_balance=body.initial_balance,
            leverage=body.leverage,
            listeners=None,
            chunk_rows=settings.chunk_rows,
        )
    except ValueError as exc:
        raise ApiError(400, str(exc), "invalid_session") from exc
    session_id = registry.create(session)
    await run_in_threadpool(
        _attach_journal,
        request,
        registry,
        repo,
        session_id,
        session,
        body.initial_balance,
    )
    return session_state_out(session_id, session)


@router.get("/sessions/{session_id}", response_model=SessionStateOut)
async def get_session_state(
    session_id: str, registry: RegistryDep
) -> SessionStateOut:
    return await call_session(
        registry, session_id, lambda item: session_state_out(session_id, item)
    )


@router.delete("/sessions/{session_id}", status_code=204)
async def delete_session(
    session_id: str,
    registry: RegistryDep,
    request: Request,
    repo: JournalRepoDep,
) -> Response:
    if not registry.delete(session_id):
        raise ApiError(404, f"session not found: {session_id}", "session_not_found")
    listeners: dict[str, JournalListener] = request.app.state.journal_listeners
    listener = listeners.pop(session_id, None)
    if listener is not None:
        await run_in_threadpool(listener.close)
    await run_in_threadpool(repo.close_session, session_id)
    return Response(status_code=204)


def _patch_view_tf(
    session: ReplaySession, session_id: str, view_tf_s: int
) -> SessionStateOut:
    session.set_view_tf(view_tf_s)
    return session_state_out(session_id, session)


@router.patch("/sessions/{session_id}", response_model=SessionStateOut)
async def patch_session(
    session_id: str,
    body: ViewTfPatch,
    registry: RegistryDep,
) -> SessionStateOut:
    view_tf_s = parse_tf(body.view_tf)
    return await call_session(
        registry, session_id, lambda item: _patch_view_tf(item, session_id, view_tf_s)
    )


def _chunk_to_candles(chunk: BarChunk) -> list[CandleOut]:
    return [
        CandleOut(
            t=int(chunk.ts[index]),
            o=float(chunk.o[index]),
            h=float(chunk.h[index]),
            l=float(chunk.l[index]),
            c=float(chunk.c[index]),
            v=float(chunk.v[index]),
        )
        for index in range(len(chunk))
    ]


def _session_candles(
    session: ReplaySession,
    store: ParquetStore,
    before: int | None,
    limit: int,
) -> CandleListOut:
    meta = store.meta(session.symbol)
    anchor = anchor_for(session.view_tf_s)
    # Aggregate only bars revealed/valid for this session, starting at its first bar.
    start = max(session.start_ts, meta.first_ts)
    first_bucket = bucket_start(start, session.view_tf_s, anchor)
    end = session.cursor_ts if before is None else min(int(before) - 1, session.cursor_ts)
    if end < first_bucket:
        return CandleListOut(candles=[], has_more=False)
    chunk = store.query_resampled(
        session.symbol,
        session.view_tf_s,
        start,
        end,
        limit=limit,
        anchor_s=anchor,
    )
    candles = _chunk_to_candles(chunk)
    has_more = bool(candles) and candles[0].t > first_bucket
    return CandleListOut(candles=candles, has_more=has_more)


@router.get("/sessions/{session_id}/candles", response_model=CandleListOut)
async def get_candles(
    session_id: str,
    registry: RegistryDep,
    store: StoreDep,
    before: int | None = None,
    limit: int = 500,
) -> CandleListOut:
    if not 1 <= limit <= MAX_CANDLE_LIMIT:
        raise ApiError(
            400, f"limit must be in 1..{MAX_CANDLE_LIMIT}", "invalid_limit"
        )
    return await call_session(
        registry,
        session_id,
        lambda session: _session_candles(session, store, before, limit),
    )


@router.post("/sessions/{session_id}/step", response_model=StepResponseOut)
async def step_session(
    session_id: str,
    body: StepRequest,
    registry: RegistryDep,
) -> StepResponseOut:
    result = await call_session(
        registry, session_id, lambda session: session.step(body.n, body.unit)
    )
    return step_response_out(result)


@router.post("/sessions/{session_id}/jump", response_model=StepResponseOut)
async def jump_session(
    session_id: str,
    body: JumpRequest,
    registry: RegistryDep,
) -> StepResponseOut:
    result = await call_session(
        registry, session_id, lambda session: session.jump_to(body.to_ts)
    )
    return step_response_out(result)
