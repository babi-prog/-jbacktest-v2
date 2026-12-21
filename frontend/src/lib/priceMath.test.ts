import { describe, expect, it } from "vitest";

import type { Candle } from "../api/types";
import {
  atr14,
  clampEntryPrice,
  clampSlPrice,
  clampTpPrice,
  decimalsOfStep,
  defaultSlDistance,
  distanceInPips,
  inferPendingOrderType,
  isSlSideOk,
  isTpSideOk,
  pipSizeForTick,
  sideOk,
  snapToTick,
  tickDistance,
} from "./priceMath";

const candle = (t: number, h: number, l: number, c: number): Candle => ({
  t,
  o: c,
  h,
  l,
  c,
  v: 1,
});

describe("indexal price maths", () => {
  it("snaps prices to ticks without binary float drift", () => {
    expect(snapToTick(1.005, 0.01)).toBe(1.01);
    expect(snapToTick(1.234565, 0.00001)).toBe(1.23457);
    expect(snapToTick(2004.666, 0.01)).toBe(2004.67);
    expect(snapToTick(2004.664, 0.01)).toBe(2004.66);
    expect(snapToTick(2000.0, 0.01)).toBe(2000);
    expect(decimalsOfStep(0.00001)).toBe(5);
    expect(decimalsOfStep(0.1)).toBe(1);
    expect(() => snapToTick(1, 0)).toThrow(RangeError);
  });

  it("validates SL and TP sides for long and short orders", () => {
    expect(isSlSideOk("long", 100, 99)).toBe(true);
    expect(isSlSideOk("long", 100, 101)).toBe(false);
    expect(isSlSideOk("short", 100, 101)).toBe(true);
    expect(isSlSideOk("short", 100, 99)).toBe(false);
    expect(isTpSideOk("long", 100, 101)).toBe(true);
    expect(isTpSideOk("short", 100, 99)).toBe(true);
    expect(sideOk("long", 100, 99, 102)).toBe(true);
    expect(sideOk("short", 100, 101, 98)).toBe(true);
    expect(sideOk("long", 100, 101, 102)).toBe(false);
    expect(sideOk("short", 100, 101, 102)).toBe(false);
    expect(sideOk("long", 100, null, null)).toBe(true);
  });

  it("infers pending limit/stop types from side and entry vs current price", () => {
    expect(inferPendingOrderType("long", 99, 100)).toBe("limit");
    expect(inferPendingOrderType("long", 101, 100)).toBe("stop");
    expect(inferPendingOrderType("short", 101, 100)).toBe("limit");
    expect(inferPendingOrderType("short", 99, 100)).toBe("stop");
    expect(inferPendingOrderType("long", 100, 100, "limit")).toBe("limit");
    expect(inferPendingOrderType("long", 100, 100, "stop")).toBe("stop");
  });

  it("computes ATR(14) and falls back to 0.2% of price", () => {
    const candles = [
      candle(1, 110, 100, 105),
      candle(2, 106, 101, 102),
      candle(3, 104, 99, 100),
    ];
    const atr = atr14(candles);
    expect(atr).not.toBeNull();
    expect(atr).toBeCloseTo((10 + 5 + 5) / 3, 10);
    expect(defaultSlDistance(candles, 100)).toBeCloseTo((20 / 3), 10);
    expect(atr14([candle(1, 10, 9, 9.5)])).toBeNull();
    expect(defaultSlDistance([], 2000)).toBeCloseTo(4, 10);
    expect(defaultSlDistance([candle(1, 2004, 2003, 2004)], 2004)).toBeCloseTo(4.008, 10);
    const many = Array.from({ length: 20 }, (_, index) =>
      candle(index + 1, 101 + index % 2, 99, 100 + (index % 2)),
    );
    expect(atr14(many)).not.toBeNull();
  });

  it("clamps protective levels and entries and measures tick/pip distance", () => {
    expect(clampSlPrice("long", 100, 101, 0.1)).toBeCloseTo(99.9, 10);
    expect(clampSlPrice("short", 100, 99, 0.1)).toBeCloseTo(100.1, 10);
    expect(clampTpPrice("long", 100, 99, 0.1)).toBeCloseTo(100.1, 10);
    expect(clampTpPrice("short", 100, 101, 0.1)).toBeCloseTo(99.9, 10);
    expect(clampEntryPrice("long", 94, 95, 105, 0.1)).toBeCloseTo(95.1, 10);
    expect(clampEntryPrice("long", 106, 95, 105, 0.1)).toBeCloseTo(104.9, 10);
    expect(tickDistance(100, 100.25, 0.05)).toBe(5);
    expect(pipSizeForTick(0.00001)).toBe(0.0001);
    expect(distanceInPips(1.1, 1.1015, 0.00001)).toBeCloseTo(15, 10);
  });
});
