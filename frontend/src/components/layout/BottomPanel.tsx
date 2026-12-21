/** Collapsible bottom panel with open positions, pending orders and event placeholders. */

import type { SymbolSpec } from "../../api/types";
import { JournalTab } from "../journal/JournalTab";

interface BottomPanelProps {
  open: boolean;
  onToggle: () => void;
  spec: SymbolSpec | null;
  onRequestCloseAll: () => void;
  onGoToTrade?: (entryTs: number) => void;
}

export function BottomPanel({
  open,
  onToggle,
  spec,
  onGoToTrade,
}: BottomPanelProps) {
  return (
    <section
      className="flex min-h-0 flex-col overflow-hidden border-t border-slate-800 bg-slate-900"
      style={{ height: open ? 320 : 32 }}
    >
      <button
        type="button"
        aria-expanded={open}
        onClick={onToggle}
        className="flex h-8 shrink-0 items-center justify-between px-3 text-left text-[11px] font-semibold uppercase tracking-wider text-slate-400 hover:bg-slate-800/60"
      >
        <span>Positions &amp; Trades</span>
        <span className="font-normal normal-case text-slate-500">
          {open ? "▾ Collapse" : "▸ Expand"}
        </span>
      </button>
      {open ? (
        <div className="min-h-0 flex-1 overflow-hidden px-3 pb-3 text-xs text-slate-500">
          <JournalTab spec={spec} onGoToTrade={onGoToTrade} />
        </div>
      ) : null}
    </section>
  );
}
