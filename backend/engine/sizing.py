"""Risk-based position sizing and margin calculation.

``plan_order`` is the single code path shared by ``preview_order`` and
``place_order`` so a preview can never disagree with an execution.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from backend.engine.models import Side
from backend.symbols import SymbolSpec

_EPS = 1e-9


@dataclass(frozen=True, slots=True)
class OrderPlan:
    """Outcome of sizing one order. ``reason`` is set only when invalid."""

    qty: float
    risk_amount: float
    reward_amount: float | None
    rr: float | None
    margin: float
    valid: bool
    reason: str | None


def floor_to_step(value: float, step: float) -> float:
    """Floor ``value`` down to a multiple of ``step`` (float-safe)."""
    if step <= 0:
        raise ValueError("step must be positive")
    if value <= 0:
        return 0.0
    return round(math.floor(value / step + _EPS) * step, 10)


def required_margin(qty: float, contract_size: float, price: float, leverage: float) -> float:
    """Margin in account currency: qty * contract_size * price / leverage."""
    if leverage <= 0:
        raise ValueError("leverage must be positive")
    return qty * contract_size * price / leverage


def _sl_side_ok(side: Side, entry: float, sl: float) -> bool:
    return sl < entry if side is Side.LONG else sl > entry


def _tp_side_ok(side: Side, entry: float, tp: float) -> bool:
    return tp > entry if side is Side.LONG else tp < entry


def invalid_plan(reason: str) -> OrderPlan:
    """Build an invalid plan with a stable reason code."""
    return OrderPlan(
        qty=0.0,
        risk_amount=0.0,
        reward_amount=None,
        rr=None,
        margin=0.0,
        valid=False,
        reason=reason,
    )


def _check_lot_bounds(lots: float, spec: SymbolSpec) -> tuple[float, str | None]:
    if lots < spec.min_lot:
        return 0.0, "below_min_lot"
    if lots > spec.max_lot:
        return 0.0, "above_max_lot"
    return lots, None


def _size_explicit(qty: float, spec: SymbolSpec) -> tuple[float, str | None]:
    raw_qty = float(qty)
    if not math.isfinite(raw_qty) or raw_qty <= 0:
        return 0.0, "invalid_qty"
    return _check_lot_bounds(floor_to_step(raw_qty, spec.lot_step), spec)


def _size_by_risk(
    entry_price: float,
    sl: float | None,
    risk_pct: float,
    balance: float,
    spec: SymbolSpec,
) -> tuple[float, str | None]:
    if sl is None:
        return 0.0, "missing_sl"
    if not math.isfinite(risk_pct) or risk_pct <= 0:
        return 0.0, "invalid_risk"
    risk_money = balance * risk_pct / 100.0
    per_lot = abs(entry_price - sl) * spec.contract_size
    if per_lot <= 0:
        return 0.0, "invalid_sl"
    return _check_lot_bounds(floor_to_step(risk_money / per_lot, spec.lot_step), spec)


def _build_plan(
    spec: SymbolSpec,
    entry_price: float,
    sl: float | None,
    tp: float | None,
    lots: float,
    free_margin: float,
) -> OrderPlan:
    risk_amount = abs(entry_price - sl) * lots * spec.contract_size if sl is not None else 0.0
    reward_amount = (
        abs(tp - entry_price) * lots * spec.contract_size if tp is not None else None
    )
    rr = reward_amount / risk_amount if reward_amount is not None and risk_amount > 0 else None
    margin = required_margin(lots, spec.contract_size, entry_price, spec.leverage)
    insufficient = margin > free_margin + _EPS
    return OrderPlan(
        qty=lots,
        risk_amount=risk_amount,
        reward_amount=reward_amount,
        rr=rr,
        margin=margin,
        valid=not insufficient,
        reason="insufficient_margin" if insufficient else None,
    )


def plan_order(
    *,
    spec: SymbolSpec,
    side: Side,
    entry_price: float,
    sl: float | None,
    tp: float | None,
    qty: float | None,
    risk_pct: float | None,
    balance: float,
    free_margin: float,
) -> OrderPlan:
    """Size an order by explicit qty or by risk percentage of balance."""
    if not math.isfinite(entry_price) or entry_price <= 0:
        return invalid_plan("invalid_price")
    if sl is not None and not _sl_side_ok(side, entry_price, sl):
        return invalid_plan("invalid_sl")
    if tp is not None and not _tp_side_ok(side, entry_price, tp):
        return invalid_plan("invalid_tp")
    if qty is not None:
        lots, reason = _size_explicit(qty, spec)
    elif risk_pct is not None:
        lots, reason = _size_by_risk(entry_price, sl, risk_pct, balance, spec)
    else:
        lots, reason = 0.0, "missing_size"
    if reason is not None:
        return invalid_plan(reason)
    return _build_plan(spec, entry_price, sl, tp, lots, free_margin)
