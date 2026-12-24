"""Ledger bookkeeping: PnL per symbol, commissions, equity, margin, MAE/MFE."""

from __future__ import annotations

from dataclasses import replace

import pytest

from backend.engine.ledger import Ledger
from backend.engine.models import Bar, Side
from backend.symbols import SymbolSpec

ENTRY_TS = 1_700_000_000


def open_long(ledger: Ledger, qty: float = 1.0, entry: float = 100.0, risk: float = 100.0):
    return ledger.open_position(
        side=Side.LONG,
        qty=qty,
        entry_price=entry,
        ts=ENTRY_TS,
        sl=99.0,
        tp=102.0,
        risk_amount=risk,
        margin=100.0,
    )


def open_short(ledger: Ledger, qty: float = 1.0, entry: float = 100.0, risk: float = 100.0):
    return ledger.open_position(
        side=Side.SHORT,
        qty=qty,
        entry_price=entry,
        ts=ENTRY_TS,
        sl=101.0,
        tp=98.0,
        risk_amount=risk,
        margin=100.0,
    )


@pytest.mark.parametrize(
    ("contract_size", "qty", "move", "expected"),
    [
        (100.0, 1.0, 1.0, 100.0),  # XAUUSD-style
        (100.0, 0.5, 1.0, 50.0),
        (100_000.0, 1.0, 0.0001, 10.0),  # FX-style
        (100_000.0, 0.5, 0.0002, 10.0),
        (100_000.0, 2.0, -0.0002, -40.0),
        (1.0, 1.0, 1.0, 1.0),  # index/crypto-style
        (1.0, 2.0, 0.5, 1.0),
    ],
)
def test_long_pnl_math_per_contract_size(
    contract_size: float, qty: float, move: float, expected: float
) -> None:
    spec = SymbolSpec(
        symbol="SYNTH",
        contract_size=contract_size,
        tick_size=0.01,
        spread=0.01,
        leverage=100.0,
        decimals=2,
    )
    ledger = Ledger(spec, 10_000.0)
    ledger.open_position(
        side=Side.LONG,
        qty=qty,
        entry_price=100.0,
        ts=ENTRY_TS,
        sl=99.0,
        tp=102.0,
        risk_amount=100.0,
        margin=100.0,
    )
    trade = ledger.close_position(1, 100.0 + move, ENTRY_TS + 60, "manual")
    assert trade.pnl_gross == pytest.approx(expected)
    assert trade.commission == 0.0
    assert trade.pnl_net == pytest.approx(expected)
    assert trade.r_multiple == pytest.approx(expected / 100.0)
    assert ledger.realized_pnl == pytest.approx(expected)
    assert ledger.balance == pytest.approx(10_000.0 + expected)
    assert ledger.account().equity == pytest.approx(10_000.0 + expected)


def test_short_pnl_math(specs: dict[str, SymbolSpec]) -> None:
    ledger = Ledger(specs["XAUUSD"], 10_000.0)
    open_short(ledger, qty=2.0, entry=100.0, risk=200.0)
    trade = ledger.close_position(1, 99.0, ENTRY_TS + 60, "tp")
    assert trade.pnl_gross == pytest.approx(200.0)
    assert trade.pnl_net == pytest.approx(200.0)
    assert trade.r_multiple == pytest.approx(1.0)
    assert trade.exit_reason == "tp"
    assert ledger.balance == pytest.approx(10_200.0)


def test_commissions_charged_per_side_per_lot(specs: dict[str, SymbolSpec]) -> None:
    spec = replace(specs["XAUUSD"], commission_per_lot_per_side=5.0)
    ledger = Ledger(spec, 10_000.0)
    pos = open_long(ledger, qty=2.0, entry=100.0, risk=100.0)
    assert pos.commission_paid == 10.0
    assert ledger.balance == 10_000.0 - 10.0
    trade = ledger.close_position(1, 101.0, ENTRY_TS + 60, "manual")
    assert trade.pnl_gross == pytest.approx(200.0)
    assert trade.commission == pytest.approx(20.0)
    assert trade.pnl_net == pytest.approx(180.0)
    assert trade.r_multiple == pytest.approx(1.8)
    assert ledger.balance == pytest.approx(10_000.0 + 180.0)
    assert ledger.realized_pnl == pytest.approx(180.0)
    assert ledger.account().equity == pytest.approx(10_000.0 + 180.0)


def test_mark_floating_equity_margin_and_margin_level(specs: dict[str, SymbolSpec]) -> None:
    ledger = Ledger(specs["XAUUSD"], 10_000.0)
    empty = ledger.account()
    assert empty.balance == 10_000.0
    assert empty.equity == 10_000.0
    assert empty.used_margin == 0.0
    assert empty.free_margin == 10_000.0
    assert empty.margin_level is None

    ledger.open_position(
        side=Side.LONG,
        qty=1.0,
        entry_price=100.0,
        ts=ENTRY_TS,
        sl=99.0,
        tp=102.0,
        risk_amount=100.0,
        margin=100.0,
    )
    ledger.mark(101.0, ENTRY_TS + 60)
    account = ledger.account()
    assert account.floating_pnl == pytest.approx(100.0)
    assert account.equity == pytest.approx(10_100.0)
    assert account.balance == pytest.approx(10_000.0)
    assert account.used_margin == pytest.approx(100.0)
    assert account.free_margin == pytest.approx(10_000.0)
    assert account.margin_level == pytest.approx(10_100.0)
    assert ledger.floating_pnl == pytest.approx(100.0)
    assert ledger.equity == pytest.approx(10_100.0)
    assert ledger.free_margin == pytest.approx(10_000.0)


