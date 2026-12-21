/** Pure translation of replay events and fills into toasts and chart markers. */

import type { EngineEvent, Fill, Side, Trade } from "../api/types";

export type ToastTone = "info" | "success" | "error" | "warn";

export interface Toast {
  id: number;
  text: string;
  tone: ToastTone;
}

export interface TradeMarker {
  id: string;
  kind: "entry" | "exit";
  ts: number;
  price: number;
  side: Side;
  pnl?: number;
  reason?: string;
  qty?: number;
}

export function signedMoney(value: number): string {
  if (!Number.isFinite(value)) return "-";
  const sign = value >= 0 ? "+" : "-";
  const formatted = new Intl.NumberFormat("en-US", {
    minimumFractionDigits: 0,
    maximumFractionDigits: 2,
  }).format(Math.abs(value));
  return `${sign}$${formatted}`;
}

function asNumber(value: unknown): number | null {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function asSide(value: unknown): Side {
  return value === "short" ? "short" : "long";
}

export function eventMarker(event: EngineEvent): TradeMarker | null {
  const payload = event.payload;
  if (event.type === "fill") {
    if (payload.kind !== "open") return null;
    const price = asNumber(payload.price);
    if (price === null) return null;
    const positionId = payload.position_id ?? "x";
    return {
      id: `fill-${String(positionId)}-${event.ts}`,
      kind: "entry",
      ts: event.ts,
      price,
      side: asSide(payload.side),
      qty: asNumber(payload.qty) ?? undefined,
    };
  }
  if (event.type === "close") {
    const price = asNumber(payload.exit_price);
    if (price === null) return null;
    const tradeId = payload.trade_id ?? `${event.ts}-${price}`;
    return {
      id: `close-${String(tradeId)}`,
      kind: "exit",
      ts: event.ts,
      price,
      side: asSide(payload.side),
      pnl: asNumber(payload.pnl_net) ?? undefined,
      reason: typeof payload.exit_reason === "string" ? payload.exit_reason : undefined,
      qty: asNumber(payload.qty) ?? undefined,
    };
  }
  return null;
}

export function eventToast(event: EngineEvent): { text: string; tone: ToastTone } | null {
  const payload = event.payload;
  if (event.type === "fill" && payload.kind === "open") {
    const side = asSide(payload.side).toUpperCase();
    const qty = asNumber(payload.qty);
    const price = asNumber(payload.price);
    if (qty === null || price === null) return null;
    return { text: `Filled ${side} ${qty} @ ${price}`, tone: "info" };
  }
  if (event.type === "close") {
    const reason = String(payload.exit_reason ?? "");
    const pnl = asNumber(payload.pnl_net) ?? 0;
    if (reason === "tp") return { text: `TP hit ${signedMoney(pnl)}`, tone: "success" };
    if (reason === "sl") return { text: `SL hit ${signedMoney(pnl)}`, tone: "error" };
    if (reason === "stop_out") return null;
    if (reason === "manual") return { text: `Closed ${signedMoney(pnl)}`, tone: "info" };
    return { text: `Closed ${reason || "position"} ${signedMoney(pnl)}`, tone: "info" };
  }
  if (event.type === "stop_out") {
    return { text: "Stop-out", tone: "warn" };
  }
  return null;
}

export function eventPausesAutoplay(event: EngineEvent): boolean {
  return event.type === "fill" || event.type === "close" || event.type === "stop_out";
}

export function fillMarker(fill: Fill): TradeMarker {
  return {
    id: `fill-${fill.position_id}-${fill.ts}`,
    kind: "entry",
    ts: fill.ts,
    price: fill.price,
    side: fill.side,
    qty: fill.qty,
  };
}

export function closeMarker(trade: Trade): TradeMarker {
  return {
    id: `close-${trade.id}`,
    kind: "exit",
    ts: trade.exit_ts,
    price: trade.exit_price,
    side: trade.side,
    pnl: trade.pnl_net,
    reason: trade.exit_reason,
    qty: trade.qty,
  };
}

export function closeToast(trade: Trade): { text: string; tone: ToastTone } {
  const reason = trade.exit_reason;
  if (reason === "tp") return { text: `TP hit ${signedMoney(trade.pnl_net)}`, tone: "success" };
  if (reason === "sl") return { text: `SL hit ${signedMoney(trade.pnl_net)}`, tone: "error" };
  if (reason === "stop_out") return { text: "Stop-out", tone: "warn" };
  return { text: `Closed ${signedMoney(trade.pnl_net)}`, tone: "info" };
}
