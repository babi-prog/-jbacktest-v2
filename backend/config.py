"""Process-wide settings for the JBacktest backend."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_DATA_DIR = ROOT_DIR / "output" / "data"
DEFAULT_JOURNAL_DB = ROOT_DIR / "output" / "journal.db"
DEFAULT_SYMBOLS_PATH = ROOT_DIR / "config" / "symbols.json"
DEFAULT_CORS_ORIGINS = ("http://localhost:5173", "http://127.0.0.1:5173")


@dataclass(frozen=True, slots=True)
class Settings:
    """Immutable runtime settings. Tests construct this with temp paths."""

    data_dir: Path = DEFAULT_DATA_DIR
    journal_db: Path | None = None
    symbols_path: Path = DEFAULT_SYMBOLS_PATH
    chunk_rows: int = 20_000
    max_sessions: int = 2
    session_ttl_s: float = 1_800.0
    cors_origins: tuple[str, ...] = field(default=DEFAULT_CORS_ORIGINS)
    version: str = "2.0.0"

    @property
    def journal_db_path(self) -> Path:
        """Explicit journal path, else ``journal.db`` next to the data folder."""
        if self.journal_db is not None:
            return Path(self.journal_db)
        if self.data_dir == DEFAULT_DATA_DIR:
            return DEFAULT_JOURNAL_DB
        return self.data_dir.parent / "journal.db"

    def __post_init__(self) -> None:
        if self.chunk_rows < 1:
            raise ValueError("chunk_rows must be >= 1")
        if self.max_sessions < 1:
            raise ValueError("max_sessions must be >= 1")
        if self.session_ttl_s <= 0:
            raise ValueError("session_ttl_s must be positive")
