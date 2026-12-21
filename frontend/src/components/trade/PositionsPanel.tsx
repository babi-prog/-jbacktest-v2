/** Open positions and pending orders with close/cancel actions. */

import type { PendingOrder, Position, SymbolSpec } from "../../api/types";
import { formatMoney } from "../../lib/format";
import { useTradeStore } from "../../store/tradeStore";

function fmtPrice(value: number | null, spec: SymbolSpec | null): string {
  if (value === null) return "-";
  return value.toFixed(spec?.decimals ?? 2);
}

function SideBadge({ side }: { side: "long" | "short" }) {
  const cls = side === "long"
    ? "border-emerald-800 bg-emerald-950/70 text-emerald-300"
    : "border-red-800 bg-red-950/70 text-red-300";
  return (
    <span className={`rounded border px-1 py-0.5 text-[9px] font-semibold uppercase ${cls}`}>
      {side === "long" ? "LONG" : "SHORT"}
    </span>
  );
}

function PositionRow({
  position,
  spec,
}: {
  position: Position;
  spec: SymbolSpec | null;
}) {
  return (
    <div className="rounded border border-slate-800 bg-slate-950/50 px-2 py-1.5">
      <div className="flex items-center justify-between gap-1">
        <div className="flex items-center gap-1.5">
          <SideBadge side={position.side} />
          <span className="font-mono text-[11px] text-slate-200">{position.qty.toFixed(2)} lots</span>
        </div>
        <button
          type="button"
          onClick={() => { void useTradeStore.getState().closePosition(position.id); }}
          className="rounded border border-slate-700 bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-300 hover:bg-slate-700"
        >
          Close
        </button>
      </div>
      <div className="mt-1 grid grid-cols-3 gap-1 font-mono text-[10px] text-slate-400">
        <span>E {fmtPrice(position.entry_price, spec)}</span>
        <span className="text-red-300">SL {fmtPrice(position.sl, spec)}</span>
        <span className="text-emerald-300">TP {fmtPrice(position.tp, spec)}</span>
      </div>
      <div className="mt-0.5 flex justify-between font-mono text-[10px] text-slate-500">
        <span>Risk {formatMoney(position.risk_amount)}</span>
        <span>Margin {formatMoney(position.margin)}</span>
      </div>
    </div>
  );
}

function OrderRow({
  order,
  spec,
}: {
  order: PendingOrder;
  spec: SymbolSpec | null;
}) {
  return (
    <div className="rounded border border-slate-800 bg-slate-950/50 px-2 py-1.5">
      <div className="flex items-center justify-between gap-1">
        <div className="flex items-center gap-1.5">
          <SideBadge side={order.side} />
          <span className="text-[10px] uppercase text-slate-400">{order.type}</span>
          <span className="font-mono text-[11px] text-slate-200">{order.qty.toFixed(2)}</span>
        </div>
        <button
          type="button"
          onClick={() => { void useTradeStore.getState().cancelOrder(order.id); }}
          className="rounded border border-slate-700 bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-300 hover:bg-slate-700"
        >
          Cancel
        </button>
      </div>
      <div className="mt-1 grid grid-cols-3 gap-1 font-mono text-[10px] text-slate-400">
        <span>P {fmtPrice(order.price, spec)}</span>
        <span className="text-red-300">SL {fmtPrice(order.sl, spec)}</span>
        <span className="text-emerald-300">TP {fmtPrice(order.tp, spec)}</span>
      </div>
    </div>
  );
}

function PanelHeading({
  title,
  count,
  action,
}: {
  title: string;
  count: number;
  action?: { label: string; onClick: () => void };
}) {
  return (
    <div className="mb-1 flex items-center justify-between">
      <h2 className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
        {title} ({count})
      </h2>
      {action && count > 0 ? (
        <button
          type="button"
          onClick={action.onClick}
          className="rounded border border-red-900 bg-red-950/50 px-1.5 py-0.5 text-[10px] text-red-300 hover:bg-red-900/60"
        >
          {action.label}
        </button>
      ) : null}
    </div>
  );
}

export function PositionsPanel({
  spec,
  onRequestCloseAll,
}: {
  spec: SymbolSpec | null;
  onRequestCloseAll?: () => void;
}) {
  const positions = useTradeStore((state) => state.positions);
  const pendingOrders = useTradeStore((state) => state.pendingOrders);
  const closeAll = onRequestCloseAll ?? (() => {
    void useTradeStore.getState().closeAllPositions();
  });

  return (
    <div className="space-y-4">
      <section>
        <PanelHeading
          title="Positions"
          count={positions.length}
          action={{ label: "Close all (X)", onClick: closeAll }}
        />
        <div className="space-y-1.5">
          {positions.length === 0 ? (
            <p className="rounded border border-dashed border-slate-800 px-2 py-2 text-slate-500">
              No open positions.
            </p>
          ) : positions.map((position) => (
            <PositionRow key={position.id} position={position} spec={spec} />
          ))}
        </div>
      </section>
      <section>
        <PanelHeading title="Pending orders" count={pendingOrders.length} />
        <div className="space-y-1.5">
          {pendingOrders.length === 0 ? (
            <p className="rounded border border-dashed border-slate-800 px-2 py-2 text-slate-500">
              No pending orders.
            </p>
          ) : pendingOrders.map((order) => (
            <OrderRow key={order.id} order={order} spec={spec} />
          ))}
        </div>
      </section>
    </div>
  );
}
