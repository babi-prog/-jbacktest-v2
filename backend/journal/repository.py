"""SQLite-backed journal repository: trades, equity series, stats and exports."""

from __future__ import annotations

import csv
import io
import json
import sqlite3
import threading
import time
from collections.abc import Iterable, Iterator
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Any

from backend.journal.db import connect, migrate
from backend.journal.metrics import finalize_stats, max_drawdown

EQUITY_CAP = 200_000
TRADE_COLUMNS = (
    "id, session_id, engine_trade_id, symbol, side, qty, entry_ts, entry_price, "
    "exit_ts, exit_price, exit_reason, pnl_gross, commission, pnl_net, r_multiple, "
    "risk_amount, mae, mfe, bars_held, notes, tags"
)
CSV_COLUMNS = (
    "id", "session_id", "engine_trade_id", "symbol", "side", "qty", "entry_ts",
    "entry_price", "exit_ts", "exit_price", "exit_reason", "pnl_gross", "commission",
    "pnl_net", "r_multiple", "risk_amount", "mae", "mfe", "bars_held", "notes", "tags",
)
_SORT_COLUMNS = {"exit_ts": "exit_ts", "entry_ts": "entry_ts", "pnl_net": "pnl_net"}


def _decode_trade(row: sqlite3.Row) -> dict[str, Any]:
    item = dict(row)
    try:
        tags = json.loads(item.get("tags") or "[]")
        item["tags"] = tags if isinstance(tags, list) else []
    except (TypeError, ValueError):
        item["tags"] = []
    return item


