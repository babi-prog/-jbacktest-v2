/** Virtualized, server-paged journal trade table. */

import { useRef } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";

import type { JournalTrade } from "../../api/types";
import { useJournalStore } from "../../store/journalStore";
import { formatMoney, formatUtcDateTime } from "../../lib/format";
import { formatR, pnlColorClass } from "../../lib/journalFormat";

interface TradeTableProps {
  onSelectTrade: (trade: JournalTrade) => void;
}

function SortHeader({
  label,
  field,
}: {
  label: string;
  field: "entry_ts" | "pnl_net";
}) {
  const sort = useJournalStore((state) => state.sort);
  const order = useJournalStore((state) => state.order);
  const setSort = useJournalStore((state) => state.setSort);
  const active = sort === field;
  return (
    <button
      type="button"
      onClick={() =>
        setSort(field, active && order === "desc" ? "asc" : "desc")
      }
      className="text-left text-[10px] font-semibold uppercase tracking-wider text-slate-400 hover:text-slate-200"
    >
      {label}
      {active ? (order === "desc" ? " ▾" : " ▴") : ""}
    </button>
  );
}

export function TradeTable({ onSelectTrade }: TradeTableProps) {
  const trades = useJournalStore((state) => state.trades);
  const total = useJournalStore((state) => state.total);
  const page = useJournalStore((state) => state.page);
  const loading = useJournalStore((state) => state.tradesLoading);
  const loadTrades = useJournalStore((state) => state.loadTrades);
  const pageSize = 100;
  const pageCount = Math.max(1, Math.ceil(total / pageSize));

  const parentRef = useRef<HTMLDivElement | null>(null);
  const virtualizer = useVirtualizer({
    count: trades.length,
    getScrollElement: () => parentRef.current,
    estimateSize: () => 26,
    overscan: 6,
  });

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-2">
      <div
        ref={parentRef}
        className="min-h-0 flex-1 overflow-auto rounded border border-slate-800"
        style={{ height: 180 }}
      >
        <div
          style={{
            height: virtualizer.getTotalSize(),
            width: "100%",
            position: "relative",
          }}
        >
          {virtualizer.getVirtualItems().map((virtualRow) => {
            const trade = trades[virtualRow.index];
            if (!trade) return null;
            return (
              <button
                key={trade.id}
                type="button"
                onClick={() => onSelectTrade(trade)}
                className="absolute left-0 top-0 flex w-full items-center gap-2 border-b border-slate-800 px-2 text-left font-mono text-[10px] text-slate-300 hover:bg-slate-800/60"
                style={{
                  height: virtualRow.size,
                  transform: `translateY(${virtualRow.start}px)`,
                }}
              >
                <span className="w-24 shrink-0 text-slate-400">
                  {formatUtcDateTime(trade.entry_ts)}
                </span>
                <span
                  className={`w-12 shrink-0 ${
                    trade.side === "long" ? "text-emerald-300" : "text-red-300"
                  }`}
                >
                  {trade.side.toUpperCase()}
                </span>
                <span className="w-12 shrink-0">{trade.qty.toFixed(2)}</span>
                <span className="w-16 shrink-0">
                  {trade.entry_price.toFixed(2)}
                </span>
                <span className="w-16 shrink-0">
                  {trade.exit_price.toFixed(2)}
                </span>
                <span className="w-16 shrink-0 text-slate-400">
                  {trade.exit_reason}
                </span>
                <span className={`w-20 shrink-0 ${pnlColorClass(trade.pnl_net)}`}>
                  {formatMoney(trade.pnl_net)}
                </span>
                <span className="w-12 shrink-0">{formatR(trade.r_multiple)}</span>
              </button>
            );
          })}
        </div>
      </div>

      <div className="flex items-center justify-between text-[10px] text-slate-400">
        <div className="flex gap-2">
          <SortHeader label="Entry time" field="entry_ts" />
          <SortHeader label="PnL" field="pnl_net" />
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            disabled={page <= 0 || loading}
            onClick={() => void loadTrades(page - 1)}
            className="rounded border border-slate-700 px-2 py-0.5 disabled:opacity-40"
          >
            Prev
          </button>
          <span>
            Page {page + 1} / {pageCount} ({total} trades)
          </span>
          <button
            type="button"
            disabled={page + 1 >= pageCount || loading}
            onClick={() => void loadTrades(page + 1)}
            className="rounded border border-slate-700 px-2 py-0.5 disabled:opacity-40"
          >
            Next
          </button>
        </div>
      </div>
    </div>
  );
}
