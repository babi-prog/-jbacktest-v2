# JBacktest v2: Global Rules (apply to EVERY phase)

## Product
Bar-by-bar manual replay/backtest trainer. Python backend (FastAPI + DuckDB + PyArrow) serves
windows of candles from Parquet; React frontend renders them with Lightweight-Charts v5.

## Hardware budget (HARD constraints)
- Windows 11, i7-1255U, 8 GB RAM total. Backend process target: < 600 MB RSS steady, < 900 MB peak.
  Browser tab target: < 300 MB JS heap.
- NEVER load a full parquet file into memory. No pandas read_parquet / pq.read_table of whole files.
  No `SELECT *` without a bounded WHERE ts range and LIMIT.
- DuckDB: one read-only connection per process, configured with
  SET memory_limit='1GB'; SET threads=2; SET preserve_insertion_order=false; SET TimeZone='UTC';
  temp_directory = output/.duckdb_tmp
- Data moves in chunks: <= 20,000 base bars per backend buffer, <= 2,000 candles per API response,
  <= 5,000 candles resident in the browser (ring buffer, trim oldest).
- Max 2 concurrent replay sessions in memory; evict least-recently-used; idle TTL 30 min.
- Use generators/iterators for anything row-wise. Avoid pandas in hot paths (allowed only in tests).

## Code rules
- Python 3.11+, full type hints, `from __future__ import annotations`, ruff-clean, pathlib only
  (Windows paths), no os.system, no global mutable state except the documented registries.
- Hot-path records: `@dataclass(slots=True)` (frozen where immutable). API DTOs: Pydantic v2.
- Time: internal and API timestamps are int epoch SECONDS UTC. Parquet column is TIMESTAMPTZ (UTC).
- One responsibility per file. Files <= 300 lines, functions <= 50 lines. No god-classes.
- No new dependency unless listed in the phase prompt. Pin versions in requirements files.
- Do NOT invent library APIs. If unsure of a signature (DuckDB, lightweight-charts v5, FastAPI), read the
  installed package source/typings (e.g. node_modules/lightweight-charts/dist/typings.d.ts) first.
- Every phase ships with tests. Never delete or weaken a prior phase's tests to make something pass.
- Windows shell is PowerShell. Use `curl.exe` (not the `curl` alias). Pass JSON via `--data "@file.json"`.

## Repo layout (final)
jbacktest/
  AGENTS.md, pyproject.toml, .gitignore
  scripts/            convert_raw_to_parquet.py, inspect_parquet.py, _converter/
  output/data/        {SYMBOL}.parquet, {SYMBOL}.meta.json, {SYMBOL}.report.json   (gitignored)
  output/journal.db   (gitignored)
  config/symbols.json
  backend/            main.py, config.py, symbols.py, store/, engine/, api/, journal/
  frontend/           Vite + React 19 + TS + Tailwind
  tests/              phase1/ phase2/ phase3(frontend tests live in frontend/src) phase5/

## Workflow rules
- Implement ONLY the current phase's scope. Do not scaffold later phases.
- When done: run every command in the phase's VERIFICATION section, paste the outputs, and STOP.
- If a verification step fails, fix the cause; do not skip or mock around it.
## Status: Phases 1-5 complete

### Run commands
Backend:
```
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```
Frontend:
```
cd frontend && npm run dev
```
Tests:
```
pytest tests -q -m "not slow"
pytest tests/phase5/test_memory.py -q -m slow
cd frontend && npm run typecheck && npm run lint && npm run test && npm run build
```
