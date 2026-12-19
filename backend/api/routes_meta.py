"""Meta endpoints: health and symbol inventory."""

from __future__ import annotations

from fastapi import APIRouter

from backend.api.converters import symbol_out
from backend.api.deps import SettingsDep, SpecsDep, StoreDep
from backend.api.schemas import HealthOut, SymbolOut

router = APIRouter(prefix="/api", tags=["meta"])


@router.get("/health", response_model=HealthOut)
def health(settings: SettingsDep) -> HealthOut:
    return HealthOut(status="ok", version=settings.version)


@router.get("/symbols", response_model=list[SymbolOut])
def list_symbols(store: StoreDep, specs: SpecsDep) -> list[SymbolOut]:
    items: list[SymbolOut] = []
    for meta in store.list_symbols():
        spec = specs.get(meta.symbol)
        if spec is not None:
            items.append(symbol_out(meta, spec))
    return items
