/** Modal dialog for creating a replay session. */

import { useEffect, useState } from "react";
import type { FormEvent } from "react";

import { apiErrorMessage, createSession } from "../../api/client";
import type { SymbolInfo } from "../../api/types";
import {
  TIMEFRAMES,
  isTimeframeAllowed,
  timeframeLabelFromSeconds,
  timeframeSeconds,
} from "../../lib/format";
import { useSessionStore } from "../../store/sessionStore";

interface NewSessionDialogProps {
  open: boolean;
  canClose: boolean;
  onClose: () => void;
}

const inputClass =
  "h-8 w-full rounded border border-slate-700 bg-slate-950 px-2 text-xs text-slate-100 outline-none focus:border-sky-500 disabled:opacity-50";

function toDatetimeLocal(tsSeconds: number): string {
  const date = new Date(tsSeconds * 1000);
  if (Number.isNaN(date.getTime())) return "";
  return date.toISOString().slice(0, 16);
}

function parseUtcLocal(value: string): number | null {
  if (!value) return null;
  const normalized =
    value.length === 16 ? `${value}:00Z` : value.endsWith("Z") ? value : `${value}Z`;
  const parsed = Date.parse(normalized);
  if (!Number.isFinite(parsed)) return null;
  return Math.floor(parsed / 1000);
}

function defaultViewTf(baseTfS: number): string {
  const preferred = TIMEFRAMES.find(
    (option) => option.label === "15m" && isTimeframeAllowed(option.seconds, baseTfS),
  );
  if (preferred) return preferred.label;
  const firstAllowed = TIMEFRAMES.find((option) =>
    isTimeframeAllowed(option.seconds, baseTfS),
  );
  return firstAllowed?.label ?? "15m";
}

