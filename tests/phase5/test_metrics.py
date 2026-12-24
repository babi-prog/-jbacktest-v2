"""Pure metrics tests."""

from __future__ import annotations

from backend.journal.metrics import (
    compute_stats,
    downsample_minmax,
    max_drawdown,
)


def test_compute_stats_hand_fixture() -> None:
    trades = [
        {"side": "long", "pnl_net": 120.0, "r_multiple": 1.2, "bars_held": 5},
        {"side": "short", "pnl_net": -40.0, "r_multiple": -0.4, "bars_held": 3},
        {"side": "long", "pnl_net": 80.0, "r_multiple": 0.8, "bars_held": 4},
        {"side": "short", "pnl_net": -30.0, "r_multiple": -0.3, "bars_held": 2},
        {"side": "long", "pnl_net": 150.0, "r_multiple": 1.5, "bars_held": 6},
        {"side": "short", "pnl_net": -50.0, "r_multiple": -0.5, "bars_held": 4},
    ]
    equity = [
        (1, 1000.0), (2, 1120.0), (3, 1080.0), (4, 1160.0),
        (5, 1130.0), (6, 1280.0), (7, 1230.0),
    ]
    stats = compute_stats(trades, equity, 1000.0)
    assert stats["trades"] == 6
    assert stats["wins"] == 3
    assert stats["losses"] == 3
    assert stats["win_rate"] == 0.5
    assert stats["net_pnl"] == 230.0
    assert stats["gross_profit"] == 350.0
    assert stats["gross_loss"] == 120.0
    assert abs(stats["profit_factor"] - 350 / 120) < 1e-12
    assert abs(stats["expectancy"] - 230 / 6) < 1e-12
    assert abs(stats["avg_win"] - 350 / 3) < 1e-12
    assert abs(stats["avg_loss"] + 40.0) < 1e-12
    assert abs(stats["avg_r"] - 2.3 / 6) < 1e-12
    assert stats["best_trade"] == 150.0
    assert stats["worst_trade"] == -50.0
    assert stats["avg_bars_held"] == 4.0
    assert stats["max_consecutive_wins"] == 1
    assert stats["max_consecutive_losses"] == 1
    assert stats["max_drawdown_abs"] == 50.0
    assert abs(stats["max_drawdown_pct"] - 50 / 1280 * 100) < 1e-9
    assert stats["long_stats"] == {"trades": 3, "win_rate": 1.0, "net_pnl": 350.0}
    assert stats["short_stats"] == {"trades": 3, "win_rate": 0.0, "net_pnl": -120.0}


def test_max_drawdown_streaming() -> None:
    assert max_drawdown([(1, 10.0), (2, 8.0), (3, 12.0), (4, 9.0)], None) == (3.0, 25.0)


def test_downsample_minmax_keeps_global_extremes_and_order() -> None:
    points = [(i, float(i % 7)) for i in range(1000)]
    sampled = downsample_minmax(points, 20)
    assert len(sampled) <= 20
    assert min(value for _t, value in sampled) == min(value for _t, value in points)
    assert max(value for _t, value in sampled) == max(value for _t, value in points)
    assert [t for t, _v in sampled] == sorted(t for t, _v in sampled)

def test_downsample_minmax_no_op_when_small() -> None:
    points = [(1, 1.0), (2, 2.0)]
    assert downsample_minmax(points, 10) == points
