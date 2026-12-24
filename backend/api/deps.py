"""FastAPI dependency providers and per-session execution helper."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, TypeVar

from fastapi import Depends, Request
from starlette.concurrency import run_in_threadpool

from backend.api.errors import ApiError
from backend.config import Settings
from backend.engine.registry import SessionEntry, SessionRegistry
from backend.journal.repository import JournalRepository
from backend.store.parquet_store import ParquetStore
from backend.symbols import SymbolSpec

T = TypeVar("T")


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_store(request: Request) -> ParquetStore:
    return request.app.state.store


def get_registry(request: Request) -> SessionRegistry:
    return request.app.state.registry


def get_specs(request: Request) -> dict[str, SymbolSpec]:
    return request.app.state.specs


def get_journal_repo(request: Request) -> JournalRepository:
    return request.app.state.journal_repo


SettingsDep = Annotated[Settings, Depends(get_settings)]
StoreDep = Annotated[ParquetStore, Depends(get_store)]
RegistryDep = Annotated[SessionRegistry, Depends(get_registry)]
SpecsDep = Annotated[dict[str, SymbolSpec], Depends(get_specs)]
JournalRepoDep = Annotated[JournalRepository, Depends(get_journal_repo)]


def session_entry(registry: SessionRegistry, session_id: str) -> SessionEntry:
    """Fetch a live entry or raise a 404 ``ApiError``."""
    try:
        return registry.entry(session_id)
    except KeyError as exc:
        raise ApiError(404, f"session not found: {session_id}", "session_not_found") from exc


async def call_session(
    registry: SessionRegistry,
    session_id: str,
    func: Callable[..., T],
    *args: object,
) -> T:
    """Run ``func(session, *args)`` in a threadpool under the session lock."""
    entry = session_entry(registry, session_id)
    async with entry.lock:
        return await run_in_threadpool(func, entry.session, *args)
