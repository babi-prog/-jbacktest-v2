/** Pure trade-box model: line geometry, labels, colours and hit-test picks. */

import type {
  OrderDraft,
  PendingOrder,
  Position,
  PreviewResult,
  SymbolSpec,
} from "../../api/types";

export type TradeBoxLineKind = "entry" | "sl" | "tp";

export interface TradeBoxLine {
  id: string;
  price: number;
  color: string;
  label: string;
  draggable: boolean;
  width: number;
}

export interface TradeBoxZone {
  color: string;
  from: number;
  to: number;
}

export interface TradeBoxModel {
  lines: TradeBoxLine[];
  zones: TradeBoxZone[];
}

export const EMPTY_TRADE_BOX_MODEL: TradeBoxModel = { lines: [], zones: [] };

export const TRADE_COLORS = {
  entry: "#3b82f6",
  entryMuted: "#60a5fa",
  sl: "#ef4444",
  tp: "#22c55e",
  riskZone: "rgba(239, 68, 68, 0.10)",
  rewardZone: "rgba(34, 197, 94, 0.09)",
} as const;

export interface TradeBoxInput {
  draft: OrderDraft | null;
  preview: PreviewResult | null;
  positions: readonly Position[];
  pendingOrders: readonly PendingOrder[];
  balance: number | null;
  spec: SymbolSpec | null;
}

function money(value: number): string {
  return Math.abs(value).toFixed(2);
}

function slLabel(risk: number, balance: number | null, fallbackPct: number): string {
  const pct = balance && balance > 0 ? (risk / balance) * 100 : fallbackPct;
  return `SL -$${money(risk)} (${pct.toFixed(2)}%)`;
}

function tplabel(reward: number, risk: number, previewRr?: number | null): string {
  const computed = risk > 0 ? reward / risk : 0;
  const rr = previewRr !== null && previewRr !== undefined && Number.isFinite(previewRr) ? previewRr : computed;
  return `TP +$${money(reward)} (RR ${rr.toFixed(1)})`;
}

function pushZones(
  zones: TradeBoxZone[],
  entry: number,
  sl: number | null,
  tp: number | null,
): void {
  if (sl !== null) zones.push({ color: TRADE_COLORS.riskZone, from: entry, to: sl });
  if (tp !== null) zones.push({ color: TRADE_COLORS.rewardZone, from: entry, to: tp });
}

function draftGroup(
  input: TradeBoxInput,
  lines: TradeBoxLine[],
  zones: TradeBoxZone[],
): void {
  const { draft, preview, balance } = input;
  if (!draft) return;
  const qty = preview ? `${preview.qty.toFixed(2)} lots` : "… lots";
  const risk = preview?.risk_amount;
  const reward = preview?.reward_amount;
  const riskLabel = risk === undefined || risk === null
    ? "SL"
    : slLabel(risk, balance, draft.riskPct);
  const rewardLabel = reward === undefined || reward === null || risk === undefined || risk === null
    ? "TP"
    : tplabel(reward, risk, preview?.rr);
  lines.push({
    id: "draft:entry",
    price: draft.entry,
    color: TRADE_COLORS.entry,
    label: qty,
    draggable: draft.type !== "market",
    width: 2,
  });
  if (draft.sl !== null) {
    lines.push({
      id: "draft:sl",
      price: draft.sl,
      color: TRADE_COLORS.sl,
      label: riskLabel,
      draggable: true,
      width: 2,
    });
  }
  if (draft.tp !== null) {
    lines.push({
      id: "draft:tp",
      price: draft.tp,
      color: TRADE_COLORS.tp,
      label: rewardLabel,
      draggable: true,
      width: 2,
    });
  }
  pushZones(zones, draft.entry, draft.sl, draft.tp);
}

function positionGroup(
  position: Position,
  input: TradeBoxInput,
  lines: TradeBoxLine[],
  zones: TradeBoxZone[],
): void {
  const base = `position:${position.id}`;
  const contract = input.spec?.contract_size ?? 0;
  const risk = position.risk_amount;
  const reward = position.tp === null
    ? null
    : Math.abs(position.tp - position.entry_price) * position.qty * contract;
  lines.push({
    id: `${base}:entry`,
    price: position.entry_price,
    color: TRADE_COLORS.entryMuted,
    label: `${position.qty.toFixed(2)} lots`,
    draggable: false,
    width: 1.25,
  });
  if (position.sl !== null) {
    lines.push({
      id: `${base}:sl`,
      price: position.sl,
      color: TRADE_COLORS.sl,
      label: slLabel(risk, input.balance, 0),
      draggable: true,
      width: 1.5,
    });
  }
  if (position.tp !== null) {
    lines.push({
      id: `${base}:tp`,
      price: position.tp,
      color: TRADE_COLORS.tp,
      label: reward === null ? "TP" : tplabel(reward, risk),
      draggable: true,
      width: 1.5,
    });
  }
  pushZones(zones, position.entry_price, position.sl, position.tp);
}

function orderGroup(
  order: PendingOrder,
  input: TradeBoxInput,
  lines: TradeBoxLine[],
  zones: TradeBoxZone[],
): void {
  if (order.price === null) return;
  const base = `order:${order.id}`;
  const contract = input.spec?.contract_size ?? 0;
  const risk = order.sl === null
    ? 0
    : Math.abs(order.price - order.sl) * order.qty * contract;
  const reward = order.tp === null
    ? null
    : Math.abs(order.tp - order.price) * order.qty * contract;
  lines.push({
    id: `${base}:entry`,
    price: order.price,
    color: TRADE_COLORS.entry,
    label: `${order.qty.toFixed(2)} lots`,
    draggable: true,
    width: 1.5,
  });
  if (order.sl !== null) {
    lines.push({
      id: `${base}:sl`,
      price: order.sl,
      color: TRADE_COLORS.sl,
      label: slLabel(risk, input.balance, order.risk_pct ?? 0),
      draggable: true,
      width: 1.5,
    });
  }
  if (order.tp !== null) {
    lines.push({
      id: `${base}:tp`,
      price: order.tp,
      color: TRADE_COLORS.tp,
      label: reward === null ? "TP" : tplabel(reward, risk),
      draggable: true,
      width: 1.5,
    });
  }
  pushZones(zones, order.price, order.sl, order.tp);
}

export function buildTradeBoxModel(input: TradeBoxInput): TradeBoxModel {
  const lines: TradeBoxLine[] = [];
  const zones: TradeBoxZone[] = [];
  draftGroup(input, lines, zones);
  for (const position of input.positions) positionGroup(position, input, lines, zones);
  for (const order of input.pendingOrders) orderGroup(order, input, lines, zones);
  return lines.length === 0 ? EMPTY_TRADE_BOX_MODEL : { lines, zones };
}

export interface HitTestCandidate {
  id: string;
  y: number;
}

export function pickTradeLine(
  candidates: readonly HitTestCandidate[],
  y: number,
  tolerance = 6,
): HitTestCandidate | null {
  let best: HitTestCandidate | null = null;
  let bestDistance = Number.POSITIVE_INFINITY;
  for (const candidate of candidates) {
    const distance = Math.abs(candidate.y - y);
    if (distance <= tolerance && distance < bestDistance) {
      best = candidate;
      bestDistance = distance;
    }
  }
  return best;
}
