/** 320px side panel: session details, order ticket and positions/orders. */

import type { Account, Order, Position, Side, SymbolSpec } from "../../api/types";
import { formatMoney, formatUtcDateTime, SESSION_LABELS } from "../../lib/format";
import type { MarketSession } from "../../lib/format";
import { useSessionStore } from "../../store/sessionStore";
import { OrderTicket } from "../trade/OrderTicket";
import { PositionsPanel } from "../trade/PositionsPanel";

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center justify-between gap-2 py-1">
      <span className="text-slate-500">{label}</span>
      <span className="truncate font-mono text-slate-200">{value}</span>
    </div>
  );
}

function sessionLabel(value: string | null): string {
  if (!value) return "-";
  return SESSION_LABELS[value as MarketSession] ?? value;
}

function SectionTitle({ children }: { children: string }) {
  return (
    <h2 className="mb-1 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
      {children}
    </h2>
  );
}

function InstrumentSection({
  symbol,
  baseTfS,
  viewTf,
  spec,
}: {
  symbol: string | null;
  baseTfS: number | null;
  viewTf: string | null;
  spec: SymbolSpec | null;
}) {
  return (
    <section>
      <SectionTitle>Instrument</SectionTitle>
      <div className="rounded border border-slate-800 bg-slate-950/50 px-2 py-1">
        <Row label="Symbol" value={symbol ?? "-"} />
        <Row label="Base TF" value={baseTfS ? `${baseTfS}s` : "-"} />
        <Row label="View TF" value={viewTf ?? "-"} />
        <Row label="Tick size" value={spec ? String(spec.tick_size) : "-"} />
        <Row label="Decimals" value={spec ? String(spec.decimals) : "-"} />
        <Row label="Spread" value={spec ? String(spec.spread) : "-"} />
        <Row label="Leverage" value={spec ? `1:${spec.leverage}` : "-"} />
      </div>
    </section>
  );
}

function CursorSection({
  cursorTs,
  marketSession,
}: {
  cursorTs: number | null;
  marketSession: string | null;
}) {
  return (
    <section>
      <SectionTitle>Replay cursor</SectionTitle>
      <div className="rounded border border-slate-800 bg-slate-950/50 px-2 py-1">
        <Row label="UTC time" value={formatUtcDateTime(cursorTs)} />
        <Row label="Market" value={sessionLabel(marketSession)} />
      </div>
    </section>
  );
}

function AccountSection({
  account,
  positions,
  pendingOrders,
}: {
  account: Account | null;
  positions: Position[];
  pendingOrders: Order[];
}) {
  return (
    <section>
      <SectionTitle>Account</SectionTitle>
      <div className="rounded border border-slate-800 bg-slate-950/50 px-2 py-1">
        <Row label="Balance" value={formatMoney(account?.balance)} />
        <Row label="Equity" value={formatMoney(account?.equity)} />
        <Row label="Floating PnL" value={formatMoney(account?.floating_pnl)} />
        <Row label="Used margin" value={formatMoney(account?.used_margin)} />
        <Row label="Positions" value={String(positions.length)} />
        <Row label="Pending orders" value={String(pendingOrders.length)} />
      </div>
    </section>
  );
}

function PanelHeader({ onClose }: { onClose?: () => void }) {
  return (
    <div className="flex h-10 shrink-0 items-center justify-between border-b border-slate-800 px-3">
      <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">
        Session
      </span>
      {onClose ? (
        <button
          type="button"
          aria-label="Close side panel"
          className="rounded px-1.5 py-0.5 text-xs text-slate-400 hover:bg-slate-800 hover:text-slate-200 lg:hidden"
          onClick={onClose}
        >
          ×
        </button>
      ) : null}
    </div>
  );
}

interface SidePanelProps {
  onClose?: () => void;
  onCreateDraft: (side: Side) => void;
  onRequestCloseAll: () => void;
}

export function SidePanel({
  onClose,
  onCreateDraft,
  onRequestCloseAll,
}: SidePanelProps) {
  const symbol = useSessionStore((state) => state.symbol);
  const symbols = useSessionStore((state) => state.symbols);
  const baseTfS = useSessionStore((state) => state.baseTfS);
  const viewTf = useSessionStore((state) => state.viewTf);
  const cursorTs = useSessionStore((state) => state.cursorTs);
  const marketSession = useSessionStore((state) => state.marketSession);
  const account = useSessionStore((state) => state.account);
  const positions = useSessionStore((state) => state.positions);
  const pendingOrders = useSessionStore((state) => state.pendingOrders);
  const info = symbols.find((item) => item.symbol === symbol) ?? null;
  const spec = info?.spec ?? null;

  return (
    <aside className="flex h-full w-[320px] flex-col border-r border-slate-800 bg-slate-900/95">
      <PanelHeader onClose={onClose} />
      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-3 text-xs">
        <OrderTicket spec={spec} onCreateDraft={onCreateDraft} />
        <PositionsPanel spec={spec} onRequestCloseAll={onRequestCloseAll} />
        <AccountSection account={account} positions={positions} pendingOrders={pendingOrders} />
        <InstrumentSection symbol={symbol} baseTfS={baseTfS} viewTf={viewTf} spec={spec} />
        <CursorSection cursorTs={cursorTs} marketSession={marketSession} />
      </div>
    </aside>
  );
}