class JournalRepository:
    """Thread-safe repository using one SQLite connection per thread."""

    def __init__(self, db_path: Path | str, *, equity_cap: int = EQUITY_CAP) -> None:
        self._path = Path(db_path)
        self._equity_cap = int(equity_cap)
        self._local = threading.local()
        self._conns: list[sqlite3.Connection] = []
        self._conn_lock = threading.Lock()
        conn = connect(self._path)
        try:
            migrate(conn)
        finally:
            conn.close()

    def _conn(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = connect(self._path)
            self._local.conn = conn
            with self._conn_lock:
                self._conns.append(conn)
        return conn

    def close(self) -> None:
        with self._conn_lock:
            conns, self._conns = self._conns, []
        for conn in conns:
            with suppress(sqlite3.Error):
                conn.close()

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        conn = self._conn()
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        conn.execute("COMMIT")

    def ensure_session(
        self,
        session_id: str,
        symbol: str,
        start_ts: int,
        initial_balance: float,
        created_at: int | None = None,
    ) -> None:
        with self._tx() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO sessions"
                " (id, symbol, start_ts, initial_balance, created_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (session_id, symbol, int(start_ts), float(initial_balance),
                 int(created_at if created_at is not None else time.time())),
            )

    def close_session(self, session_id: str, ended_at: int | None = None) -> None:
        with self._tx() as conn:
            conn.execute(
                "UPDATE sessions SET ended_at = ? WHERE id = ? AND ended_at IS NULL",
                (int(ended_at if ended_at is not None else time.time()), session_id),
            )

    def sessions(self) -> list[dict[str, Any]]:
        rows = self._conn().execute(
            "SELECT s.id, s.symbol, s.start_ts, s.initial_balance, s.created_at,"
            " COUNT(t.id) AS trade_count, COALESCE(SUM(t.pnl_net), 0.0) AS net_pnl"
            " FROM sessions s LEFT JOIN trades t ON t.session_id = s.id"
            " GROUP BY s.id ORDER BY s.created_at DESC, s.start_ts DESC"
        ).fetchall()
        return [dict(row) for row in rows]

    def _trade_params(self, session_id: str | None, symbol: str | None) -> tuple[str, list[Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if session_id:
            clauses.append("session_id = ?")
            params.append(session_id)
        if symbol:
            clauses.append("symbol = ?")
            params.append(symbol)
        return (f" WHERE {' AND '.join(clauses)}" if clauses else ""), params

    def insert_trade(self, session_id: str, symbol: str, trade: Any) -> int:
        with self._tx() as conn:
            cursor = conn.execute(
                "INSERT INTO trades (session_id, engine_trade_id, symbol, side, qty,"
                " entry_ts, entry_price, exit_ts, exit_price, exit_reason, pnl_gross,"
                " commission, pnl_net, r_multiple, risk_amount, mae, mfe, bars_held)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    session_id, int(trade.id), symbol,
                    str(getattr(trade.side, "value", trade.side)), float(trade.qty),
                    int(trade.entry_ts), float(trade.entry_price), int(trade.exit_ts),
                    float(trade.exit_price), str(trade.exit_reason), float(trade.pnl_gross),
                    float(trade.commission), float(trade.pnl_net), trade.r_multiple,
                    float(trade.risk_amount), float(trade.mae), float(trade.mfe),
                    int(trade.bars_held),
                ),
            )
            return int(cursor.lastrowid or 0)

    def insert_trades_batch(
        self, session_id: str, symbol: str, trades: Iterable[Any], chunk_size: int = 1000
    ) -> int:
        total = 0
        chunks = _chunks(trades, chunk_size)
        for chunk in chunks:
            params = [
                (
                    session_id, int(t.id), symbol,
                    str(getattr(t.side, "value", t.side)), float(t.qty),
                    int(t.entry_ts), float(t.entry_price), int(t.exit_ts),
                    float(t.exit_price), str(t.exit_reason), float(t.pnl_gross),
                    float(t.commission), float(t.pnl_net), t.r_multiple,
                    float(t.risk_amount), float(t.mae), float(t.mfe), int(t.bars_held),
                )
                for t in chunk
            ]
            with self._tx() as conn:
                conn.executemany(
                    "INSERT INTO trades (session_id, engine_trade_id, symbol, side, qty,"
                    " entry_ts, entry_price, exit_ts, exit_price, exit_reason, pnl_gross,"
                    " commission, pnl_net, r_multiple, risk_amount, mae, mfe, bars_held)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    params,
                )
            total += len(params)
        return total

    def insert_equity_batch(
        self, session_id: str, rows: Iterable[tuple[Any, ...]], chunk_size: int = 5000
    ) -> int:
        def to_params(batch: Iterable[tuple[Any, ...]]) -> list[tuple[Any, ...]]:
            params = []
            for row in batch:
                ts, equity = int(row[0]), float(row[1])
                balance = float(row[2]) if len(row) > 2 else equity
                params.append((session_id, ts, equity, balance))
            return params

        total = 0
        for chunk in _chunks(rows, chunk_size):
            with self._tx() as conn:
                conn.executemany(
                    "INSERT OR REPLACE INTO equity_points (session_id, ts, equity, balance)"
                    " VALUES (?, ?, ?, ?)",
                    to_params(chunk),
                )
            total += len(chunk)
        if total:
            self._enforce_retention(session_id)
        return total

    def _enforce_retention(self, session_id: str) -> None:
        conn = self._conn()
        count = int(
            conn.execute(
                "SELECT COUNT(*) FROM equity_points WHERE session_id = ?", (session_id,)
            ).fetchone()[0]
        )
        if count <= self._equity_cap:
            return
        half = count // 2
        with self._tx() as tx:
            tx.execute(
                "DELETE FROM equity_points WHERE session_id = ? AND ts IN ("
                " SELECT ts FROM (SELECT ts, ROW_NUMBER() OVER (ORDER BY ts) AS rn"
                " FROM equity_points WHERE session_id = ?) WHERE rn <= ? AND rn % 2 = 0)",
                (session_id, session_id, half),
            )

    def list_trades(
        self,
        session_id: str | None = None,
        symbol: str | None = None,
        limit: int = 100,
        offset: int = 0,
        sort: str = "exit_ts",
        order: str = "desc",
    ) -> tuple[list[dict[str, Any]], int]:
        column = _SORT_COLUMNS.get(sort)
        if column is None:
            raise ValueError(f"invalid sort: {sort}")
        direction = "ASC" if order.lower() == "asc" else "DESC"
        where, params = self._trade_params(session_id, symbol)
        conn = self._conn()
        total = int(conn.execute(f"SELECT COUNT(*) FROM trades{where}", params).fetchone()[0])
        rows = conn.execute(
            f"SELECT {TRADE_COLUMNS} FROM trades{where}"
            f" ORDER BY {column} {direction}, id {direction} LIMIT ? OFFSET ?",
            [*params, int(limit), int(offset)],
        ).fetchall()
        return [_decode_trade(row) for row in rows], total

    def get_trade(self, trade_id: int) -> dict[str, Any] | None:
        row = self._conn().execute(
            f"SELECT {TRADE_COLUMNS} FROM trades WHERE id = ?", (int(trade_id),)
        ).fetchone()
        return _decode_trade(row) if row is not None else None

    def update_trade_meta(
        self,
        trade_id: int,
        *,
        notes: str | None = None,
        tags: list[str] | None = None,
    ) -> dict[str, Any] | None:
        sets: list[str] = []
        params: list[Any] = []
        if notes is not None:
            sets.append("notes = ?")
            params.append(notes)
        if tags is not None:
            sets.append("tags = ?")
            params.append(json.dumps(list(tags)))
        if sets:
            with self._tx() as conn:
                conn.execute(
                    f"UPDATE trades SET {', '.join(sets)} WHERE id = ?",
                    [*params, int(trade_id)],
                )
        return self.get_trade(trade_id)

    def equity_series(
        self, session_id: str | None = None, max_points: int = 1500
    ) -> list[dict[str, float | int]]:
        conn = self._conn()
        if session_id is None:
            row = conn.execute(
                "SELECT id FROM sessions ORDER BY created_at DESC, start_ts DESC LIMIT 1"
            ).fetchone()
            if row is None:
                return []
            session_id = str(row["id"])
        session = conn.execute(
            "SELECT initial_balance FROM sessions WHERE id = ?", (session_id,)
        ).fetchone()
        initial = float(session["initial_balance"]) if session is not None else None
        total = int(
            conn.execute(
                "SELECT COUNT(*) FROM equity_points WHERE session_id = ?", (session_id,)
            ).fetchone()[0]
        )
        if total == 0 or max_points <= 0:
            return []
        cursor = conn.execute(
            "SELECT ts, equity, balance FROM equity_points WHERE session_id = ? ORDER BY ts",
            (session_id,),
        )
        return _stream_equity_points(cursor, total, max_points, initial)

    def stats(
        self, session_id: str | None = None, symbol: str | None = None
    ) -> dict[str, Any]:
        where, params = self._trade_params(session_id, symbol)
        conn = self._conn()
        agg = conn.execute(
            "SELECT COUNT(*) AS trades,"
            " COALESCE(SUM(CASE WHEN pnl_net > 0 THEN 1 ELSE 0 END), 0) AS wins,"
            " COALESCE(SUM(CASE WHEN pnl_net < 0 THEN 1 ELSE 0 END), 0) AS losses,"
            " COALESCE(SUM(pnl_net), 0.0) AS net_pnl,"
            " COALESCE(SUM(CASE WHEN pnl_net > 0 THEN pnl_net ELSE 0 END), 0.0) AS gp,"
            " COALESCE(SUM(CASE WHEN pnl_net < 0 THEN -pnl_net ELSE 0 END), 0.0) AS gl,"
            " SUM(r_multiple) AS sum_r, COUNT(r_multiple) AS r_count,"
            " AVG(bars_held) AS avg_bars,"
            " MIN(pnl_net) AS worst_trade, MAX(pnl_net) AS best_trade"
            f" FROM trades{where}",
            params,
        ).fetchone()
        sides = {"long": {"trades": 0, "wins": 0, "net_pnl": 0.0},
                 "short": {"trades": 0, "wins": 0, "net_pnl": 0.0}}
        for row in conn.execute(
            "SELECT side, COUNT(*) AS c,"
            " COALESCE(SUM(CASE WHEN pnl_net > 0 THEN 1 ELSE 0 END), 0) AS w,"
            f" COALESCE(SUM(pnl_net), 0.0) AS net FROM trades{where} GROUP BY side",
            params,
        ):
            key = "short" if str(row["side"]).lower() == "short" else "long"
            sides[key] = {"trades": int(row["c"]), "wins": int(row["w"]),
                          "net_pnl": float(row["net"])}
        for side in sides.values():
            side["win_rate"] = side["wins"] / side["trades"] if side["trades"] else 0.0
            side.pop("wins")
        streak_w = streak_l = max_w = max_l = 0
        for row in conn.execute(
            f"SELECT pnl_net FROM trades{where} ORDER BY exit_ts, id", params
        ):
            pnl = float(row["pnl_net"])
            if pnl > 0:
                streak_w += 1
                streak_l = 0
                max_w = max(max_w, streak_w)
            elif pnl < 0:
                streak_l += 1
                streak_w = 0
                max_l = max(max_l, streak_l)
            else:
                streak_w = streak_l = 0
        trades = int(agg["trades"])
        dd_abs, dd_pct = self._equity_drawdown(session_id, symbol)
        sum_r = float(agg["sum_r"] or 0.0)
        r_count = int(agg["r_count"] or 0)
        avg_bars = float(agg["avg_bars"]) if agg["avg_bars"] is not None else 0.0
        return finalize_stats(
            trades=trades, wins=int(agg["wins"]), losses=int(agg["losses"]),
            net_pnl=float(agg["net_pnl"]), gross_profit=float(agg["gp"]),
            gross_loss=float(agg["gl"]), sum_r=sum_r, r_count=r_count,
            sum_bars=avg_bars * trades,
            best_trade=float(agg["best_trade"] or 0.0),
            worst_trade=float(agg["worst_trade"] or 0.0),
            max_consecutive_wins=max_w, max_consecutive_losses=max_l,
            max_drawdown_abs=dd_abs, max_drawdown_pct=dd_pct,
            long_stats=sides["long"], short_stats=sides["short"],
        )

    def _equity_drawdown(
        self, session_id: str | None, symbol: str | None
    ) -> tuple[float, float]:
        conn = self._conn()
        if session_id:
            row = conn.execute(
                "SELECT initial_balance FROM sessions WHERE id = ?", (session_id,)
            ).fetchone()
            initial = float(row["initial_balance"]) if row is not None else None
            if symbol:
                sql = (
                    "SELECT e.ts, e.equity FROM equity_points e"
                    " JOIN sessions s ON s.id = e.session_id"
                    " WHERE e.session_id = ? AND s.symbol = ? ORDER BY e.ts"
                )
                params: list[Any] = [session_id, symbol]
            else:
                sql = (
                    "SELECT ts, equity FROM equity_points WHERE session_id = ? ORDER BY ts"
                )
                params = [session_id]
        else:
            initial = None
            if symbol:
                sql = (
                    "SELECT e.ts, e.equity FROM equity_points e"
                    " JOIN sessions s ON s.id = e.session_id"
                    " WHERE s.symbol = ? ORDER BY e.ts"
                )
                params = [symbol]
            else:
                sql = "SELECT ts, equity FROM equity_points ORDER BY ts"
                params = []
        cursor = conn.execute(sql, params)
        return max_drawdown(((int(r[0]), float(r[1])) for r in cursor), initial)

    def export_csv_iter(
        self, session_id: str | None = None, symbol: str | None = None
    ) -> Iterator[str]:
        where, params = self._trade_params(session_id, symbol)
        buffer = io.StringIO()
        csv.writer(buffer, lineterminator="\r\n").writerow(CSV_COLUMNS)
        yield buffer.getvalue()
        cursor = self._conn().execute(
            f"SELECT {TRADE_COLUMNS} FROM trades{where} ORDER BY exit_ts, id", params
        )
        for row in cursor:
            buffer = io.StringIO()
            csv.writer(buffer, lineterminator="\r\n").writerow([row[key] for key in CSV_COLUMNS])
            yield buffer.getvalue()


def _chunks(items: Iterable[Any], size: int) -> Iterator[list[Any]]:
    chunk: list[Any] = []
    for item in items:
        chunk.append(item)
        if len(chunk) >= size:
            yield chunk
            chunk = []
    if chunk:
        yield chunk


def _stream_equity_points(
    cursor: sqlite3.Cursor,
    total: int,
    max_points: int,
    initial_balance: float | None,
) -> list[dict[str, float | int]]:
    if max_points == 1:
        peak = initial_balance
        best: dict[str, float | int] | None = None
        for row in cursor:
            ts, equity, balance = int(row[0]), float(row[1]), float(row[2])
            if peak is None or equity > peak:
                peak = equity
            dd_pct = (peak - equity) / peak * 100.0 if peak > 0 else 0.0
            point = {"t": ts, "equity": equity, "balance": balance, "dd_pct": dd_pct}
            if best is None or equity < float(best["equity"]):
                best = point
        return [best] if best is not None else []
    if total <= max_points:
        result: list[dict[str, float | int]] = []
        peak = initial_balance
        for row in cursor:
            ts, equity, balance = int(row[0]), float(row[1]), float(row[2])
            if peak is None or equity > peak:
                peak = equity
            dd_pct = (peak - equity) / peak * 100.0 if peak > 0 else 0.0
            result.append({"t": ts, "equity": equity, "balance": balance, "dd_pct": dd_pct})
        return result
    buckets = max(1, max_points // 2)
    peak = initial_balance
    out: list[dict[str, float | int]] = []
    current_bucket = -1
    best_min: tuple[int, dict[str, float | int]] | None = None
    best_max: tuple[int, dict[str, float | int]] | None = None

    def flush() -> None:
        nonlocal best_min, best_max
        picked: list[tuple[int, dict[str, float | int]]] = []
        if best_min is not None:
            picked.append(best_min)
        if best_max is not None and (best_min is None or best_max[0] != best_min[0]):
            picked.append(best_max)
        picked.sort(key=lambda item: item[0])
        out.extend(item[1] for item in picked)
        best_min = best_max = None

    for index, row in enumerate(cursor):
        ts, equity, balance = int(row[0]), float(row[1]), float(row[2])
        if peak is None or equity > peak:
            peak = equity
        dd_pct = (peak - equity) / peak * 100.0 if peak > 0 else 0.0
        bucket = min(buckets - 1, index * buckets // total)
        if bucket != current_bucket:
            if current_bucket >= 0:
                flush()
            current_bucket = bucket
        point = {"t": ts, "equity": equity, "balance": balance, "dd_pct": dd_pct}
        if best_min is None or equity < best_min[1]["equity"]:
            best_min = (index, point)
        if best_max is None or equity > best_max[1]["equity"]:
            best_max = (index, point)
    if current_bucket >= 0:
        flush()
    return out
