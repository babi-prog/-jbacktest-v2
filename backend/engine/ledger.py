"""Account bookkeeping: cash, equity, margin, positions and closed trades."""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable

from backend.engine.models import AccountSnapshot, Bar, Position, Side, Trade
from backend.symbols import SymbolSpec

MAX_TRADES = 10_000
MAX_EQUITY_SAMPLES = 10_000


class Ledger:
    """Pure bookkeeping. Never reads market data and never decides triggers.

    Balance = initial balance + realized net PnL - commissions still open.
    Equity = balance + floating PnL marked at the last bid.
    """

    def __init__(self, spec: SymbolSpec, initial_balance: float) -> None:
        if initial_balance <= 0:
            raise ValueError("initial_balance must be positive")
        self._spec = spec
        self._initial_balance = float(initial_balance)
        self._cash = float(initial_balance)
        self._realized_pnl = 0.0
        self._positions: dict[int, Position] = {}
        self._trades: deque[Trade] = deque(maxlen=MAX_TRADES)
        self._total_trades = 0
        self._equity_samples: deque[tuple[int, float]] = deque(maxlen=MAX_EQUITY_SAMPLES)
        self._next_position_id = 1
        self._last_bid: float | None = None
        self._floating_pnl = 0.0

    # ------------------------------------------------------------------ reads
    @property
    def spec(self) -> SymbolSpec:
        return self._spec

    @property
    def initial_balance(self) -> float:
        return self._initial_balance

    @property
    def balance(self) -> float:
        return self._cash

    @property
    def realized_pnl(self) -> float:
        return self._realized_pnl

    @property
    def floating_pnl(self) -> float:
        return self._floating_pnl

    @property
    def equity(self) -> float:
        return self._cash + self._floating_pnl

    @property
    def used_margin(self) -> float:
        return sum(position.margin for position in self._positions.values())

    @property
    def free_margin(self) -> float:
        return self.equity - self.used_margin

    @property
    def positions(self) -> list[Position]:
        return list(self._positions.values())

    @property
    def trades(self) -> list[Trade]:
        return list(self._trades)

    @property
    def total_trades(self) -> int:
        return self._total_trades

    @property
    def equity_samples(self) -> list[tuple[int, float]]:
        return list(self._equity_samples)

    def get_position(self, position_id: int) -> Position:
        return self._positions[position_id]

    def account(self) -> AccountSnapshot:
        used = self.used_margin
        equity = self.equity
        margin_level = equity / used * 100.0 if used > 0 else None
        return AccountSnapshot(
            balance=self._cash,
            equity=equity,
            floating_pnl=self._floating_pnl,
            realized_pnl=self._realized_pnl,
            used_margin=used,
            free_margin=equity - used,
            margin_level=margin_level,
        )

    # ----------------------------------------------------------------- writes
    def open_position(
        self,
        *,
        side: Side,
        qty: float,
        entry_price: float,
        ts: int,
        sl: float | None,
        tp: float | None,
        risk_amount: float,
        margin: float,
    ) -> Position:
        """Open a position and charge its opening commission to cash."""
        commission = self._spec.commission_per_lot_per_side * qty
        position = Position(
            id=self._next_position_id,
            side=side,
            qty=qty,
            entry_price=entry_price,
            entry_ts=int(ts),
            sl=sl,
            tp=tp,
            commission_paid=commission,
            risk_amount=risk_amount,
            mae=0.0,
            mfe=0.0,
            margin=margin,
        )
        self._next_position_id += 1
        self._positions[position.id] = position
        self._cash -= commission
        return position

    def close_position(
        self, position_id: int, exit_price: float, ts: int, reason: str
    ) -> Trade:
        """Close a position, book gross/net PnL and return the closed trade."""
        position = self._positions.pop(position_id)
        if position.side is Side.LONG:
            gross = (exit_price - position.entry_price) * position.qty
        else:
            gross = (position.entry_price - exit_price) * position.qty
        gross *= self._spec.contract_size
        close_commission = self._spec.commission_per_lot_per_side * position.qty
        commission = position.commission_paid + close_commission
        net = gross - commission
        self._cash += gross - close_commission
        self._realized_pnl += net
        r_multiple = net / position.risk_amount if position.risk_amount > 0 else None
        trade = Trade(
            id=position.id,
            side=position.side,
            qty=position.qty,
            entry_ts=position.entry_ts,
            entry_price=position.entry_price,
            exit_ts=int(ts),
            exit_price=float(exit_price),
            exit_reason=reason,
            pnl_gross=gross,
            commission=commission,
            pnl_net=net,
            r_multiple=r_multiple,
            risk_amount=position.risk_amount,
            mae=position.mae,
            mfe=position.mfe,
            bars_held=position.bars_held,
        )
        self._trades.append(trade)
        self._total_trades += 1
        self._mark_float()
        return trade

    def track_excursions(self, bar: Bar, skip_ids: Iterable[int] = ()) -> None:
        """Update per-position MAE/MFE (price units) and bars held."""
        skipped = set(skip_ids)
        spread = self._spec.spread
        for position in self._positions.values():
            if position.id in skipped:
                continue
            if position.side is Side.LONG:
                favorable = bar.h - position.entry_price
                adverse = position.entry_price - bar.l
            else:
                favorable = position.entry_price - (bar.l + spread)
                adverse = (bar.h + spread) - position.entry_price
            position.mfe = max(position.mfe, favorable)
            position.mae = max(position.mae, adverse)
            position.bars_held += 1

    def mark(self, price_bid: float, ts: int) -> None:
        """Mark open positions to the visible bid and refresh floating PnL."""
        self._last_bid = float(price_bid)
        self._mark_float()

    def record_equity_sample(self, ts: int) -> None:
        """Append the current equity to the capped in-memory sample history."""
        self._equity_samples.append((int(ts), self.equity))

    def _mark_float(self) -> None:
        if self._last_bid is None:
            self._floating_pnl = 0.0
            return
        ask = self._last_bid + self._spec.spread
        floating = 0.0
        for position in self._positions.values():
            if position.side is Side.LONG:
                move = self._last_bid - position.entry_price
            else:
                move = position.entry_price - ask
            floating += move * position.qty * self._spec.contract_size
        self._floating_pnl = floating
