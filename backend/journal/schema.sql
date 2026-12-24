CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    symbol TEXT NOT NULL,
    start_ts INTEGER NOT NULL,
    initial_balance REAL NOT NULL,
    created_at INTEGER NOT NULL,
    ended_at INTEGER NULL
);

CREATE TABLE IF NOT EXISTS trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    engine_trade_id INTEGER NOT NULL,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL,
    qty REAL NOT NULL,
    entry_ts INTEGER NOT NULL,
    entry_price REAL NOT NULL,
    exit_ts INTEGER NOT NULL,
    exit_price REAL NOT NULL,
    exit_reason TEXT NOT NULL,
    pnl_gross REAL NOT NULL,
    commission REAL NOT NULL,
    pnl_net REAL NOT NULL,
    r_multiple REAL NULL,
    risk_amount REAL NOT NULL,
    mae REAL NOT NULL,
    mfe REAL NOT NULL,
    bars_held INTEGER NOT NULL,
    notes TEXT NOT NULL DEFAULT '',
    tags TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS equity_points (
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    ts INTEGER NOT NULL,
    equity REAL NOT NULL,
    balance REAL NOT NULL,
    PRIMARY KEY (session_id, ts)
);

CREATE INDEX IF NOT EXISTS idx_trades_session_exit ON trades(session_id, exit_ts);
CREATE INDEX IF NOT EXISTS idx_trades_symbol ON trades(symbol);
CREATE INDEX IF NOT EXISTS idx_equity_session_ts ON equity_points(session_id, ts);
