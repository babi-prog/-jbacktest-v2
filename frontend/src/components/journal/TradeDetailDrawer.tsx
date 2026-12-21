/** Trade detail drawer with notes/tags editing. */

import { useEffect, useState } from "react";

import type { JournalTrade } from "../../api/types";
import { useJournalStore } from "../../store/journalStore";
import { formatMoney, formatUtcDateTime } from "../../lib/format";
import { formatR } from "../../lib/journalFormat";

interface TradeDetailDrawerProps {
  trade: JournalTrade | null;
  onClose: () => void;
  onGoToTrade?: (entryTs: number) => void;
}

export function TradeDetailDrawer({
  trade,
  onClose,
  onGoToTrade,
}: TradeDetailDrawerProps) {
  const updateTrade = useJournalStore((state) => state.updateTrade);
  const [notes, setNotes] = useState("");
  const [tagInput, setTagInput] = useState("");
  const [tags, setTags] = useState<string[]>([]);

  useEffect(() => {
    if (!trade) return;
    setNotes(trade.notes ?? "");
    setTags(trade.tags ?? []);
    setTagInput("");
  }, [trade]);

  if (!trade) return null;

  function addTag(): void {
    const value = tagInput.trim();
    if (!value || tags.includes(value) || tags.length >= 10) return;
    if (value.length > 24) return;
    setTags((current) => [...current, value]);
    setTagInput("");
  }

  async function save(): Promise<void> {
    if (!trade) return;
    await updateTrade(trade.id, { notes, tags });
  }

  return (
    <div className="fixed inset-y-0 right-0 z-50 w-full max-w-md border-l border-slate-800 bg-slate-900 p-4 shadow-2xl">
      <div className="mb-3 flex items-center justify-between">
        <h2 className="text-sm font-semibold text-slate-100">
          Trade #{trade.id}
        </h2>
        <button
          type="button"
          onClick={onClose}
          className="rounded px-2 py-0.5 text-xs text-slate-400 hover:bg-slate-800"
        >
          Close
        </button>
      </div>

      <div className="space-y-3 text-xs text-slate-300">
        <div className="grid grid-cols-2 gap-2 rounded border border-slate-800 bg-slate-950/50 p-2 font-mono">
          <span>Side: {trade.side.toUpperCase()}</span>
          <span>Qty: {trade.qty.toFixed(2)}</span>
          <span>Entry: {formatUtcDateTime(trade.entry_ts)}</span>
          <span>Exit: {formatUtcDateTime(trade.exit_ts)}</span>
          <span>Entry px: {trade.entry_price.toFixed(2)}</span>
          <span>Exit px: {trade.exit_price.toFixed(2)}</span>
          <span>Reason: {trade.exit_reason}</span>
          <span>PnL: {formatMoney(trade.pnl_net)}</span>
          <span>R: {formatR(trade.r_multiple)}</span>
          <span>Bars: {trade.bars_held}</span>
          <span>MAE: {trade.mae.toFixed(2)}</span>
          <span>MFE: {trade.mfe.toFixed(2)}</span>
          <span>Risk: {formatMoney(trade.risk_amount)}</span>
        </div>

        <label className="block space-y-1">
          <span className="text-slate-400">Notes</span>
          <textarea
            value={notes}
            maxLength={2000}
            onChange={(event) => setNotes(event.target.value)}
            className="h-24 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-slate-100"
          />
        </label>

        <div className="space-y-1">
          <span className="text-slate-400">Tags</span>
          <div className="flex gap-1">
            <input
              value={tagInput}
              maxLength={24}
              onChange={(event) => setTagInput(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter") {
                  event.preventDefault();
                  addTag();
                }
              }}
              className="h-7 flex-1 rounded border border-slate-700 bg-slate-950 px-2 text-xs text-slate-100"
              placeholder="Add tag"
            />
            <button
              type="button"
              onClick={addTag}
              className="rounded border border-slate-700 px-2 text-xs text-slate-300"
            >
              Add
            </button>
          </div>
          <div className="flex flex-wrap gap-1">
            {tags.map((tag) => (
              <button
                key={tag}
                type="button"
                onClick={() => setTags((current) => current.filter((item) => item !== tag))}
                className="rounded border border-slate-700 bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-300"
              >
                {tag} ×
              </button>
            ))}
          </div>
        </div>

        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => { void save(); }}
            className="rounded border border-sky-700 bg-sky-600 px-3 py-1 text-xs font-semibold text-white"
          >
            Save
          </button>
          {onGoToTrade ? (
            <button
              type="button"
              onClick={() => onGoToTrade(trade.entry_ts)}
              className="rounded border border-slate-700 px-3 py-1 text-xs text-slate-300"
            >
              Go to trade
            </button>
          ) : null}
        </div>
      </div>
    </div>
  );
}
