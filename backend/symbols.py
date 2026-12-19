"""Per-symbol contract specifications loaded from ``config/symbols.json``."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from backend.config import DEFAULT_SYMBOLS_PATH

_REQUIRED = ("contract_size", "tick_size", "spread", "leverage", "decimals")


@dataclass(frozen=True, slots=True)
class SymbolSpec:
    """Trading contract rules for one symbol. Prices are quoted in USD."""

    symbol: str
    contract_size: float
    tick_size: float
    spread: float
    leverage: float
    decimals: int
    lot_step: float = 0.01
    min_lot: float = 0.01
    max_lot: float = 100.0
    commission_per_lot_per_side: float = 0.0

    def __post_init__(self) -> None:
        for name in (*_REQUIRED, "lot_step", "min_lot", "max_lot"):
            value = float(getattr(self, name))
            if value <= 0:
                raise ValueError(f"{self.symbol}.{name} must be positive")
        if self.min_lot > self.max_lot:
            raise ValueError(f"{self.symbol}: min_lot exceeds max_lot")
        if self.commission_per_lot_per_side < 0:
            raise ValueError(f"{self.symbol}: commission cannot be negative")


def _build_spec(symbol: str, raw: dict[str, Any]) -> SymbolSpec:
    missing = [key for key in _REQUIRED if key not in raw]
    if missing:
        raise ValueError(f"{symbol}: missing spec fields {missing}")
    return SymbolSpec(
        symbol=symbol,
        contract_size=float(raw["contract_size"]),
        tick_size=float(raw["tick_size"]),
        spread=float(raw["spread"]),
        leverage=float(raw["leverage"]),
        decimals=int(raw["decimals"]),
        lot_step=float(raw.get("lot_step", 0.01)),
        min_lot=float(raw.get("min_lot", 0.01)),
        max_lot=float(raw.get("max_lot", 100.0)),
        commission_per_lot_per_side=float(raw.get("commission_per_lot_per_side", 0.0)),
    )


def load_symbol_specs(path: Path | None = None) -> dict[str, SymbolSpec]:
    """Load and validate every symbol spec. Accepts a mapping or ``{"symbols": ...}``."""
    source = Path(path) if path is not None else DEFAULT_SYMBOLS_PATH
    payload = json.loads(source.read_text(encoding="utf-8"))
    defaults: dict[str, Any] = {}
    if isinstance(payload, dict) and isinstance(payload.get("symbols"), dict):
        raw_defaults = payload.get("defaults", {})
        if not isinstance(raw_defaults, dict):
            raise ValueError(f"{source}: defaults must be an object")
        defaults = raw_defaults
        payload = payload["symbols"]
    if not isinstance(payload, dict):
        raise ValueError(f"{source}: expected a JSON object of symbol specs")
    specs: dict[str, SymbolSpec] = {}
    for symbol, raw in payload.items():
        if not isinstance(raw, dict):
            raise ValueError(f"{source}: spec for {symbol!r} must be an object")
        specs[str(symbol)] = _build_spec(str(symbol), {**defaults, **raw})
    return specs
