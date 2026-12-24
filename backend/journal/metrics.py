"""Pure statistics, drawdown and downsampling helpers for the trade journal."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from typing import Any


def _get(row: Any, key: str, default: Any = None) -> Any:
    if isinstance(row, Mapping):
        return row.get(key, default)
    return getattr(row, key, default)


def _side_value(value: Any) -> str:
    text = str(value).lower()
    return "short" if text == "short" else "long"


def _empty_side() -> dict[str, Any]:
    return {"trades": 0, "win_rate": 0.0, "net_pnl": 0.0}


def finalize_stats(
    *,
    trades: int,
    wins: int,
    losses: int,
    net_pnl: float,
    gross_profit: float,
    gross_loss: float,
    sum_r: float,
    r_count: int,
    sum_bars: float,
    best_trade: float,
    worst_trade: float,
    max_consecutive_wins: int,
    max_consecutive_losses: int,
    max_drawdown_abs: float,
    max_drawdown_pct: float,
    long_stats: dict[str, Any],
    short_stats: dict[str, Any],
) -> dict[str, Any]:
    """Assemble the public Stats shape from already-aggregated inputs."""
    return {
        "trades": trades,
        "wins": wins,
        "losses": losses,
        "win_rate": wins / trades if trades else 0.0,
        "net_pnl": net_pnl,
        "gross_profit": gross_profit,
        "gross_loss": gross_loss,
        "profit_factor": gross_profit / gross_loss if gross_loss > 0 else None,
        "expectancy": net_pnl / trades if trades else 0.0,
        "avg_win": gross_profit / wins if wins else 0.0,
        "avg_loss": -(gross_loss / losses) if losses else 0.0,
        "avg_r": sum_r / r_count if r_count else None,
        "best_trade": best_trade,
        "worst_trade": worst_trade,
        "max_drawdown_abs": max_drawdown_abs,
        "max_drawdown_pct": max_drawdown_pct,
        "max_consecutive_wins": max_consecutive_wins,
        "max_consecutive_losses": max_consecutive_losses,
        "avg_bars_held": sum_bars / trades if trades else 0.0,
        "long_stats": long_stats,
        "short_stats": short_stats,
    }


def max_drawdown(
    equity_points: Iterable[tuple[int, float]],
    initial_balance: float | None = None,
) -> tuple[float, float]:
    """Return ``(max_drawdown_abs, max_drawdown_pct)`` in one O(1)-memory pass.

    ``max_drawdown_pct`` is in percentage points (10.0 means 10%).
    """
    peak = float(initial_balance) if initial_balance is not None else None
    max_abs = 0.0
    max_pct = 0.0
    for _ts, equity in equity_points:
        value = float(equity)
        if peak is None or value > peak:
            peak = value
        drawdown = peak - value
        if drawdown > max_abs:
            max_abs = drawdown
        if peak > 0:
            pct = drawdown / peak * 100.0
            if pct > max_pct:
                max_pct = pct
    return max_abs, max_pct


def compute_stats(
    trades: Iterable[Any],
    equity_points: Iterable[tuple[int, float]] = (),
    initial_balance: float | None = None,
) -> dict[str, Any]:
    """Compute all journal metrics from trade rows and equity points."""
    count = wins = losses = 0
    net_pnl = gross_profit = gross_loss = 0.0
    sum_r = 0.0
    r_count = 0
    sum_bars = 0.0
    best_trade: float | None = None
    worst_trade: float | None = None
    cur_wins = cur_losses = max_wins = max_losses = 0
    sides = {"long": _empty_side(), "short": _empty_side()}
    for row in trades:
        pnl = float(_get(row, "pnl_net", 0.0) or 0.0)
        count += 1
        net_pnl += pnl
        if pnl > 0:
            wins += 1
            gross_profit += pnl
            cur_wins += 1
            cur_losses = 0
            max_wins = max(max_wins, cur_wins)
        elif pnl < 0:
            losses += 1
            gross_loss += -pnl
            cur_losses += 1
            cur_wins = 0
            max_losses = max(max_losses, cur_losses)
        else:
            cur_wins = cur_losses = 0
        if best_trade is None or pnl > best_trade:
            best_trade = pnl
        if worst_trade is None or pnl < worst_trade:
            worst_trade = pnl
        r_value = _get(row, "r_multiple")
        if r_value is not None and math.isfinite(float(r_value)):
            sum_r += float(r_value)
            r_count += 1
        sum_bars += float(_get(row, "bars_held", 0) or 0)
        side = sides[_side_value(_get(row, "side", "long"))]
        side["trades"] += 1
        side["net_pnl"] += pnl
        if pnl > 0:
            side["wins"] = side.get("wins", 0) + 1
    for side in sides.values():
        side_wins = side.pop("wins", 0)
        side["win_rate"] = side_wins / side["trades"] if side["trades"] else 0.0
    dd_abs, dd_pct = max_drawdown(equity_points, initial_balance)
    return finalize_stats(
        trades=count,
        wins=wins,
        losses=losses,
        net_pnl=net_pnl,
        gross_profit=gross_profit,
        gross_loss=gross_loss,
        sum_r=sum_r,
        r_count=r_count,
        sum_bars=sum_bars,
        best_trade=best_trade if best_trade is not None else 0.0,
        worst_trade=worst_trade if worst_trade is not None else 0.0,
        max_consecutive_wins=max_wins,
        max_consecutive_losses=max_losses,
        max_drawdown_abs=dd_abs,
        max_drawdown_pct=dd_pct,
        long_stats=sides["long"],
        short_stats=sides["short"],
    )


def downsample_minmax(
    points: Sequence[tuple[int, float]], max_points: int
) -> list[tuple[int, float]]:
    """Min/max-preserving downsampling that keeps global extremes and order."""
    total = len(points)
    if max_points <= 0 or total == 0:
        return []
    if total <= max_points:
        return list(points)
    if max_points == 1:
        return [min(points, key=lambda item: item[1])]
    buckets = max(1, max_points // 2)
    picked: list[int] = []
    for bucket in range(buckets):
        start = bucket * total // buckets
        end = max(start + 1, (bucket + 1) * total // buckets)
        min_index = max_index = start
        for index in range(start + 1, end):
            value = points[index][1]
            if value < points[min_index][1]:
                min_index = index
            if value > points[max_index][1]:
                max_index = index
        chosen = sorted({min_index, max_index})
        picked.extend(chosen)
    return [points[index] for index in picked]
