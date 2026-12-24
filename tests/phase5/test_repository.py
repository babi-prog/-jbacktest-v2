"""Repository tests."""

from __future__ import annotations

import threading

from backend.engine.models import Side, Trade
from backend.journal.repository import JournalRepository


def _trade(index: int, pnl: float = 1.0) -> Trade:
    return Trade(
        id=index,
        side=Side.LONG if index % 2 == 0 else Side.SHORT,
        qty=1.0,
        entry_ts=100 + index,
        entry_price=10.0,
        exit_ts=200 + index,
        exit_price=11.0,
        exit_reason="manual",
        pnl_gross=pnl,
        commission=0.1,
        pnl_net=pnl - 0.1,
        r_multiple=1.0,
        risk_amount=5.0,
        mae=0.1,
        mfe=0.2,
        bars_held=2,
    )


def test_sessions_and_trade_pagination(repo: JournalRepository) -> None:
    repo.ensure_session("s1", "XAUUSD", 100, 1000.0)
    for i in range(12):
        repo.insert_trade("s1", "XAUUSD", _trade(i))
    sessions = repo.sessions()
    assert sessions[0]["trade_count"] == 12
    items, total = repo.list_trades("s1", limit=5, offset=0, sort="exit_ts", order="desc")
    assert total == 12
    assert len(items) == 5
    assert items[0]["exit_ts"] > items[1]["exit_ts"]
    items2, _ = repo.list_trades("s1", limit=5, offset=5)
    assert len(items2) == 5
    items3, _ = repo.list_trades("s1", limit=10, offset=10)
    assert len(items3) == 2
    assert repo.get_trade(items[0]["id"]) is not None


def test_patch_meta_and_tags(repo: JournalRepository) -> None:
    repo.ensure_session("s1", "XAUUSD", 100, 1000.0)
    repo.insert_trade("s1", "XAUUSD", _trade(1))
    item, _ = repo.list_trades("s1")
    tid = item[0]["id"]
    updated = repo.update_trade_meta(tid, notes="hello", tags=["a", "bb"])
    assert updated is not None
    assert updated["notes"] == "hello"
    assert updated["tags"] == ["a", "bb"]
    assert updated["tags"] == ["a", "bb"]


def test_equity_downsample_keeps_global_min_max(repo: JournalRepository) -> None:
    repo.ensure_session("s1", "XAUUSD", 100, 1000.0)
    rows = [(100 + i, float(i % 5) + 0.1) for i in range(500)]
    rows[100] = (200, -5.0)
    rows[250] = (350, 9.0)
    # ts must be increasing; rebuild with ts based on index
    rows = [(100 + i, (float(i % 5) + 0.1)) for i in range(500)]
    rows[100] = (200, -5.0)
    rows[250] = (350, 9.0)
    # fix ts alignment after overwrite
    rows = [(100 + i, rows[i][1]) for i in range(500)]
    repo.insert_equity_batch("s1", rows)
    sampled = repo.equity_series("s1", max_points=10)
    assert len(sampled) <= 10
    assert any(p["equity"] == -5.0 for p in sampled)
    assert any(p["equity"] == 9.0 for p in sampled)
    assert [p["t"] for p in sampled] == sorted(p["t"] for p in sampled)


def test_retention_cap(repo: JournalRepository) -> None:
    repo._equity_cap = 100
    repo.ensure_session("s1", "XAUUSD", 100, 1000.0)
    rows = [(100 + i, 10.0 + i * 0.01) for i in range(150)]
    repo.insert_equity_batch("s1", rows)
    count = repo._conn().execute(
        "SELECT COUNT(*) FROM equity_points WHERE session_id = 's1'"
    ).fetchone()[0]
    assert count < 150
    assert count >= 90


def test_concurrent_writes_no_locked(repo: JournalRepository, tmp_path) -> None:
    # two independent repositories (two connections/writers)
    repo2 = JournalRepository(repo._path)
    repo.ensure_session("s1", "XAUUSD", 100, 1000.0)
    repo2.ensure_session("s2", "XAUUSD", 100, 1000.0)
    errors: list[Exception] = []

    def worker(r: JournalRepository, sid: str) -> None:
        try:
            for i in range(200):
                r.insert_trade(sid, "XAUUSD", _trade(i))
        except Exception as exc:
            errors.append(exc)

    t1 = threading.Thread(target=worker, args=(repo, "s1"))
    t2 = threading.Thread(target=worker, args=(repo2, "s2"))
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    repo2.close()
    assert not errors
    assert repo.list_trades("s1", limit=1)[1] == 200
    assert repo.list_trades("s2", limit=1)[1] == 200


def test_export_csv_header_and_count(repo: JournalRepository) -> None:
    repo.ensure_session("s1", "XAUUSD", 100, 1000.0)
    for i in range(7):
        repo.insert_trade("s1", "XAUUSD", _trade(i))
    chunks = list(repo.export_csv_iter("s1"))
    text = "".join(chunks)
    lines = text.splitlines()
    assert lines[0].startswith("id,session_id")
    assert len(lines) == 8
    assert text.count("manual") >= 7