export function NewSessionDialog({ open, canClose, onClose }: NewSessionDialogProps) {
  const symbols = useSessionStore((state) => state.symbols);
  const symbolsLoading = useSessionStore((state) => state.symbolsLoading);
  const symbolsError = useSessionStore((state) => state.symbolsError);
  const loadSymbols = useSessionStore((state) => state.loadSymbols);
  const startSession = useSessionStore((state) => state.startSession);

  const [symbol, setSymbol] = useState("");
  const [startLocal, setStartLocal] = useState("");
  const [viewTf, setViewTf] = useState("15m");
  const [balance, setBalance] = useState("10000");
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const selectedInfo =
    symbols.find((item) => item.symbol === symbol) ?? symbols[0] ?? null;

  useEffect(() => {
    if (!open) return;
    setFormError(null);
    if (symbols.length === 0) return;
    if (symbols.some((item) => item.symbol === symbol)) return;
    const first = symbols[0];
    if (!first) return;
    setSymbol(first.symbol);
    setStartLocal(toDatetimeLocal(first.first_ts));
    setViewTf(defaultViewTf(first.timeframe_s));
  }, [open, symbols, symbol]);

  useEffect(() => {
    if (!open || !canClose) return;
    const handleKeyDown = (event: KeyboardEvent): void => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [open, canClose, onClose]);

  if (!open) return null;

  function handleSymbolChange(nextSymbol: string): void {
    setSymbol(nextSymbol);
    const info: SymbolInfo | undefined = symbols.find(
      (item) => item.symbol === nextSymbol,
    );
    if (!info) return;
    setStartLocal(toDatetimeLocal(info.first_ts));
    const seconds = timeframeSeconds(viewTf);
    if (seconds === null || !isTimeframeAllowed(seconds, info.timeframe_s)) {
      setViewTf(defaultViewTf(info.timeframe_s));
    }
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (submitting) return;
    if (!symbol) {
      setFormError("Select a symbol.");
      return;
    }
    const startTs = parseUtcLocal(startLocal);
    if (startTs === null) {
      setFormError("Enter a valid UTC start time.");
      return;
    }
    const balanceValue = Number(balance);
    if (!Number.isFinite(balanceValue) || balanceValue <= 0) {
      setFormError("Initial balance must be a positive number.");
      return;
    }
    setSubmitting(true);
    setFormError(null);
    try {
      const session = await createSession({
        symbol,
        start_ts: startTs,
        view_tf: viewTf,
        initial_balance: balanceValue,
      });
      startSession(session, timeframeLabelFromSeconds(session.view_tf_s));
      onClose();
    } catch (error) {
      setFormError(apiErrorMessage(error));
    } finally {
      setSubmitting(false);
    }
  }

  const baseTfS = selectedInfo?.timeframe_s ?? 0;

  return (
    <div
      className="fixed inset-0 z-[60] flex items-center justify-center bg-black/70 p-4"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && canClose) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="new-session-title"
        className="w-full max-w-md rounded-lg border border-slate-700 bg-slate-900 p-5 shadow-2xl"
      >
        <div className="mb-4 flex items-center justify-between">
          <h1 id="new-session-title" className="text-sm font-semibold text-slate-100">
            New replay session
          </h1>
          {canClose ? (
            <button
              type="button"
              aria-label="Close dialog"
              className="rounded px-1.5 py-0.5 text-xs text-slate-400 hover:bg-slate-800 hover:text-slate-200"
              onClick={onClose}
            >
              ✕
            </button>
          ) : null}
        </div>

        {symbolsError ? (
          <div className="mb-3 flex items-center justify-between gap-2 rounded border border-red-800 bg-red-950/60 px-3 py-2 text-xs text-red-200">
            <span>Failed to load symbols: {symbolsError}</span>
            <button
              type="button"
              className="rounded border border-red-700 px-2 py-0.5 hover:bg-red-900"
              onClick={() => {
                void loadSymbols();
              }}
            >
              Retry
            </button>
          </div>
        ) : null}

        <form className="space-y-3" onSubmit={(event) => { void handleSubmit(event); }}>
          <label className="block space-y-1 text-xs text-slate-400">
            <span>Symbol</span>
            <select
              className={inputClass}
              value={symbol}
              disabled={submitting || symbols.length === 0}
              onChange={(event) => handleSymbolChange(event.target.value)}
            >
              {symbols.length === 0 ? <option value="">No symbols available</option> : null}
              {symbols.map((item) => (
                <option key={item.symbol} value={item.symbol}>
                  {item.symbol} ({item.timeframe_s}s base, {item.rows} rows)
                </option>
              ))}
            </select>
          </label>

          <label className="block space-y-1 text-xs text-slate-400">
            <span>Start time (UTC)</span>
            <input
              type="datetime-local"
              step={60}
              className={inputClass}
              value={startLocal}
              disabled={submitting || symbols.length === 0}
              onChange={(event) => setStartLocal(event.target.value)}
              required
            />
          </label>

          <div className="grid grid-cols-2 gap-3">
            <label className="block space-y-1 text-xs text-slate-400">
              <span>View timeframe</span>
              <select
                className={inputClass}
                value={viewTf}
                disabled={submitting || symbols.length === 0}
                onChange={(event) => setViewTf(event.target.value)}
              >
                {TIMEFRAMES.map((option) => {
                  const allowed =
                    baseTfS > 0 && isTimeframeAllowed(option.seconds, baseTfS);
                  return (
                    <option key={option.label} value={option.label} disabled={!allowed}>
                      {option.label}
                    </option>
                  );
                })}
              </select>
            </label>
            <label className="block space-y-1 text-xs text-slate-400">
              <span>Initial balance</span>
              <input
                type="number"
                min={1}
                step="any"
                className={inputClass}
                value={balance}
                disabled={submitting}
                onChange={(event) => setBalance(event.target.value)}
                required
              />
            </label>
          </div>

          {symbolsLoading && symbols.length === 0 ? (
            <p className="text-xs text-slate-400">Loading symbols…</p>
          ) : null}
          {!symbolsLoading && symbols.length === 0 && !symbolsError ? (
            <p className="text-xs text-slate-400">
              No symbols with parquet data were found.
            </p>
          ) : null}
          {formError ? <p className="text-xs text-red-300">{formError}</p> : null}

          <button
            type="submit"
            disabled={submitting || symbolsLoading || symbols.length === 0}
            className="h-8 w-full rounded border border-sky-700 bg-sky-600 px-3 text-xs font-semibold text-white transition-colors hover:bg-sky-500 disabled:cursor-not-allowed disabled:opacity-40"
          >
            {submitting ? "Starting…" : "Start session"}
          </button>
        </form>
      </div>
    </div>
  );
}
