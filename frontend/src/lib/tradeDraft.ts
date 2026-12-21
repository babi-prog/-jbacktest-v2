/** Pure draft-order maths shared by the trade store, ticket and primitive. */

import type { Candle, OrderDraft, OrderRequest, OrderType, Side, SymbolSpec } from "../api/types";
import {
  clampSlPrice,
  clampTpPrice,
  defaultSlDistance,
  inferPendingOrderType,
  isSlSideOk,
  isTpSideOk,
  snapToTick,
} from "./priceMath";

export type DraftField = "entry" | "sl" | "tp";

function rawSl(draft: OrderDraft, tick: number): number {
  if (draft.sl !== null) return draft.sl;
  return draft.side === "long" ? draft.entry - tick : draft.entry + tick;
}

function rawTp(draft: OrderDraft, tick: number): number {
  if (draft.tp !== null) return draft.tp;
  return draft.side === "long" ? draft.entry + tick : draft.entry - tick;
}

export function buildDraft(
  side: Side,
  candles: readonly Candle[],
  spec: SymbolSpec,
  riskPct: number,
  defaultRR: number,
): OrderDraft | null {
  const last = candles[candles.length - 1];
  if (!last || !Number.isFinite(last.c)) return null;
  const tick = spec.tick_size;
  const entry = snapToTick(last.c, tick);
  let dist = snapToTick(defaultSlDistance(candles, entry), tick);
  if (!(dist > 0)) dist = tick;
  let sl = snapToTick(side === "long" ? entry - dist : entry + dist, tick);
  let tp = snapToTick(side === "long" ? entry + dist * defaultRR : entry - dist * defaultRR, tick);
  if (!isSlSideOk(side, entry, sl)) {
    sl = snapToTick(side === "long" ? entry - tick : entry + tick, tick);
  }
  if (!isTpSideOk(side, entry, tp)) {
    tp = snapToTick(side === "long" ? entry + tick : entry - tick, tick);
  }
  return { side, type: "market", entry, sl, tp, riskPct };
}

function legalSl(side: Side, entry: number, price: number, tick: number): number {
  const snapped = snapToTick(clampSlPrice(side, entry, price, tick), tick);
  if (isSlSideOk(side, entry, snapped)) return snapped;
  return snapToTick(side === "long" ? entry - tick : entry + tick, tick);
}

function legalTp(side: Side, entry: number, price: number, tick: number): number {
  const snapped = snapToTick(clampTpPrice(side, entry, price, tick), tick);
  if (isTpSideOk(side, entry, snapped)) return snapped;
  return snapToTick(side === "long" ? entry + tick : entry - tick, tick);
}

export function mirrorDraftSide(draft: OrderDraft, side: Side, tick: number): OrderDraft {
  if (draft.side === side) return draft;
  const slDist = Math.abs(draft.entry - rawSl(draft, tick));
  const tpDist = Math.abs(rawTp(draft, tick) - draft.entry);
  const rawSlPrice = side === "long" ? draft.entry - slDist : draft.entry + slDist;
  const rawTpPrice = side === "long" ? draft.entry + tpDist : draft.entry - tpDist;
  return {
    ...draft,
    side,
    sl: legalSl(side, draft.entry, rawSlPrice, tick),
    tp: legalTp(side, draft.entry, rawTpPrice, tick),
  };
}

export function applyDraftType(
  draft: OrderDraft,
  type: OrderType,
  tick: number,
  lastPrice: number | null,
): OrderDraft {
  const price = lastPrice === null ? null : snapToTick(lastPrice, tick);
  if (price === null) return { ...draft, type };
  if (type === "market") {
    const delta = price - draft.entry;
    return {
      ...draft,
      type,
      entry: price,
      sl: legalSl(draft.side, price, rawSl(draft, tick) + delta, tick),
      tp: legalTp(draft.side, price, rawTp(draft, tick) + delta, tick),
    };
  }
  if (draft.type !== "market") {
    const inferred = inferPendingOrderType(draft.side, draft.entry, price, type);
    if (inferred === type) return { ...draft, type };
  }
  const offset =
    draft.side === "long"
      ? type === "limit" ? price - tick : price + tick
      : type === "limit" ? price + tick : price - tick;
  const entry = snapToTick(offset, tick);
  const delta = entry - draft.entry;
  return {
    ...draft,
    type,
    entry,
    sl: legalSl(draft.side, entry, rawSl(draft, tick) + delta, tick),
    tp: legalTp(draft.side, entry, rawTp(draft, tick) + delta, tick),
  };
}

export function applyDraftField(
  draft: OrderDraft,
  field: DraftField,
  price: number,
  tick: number,
  lastPrice: number | null,
): OrderDraft {
  if (!Number.isFinite(price)) return draft;
  const snapped = snapToTick(price, tick);
  if (field === "sl") {
    return { ...draft, sl: legalSl(draft.side, draft.entry, snapped, tick) };
  }
  if (field === "tp") {
    return { ...draft, tp: legalTp(draft.side, draft.entry, snapped, tick) };
  }
  if (draft.type === "market" && lastPrice === null) return draft;
  let entry = snapped;
  if (draft.sl !== null) {
    entry = draft.side === "long"
      ? Math.max(entry, draft.sl + tick)
      : Math.min(entry, draft.sl - tick);
  }
  if (draft.tp !== null) {
    entry = draft.side === "long"
      ? Math.min(entry, draft.tp - tick)
      : Math.max(entry, draft.tp + tick);
  }
  entry = snapToTick(entry, tick);
  const type = lastPrice === null
    ? draft.type
    : inferPendingOrderType(draft.side, entry, snapToTick(lastPrice, tick), draft.type);
  return { ...draft, entry, type };
}

export function applyLastPriceToDraft(
  draft: OrderDraft,
  price: number,
  tick: number,
): OrderDraft {
  const snapped = snapToTick(price, tick);
  if (!Number.isFinite(snapped)) return draft;
  if (draft.type !== "market") {
    const type = inferPendingOrderType(draft.side, draft.entry, snapped, draft.type);
    return type === draft.type ? draft : { ...draft, type };
  }
  const delta = snapped - draft.entry;
  if (Math.abs(delta) < 1e-12) return draft;
  return {
    ...draft,
    entry: snapped,
    sl: legalSl(draft.side, snapped, rawSl(draft, tick) + delta, tick),
    tp: legalTp(draft.side, snapped, rawTp(draft, tick) + delta, tick),
  };
}

export function applyDefaultRR(draft: OrderDraft, rr: number, tick: number): OrderDraft {
  const riskDist = Math.abs(draft.entry - rawSl(draft, tick));
  const raw = draft.side === "long" ? draft.entry + riskDist * rr : draft.entry - riskDist * rr;
  return { ...draft, tp: legalTp(draft.side, draft.entry, raw, tick) };
}

export function draftPriceForField(draft: OrderDraft, field: DraftField, tick: number): number {
  if (field === "entry") return draft.entry;
  if (field === "sl") return rawSl(draft, tick);
  return rawTp(draft, tick);
}

export function buildOrderRequest(draft: OrderDraft, tick: number): OrderRequest {
  const body: OrderRequest = {
    side: draft.side,
    type: draft.type,
    risk_pct: draft.riskPct,
  };
  if (draft.sl !== null) body.sl = snapToTick(draft.sl, tick);
  if (draft.tp !== null) body.tp = snapToTick(draft.tp, tick);
  if (draft.type !== "market") body.entry_price = snapToTick(draft.entry, tick);
  return body;
}
