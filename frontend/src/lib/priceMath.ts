/** Price maths: tick snapping, side validation, distance helpers and ATR. */

import type { Candle, OrderType, Side } from "../api/types";

export function decimalsOfStep(step: number): number {
  if (!Number.isFinite(step) || step <= 0) return 0;
  const text = String(step);
  const exponentIndex = text.indexOf("e");
  if (exponentIndex >= 0) {
    const mantissa = text.slice(0, exponentIndex);
    const exponent = Number(text.slice(exponentIndex + 1));
    const dot = mantissa.indexOf(".");
    const fraction = dot >= 0 ? mantissa.length - dot - 1 : 0;
    return Math.max(0, fraction - exponent);
  }
  const dot = text.indexOf(".");
  return dot >= 0 ? text.length - dot - 1 : 0;
}

/**
 * Snap a price to the nearest multiple of ``tickSize``.
 * Uses fixed-decimal scaling plus a small epsilon so values such as
 * ``1.234565`` with a ``0.00001`` tick do not drift from binary float error.
 */
export function snapToTick(price: number, tickSize: number): number {
  if (!Number.isFinite(price)) return price;
  if (!Number.isFinite(tickSize) || tickSize <= 0) {
    throw new RangeError("tickSize must be positive");
  }
  const decimals = Math.min(12, decimalsOfStep(tickSize));
  const factor = 10 ** decimals;
  const scaledTick = Math.round(tickSize * factor);
  if (scaledTick <= 0) return price;
  const ratio = (price * factor) / scaledTick;
  const sign = ratio < 0 ? -1 : 1;
  const rounded = sign * Math.floor(Math.abs(ratio) + 0.5 + 1e-9);
  const result = (rounded * scaledTick) / factor;
  return Number(result.toFixed(decimals));
}

export function isSlSideOk(side: Side, entry: number, sl: number): boolean {
  if (!Number.isFinite(entry) || !Number.isFinite(sl)) return false;
  return side === "long" ? sl < entry : sl > entry;
}

export function isTpSideOk(side: Side, entry: number, tp: number): boolean {
  if (!Number.isFinite(entry) || !Number.isFinite(tp)) return false;
  return side === "long" ? tp > entry : tp < entry;
}

/** Validate SL and/or TP relative to the entry price for a long/short side. */
export function sideOk(
  side: Side,
  entry: number,
  sl: number | null | undefined,
  tp?: number | null,
): boolean {
  if (!Number.isFinite(entry)) return false;
  if (sl !== null && sl !== undefined && !isSlSideOk(side, entry, sl)) return false;
  if (tp !== null && tp !== undefined && !isTpSideOk(side, entry, tp)) return false;
  return true;
}

export function inferPendingOrderType(
  side: Side,
  entry: number,
  currentPrice: number,
  fallback: OrderType = "limit",
): OrderType {
  if (!Number.isFinite(entry) || !Number.isFinite(currentPrice)) {
    return fallback === "market" ? "limit" : fallback;
  }
  const tolerance = Math.max(1e-12, Math.abs(currentPrice) * 1e-12);
  if (Math.abs(entry - currentPrice) <= tolerance) {
    return fallback === "market" ? "limit" : fallback;
  }
  if (side === "long") return entry < currentPrice ? "limit" : "stop";
  return entry > currentPrice ? "limit" : "stop";
}

export function priceDistance(a: number, b: number): number {
  return Math.abs(a - b);
}

/** Number of ticks between two prices, rounded to avoid float dust. */
export function tickDistance(a: number, b: number, tickSize: number): number {
  if (!Number.isFinite(tickSize) || tickSize <= 0) return 0;
  return Math.round((Math.abs(a - b) / tickSize) * 1e6) / 1e6;
}

export function pipSizeForTick(tickSize: number): number {
  if (!Number.isFinite(tickSize) || tickSize <= 0) return 0;
  // Five-digit FX pairs quote 0.00001 ticks; one pip is ten ticks.
  return Math.abs(tickSize - 0.00001) < 1e-12 ? 0.0001 : tickSize;
}

export function distanceInPips(a: number, b: number, tickSize: number): number {
  const pip = pipSizeForTick(tickSize);
  if (pip <= 0) return 0;
  return Math.round((Math.abs(a - b) / pip) * 1e6) / 1e6;
}

/** Simple average True Range over the last 14 visible candles. */
export function atr14(candles: readonly Candle[]): number | null {
  if (candles.length < 2) return null;
  const start = Math.max(0, candles.length - 14);
  const slice = candles.slice(start);
  const before = start > 0 ? candles[start - 1] : undefined;
  let prevClose = before ? before.c : undefined;
  let sum = 0;
  let count = 0;
  for (const candle of slice) {
    const high = candle.h;
    const low = candle.l;
    const range =
      prevClose === undefined
        ? high - low
        : Math.max(high - low, Math.abs(high - prevClose), Math.abs(low - prevClose));
    if (Number.isFinite(range) && range >= 0) {
      sum += range;
      count += 1;
    }
    prevClose = candle.c;
  }
  if (count === 0 || !Number.isFinite(sum) || sum <= 0) return null;
  return sum / count;
}

/** Default SL distance: 1.0 x ATR(14) of the buffer, or 0.2% fallback. */
export function defaultSlDistance(candles: readonly Candle[], price: number): number {
  const atr = atr14(candles);
  if (atr !== null && Number.isFinite(atr) && atr > 0) return atr;
  const fallback = Math.abs(price) * 0.002;
  return fallback > 0 ? fallback : 0.0001;
}

export function clampSlPrice(
  side: Side,
  entry: number,
  price: number,
  tickSize: number,
): number {
  const tick = tickSize > 0 ? tickSize : 0;
  return side === "long"
    ? Math.min(price, entry - tick)
    : Math.max(price, entry + tick);
}

export function clampTpPrice(
  side: Side,
  entry: number,
  price: number,
  tickSize: number,
): number {
  const tick = tickSize > 0 ? tickSize : 0;
  return side === "long"
    ? Math.max(price, entry + tick)
    : Math.min(price, entry - tick);
}

export function clampEntryPrice(
  side: Side,
  price: number,
  sl: number,
  tp: number,
  tickSize: number,
): number {
  const tick = tickSize > 0 ? tickSize : 0;
  const low = side === "long" ? sl + tick : tp + tick;
  const high = side === "long" ? tp - tick : sl - tick;
  if (low > high) return price;
  return Math.min(Math.max(price, low), high);
}
