"""FastAPI application factory and lifespan wiring."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.api import routes_meta, routes_orders, routes_replay, ws
from backend.api.errors import register_error_handlers
from backend.config import Settings
from backend.engine.registry import SessionRegistry
from backend.store.parquet_store import ParquetStore
from backend.symbols import load_symbol_specs


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    store = ParquetStore(settings.data_dir)
    app.state.store = store
    app.state.registry = SessionRegistry(settings.max_sessions, settings.session_ttl_s)
    app.state.specs = load_symbol_specs(settings.symbols_path)
    try:
        yield
    finally:
        store.close()


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved = settings if settings is not None else Settings()
    app = FastAPI(title="JBacktest v2", version=resolved.version, lifespan=lifespan)
    app.state.settings = resolved
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(resolved.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_error_handlers(app)
    app.include_router(routes_meta.router)
    app.include_router(routes_replay.router)
    app.include_router(routes_orders.router)
    app.include_router(ws.router)
    return app


app = create_app()