def test_floating_short_marks_at_ask(specs: dict[str, SymbolSpec]) -> None:
    ledger = Ledger(specs["XAUUSD"], 10_000.0)  # spread 0.30
    ledger.open_position(
        side=Side.SHORT,
        qty=1.0,
        entry_price=100.0,
        ts=ENTRY_TS,
        sl=101.0,
        tp=98.0,
        risk_amount=100.0,
        margin=100.0,
    )
    ledger.mark(99.0, ENTRY_TS + 60)
    # ask = 99.3 -> (100 - 99.3) * 1 * 100 = 70
    assert ledger.floating_pnl == pytest.approx(70.0)
    assert ledger.account().equity == pytest.approx(10_070.0)


def test_mae_mfe_bars_held_and_position_closes_at_exit(specs: dict[str, SymbolSpec]) -> None:
    ledger = Ledger(specs["XAUUSD"], 10_000.0)
    pos = open_long(ledger, qty=1.0, entry=100.0, risk=100.0)
    pos_id = pos.id
    ledger.track_excursions(Bar(ts=ENTRY_TS, o=100.0, h=103.0, l=98.0, c=101.0, v=1.0))
    assert pos.mfe == pytest.approx(3.0)
    assert pos.mae == pytest.approx(2.0)
    assert pos.bars_held == 1
    ledger.track_excursions(
        Bar(ts=ENTRY_TS + 60, o=101.0, h=102.0, l=97.0, c=99.0, v=1.0), skip_ids={pos_id}
    )
    assert pos.mfe == pytest.approx(3.0)
    assert pos.mae == pytest.approx(2.0)
    assert pos.bars_held == 1
    ledger.track_excursions(Bar(ts=ENTRY_TS + 120, o=99.0, h=104.0, l=96.0, c=100.0, v=1.0))
    assert pos.mfe == pytest.approx(4.0)
    assert pos.mae == pytest.approx(4.0)
    assert pos.bars_held == 2
    trade = ledger.close_position(pos_id, 100.0, ENTRY_TS + 180, "manual")
    assert trade.mae == pytest.approx(4.0)
    assert trade.mfe == pytest.approx(4.0)
    assert trade.bars_held == 2
    assert ledger.positions == []
    with pytest.raises(KeyError):
        ledger.close_position(pos_id, 100.0, ENTRY_TS + 240, "manual")


def test_short_mae_mfe_is_ask_based(specs: dict[str, SymbolSpec]) -> None:
    ledger = Ledger(specs["XAUUSD"], 10_000.0)
    pos = open_short(ledger, qty=1.0, entry=100.0, risk=100.0)
    ledger.track_excursions(Bar(ts=ENTRY_TS, o=100.0, h=103.0, l=98.0, c=99.0, v=1.0))
    # ask_low = 98.3 -> favorable 1.7; ask_high = 103.3 -> adverse 3.3
    assert pos.mfe == pytest.approx(1.7)
    assert pos.mae == pytest.approx(3.3)


def test_risk_free_trade_has_no_r_multiple(specs: dict[str, SymbolSpec]) -> None:
    ledger = Ledger(specs["XAUUSD"], 10_000.0)
    ledger.open_position(
        side=Side.LONG,
        qty=1.0,
        entry_price=100.0,
        ts=ENTRY_TS,
        sl=None,
        tp=105.0,
        risk_amount=0.0,
        margin=100.0,
    )
    trade = ledger.close_position(1, 105.0, ENTRY_TS + 60, "tp")
    assert trade.r_multiple is None
    assert trade.risk_amount == 0.0


def test_trades_list_capped_at_ten_thousand(specs: dict[str, SymbolSpec]) -> None:
    ledger = Ledger(specs["XAUUSD"], 10_000.0)
    total = 10_005
    for index in range(total):
        pos = open_long(ledger, qty=0.01, entry=100.0, risk=1.0)
        ledger.close_position(pos.id, 100.0, ENTRY_TS + index, "manual")
    assert len(ledger.trades) == 10_000
    assert ledger.total_trades == total
    assert [trade.id for trade in ledger.trades][-1] == total
    assert ledger.trades[0].id == total - 10_000 + 1
    assert len(ledger.equity_samples) == 0


def test_equity_samples_are_capped(specs: dict[str, SymbolSpec]) -> None:
    ledger = Ledger(specs["XAUUSD"], 10_000.0)
    for index in range(10_050):
        ledger.record_equity_sample(index)
    assert len(ledger.equity_samples) == 10_000
    assert ledger.equity_samples[0][0] == 50
    assert ledger.equity_samples[-1][0] == 10_049
