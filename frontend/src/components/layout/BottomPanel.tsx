/** Collapsible 220px bottom panel placeholder for events/fills in later phases. */

interface BottomPanelProps {
  open: boolean;
  onToggle: () => void;
}

export function BottomPanel({ open, onToggle }: BottomPanelProps) {
  return (
    <section
      className="flex min-h-0 flex-col overflow-hidden border-t border-slate-800 bg-slate-900"
      style={{ height: open ? 220 : 32 }}
    >
      <button
        type="button"
        aria-expanded={open}
        onClick={onToggle}
        className="flex h-8 shrink-0 items-center justify-between px-3 text-left text-[11px] font-semibold uppercase tracking-wider text-slate-400 hover:bg-slate-800/60"
      >
        <span>Events &amp; Trades</span>
        <span className="font-normal normal-case text-slate-500">
          {open ? "▾ Collapse" : "▸ Expand"}
        </span>
      </button>
      {open ? (
        <div className="min-h-0 flex-1 overflow-y-auto px-3 pb-3 text-xs text-slate-500">
          <div className="rounded border border-dashed border-slate-800 p-3 leading-relaxed">
            Event log, fills and trade history placeholders. Replay frames are
            currently applied directly to the chart without logging here.
          </div>
        </div>
      ) : null}
    </section>
  );
}
