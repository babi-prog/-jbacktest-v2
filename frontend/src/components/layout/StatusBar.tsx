/** Bottom status strip: symbol, UTC cursor, market badge, balances, buffer size. */

import {
  SESSION_LABELS,
  formatMoney,
  formatUtcDateTime,
} from "../../lib/format";
import type { MarketSession } from "../../lib/format";
import { MAX_CANDLES } from "../../store/candleBuffer";
import { useSessionStore } from "../../store/sessionStore";

const SESSION_STYLES: Record<MarketSession, string> = {
  asia: "bg-sky-950 text-sky-300 border-sky-800",
  london: "bg-violet-950 text-violet-300 border-violet-800",
  newyork: "bg-amber-950 text-amber-300 border-amber-800",
  off: "bg-slate-800 text-slate-400 border-slate-700",
};

function MarketBadge({ session }: { session: string | null }) {
  if (!session) {
    return <span className="text-slate-600">Market —</span>;
  }
  const key = session as MarketSession;
  const label = SESSION_LABELS[key] ?? session;
  const style = SESSION_STYLES[key] ?? SESSION_STYLES.off;
  return (
    <span
      className={`rounded border px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${style}`}
    >
      {label}
    </span>
  );
}

export function StatusBar() {
  const symbol = useSessionStore((state) => state.symbol);
  const cursorTs = useSessionStore((state) => state.cursorTs);
  const marketSession = useSessionStore((state) => state.marketSession);
  const account = useSessionStore((state) => state.account);
  const bufferLength = useSessionStore((state) => state.bufferLength);
  const historyLoading = useSessionStore((state) => state.historyLoading);
  const playing = useSessionStore((state) => state.playing);

  return (
    <footer className="flex h-7 items-center gap-3 overflow-x-auto whitespace-nowrap border-t border-slate-800 bg-slate-900 px-3 font-mono text-[11px] text-slate-400">
      <span className="font-semibold text-slate-200">{symbol ?? "—"}</span>
      <span className="text-slate-700">|</span>
      <span>
        Cursor <span className="text-slate-300">{formatUtcDateTime(cursorTs)}</span>
      </span>
      <MarketBadge session={marketSession} />
      <span className="text-slate-700">|</span>
      <span title="Read-only account snapshot">
        Balance{" "}
        <span className="text-slate-300">{formatMoney(account?.balance)}</span>
      </span>
      <span>
        Equity{" "}
        <span className="text-slate-300">{formatMoney(account?.equity)}</span>
      </span>
      <span className="text-slate-700">|</span>
      <span>
        Buffer{" "}
        <span className="text-slate-300">
          {bufferLength}/{MAX_CANDLES}
        </span>
      </span>
      {historyLoading ? (
        <span className="text-sky-300">Loading history…</span>
      ) : null}
      {playing ? <span className="text-emerald-300">Playing</span> : null}
    </footer>
  );
}
