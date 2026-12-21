import { describe, expect, it } from "vitest";

import type { Candle } from "../api/types";
import { CandleBuffer, MAX_CANDLES } from "./candleBuffer";

function candle(t: number, close: number = t): Candle {
  return { t, o: close, h: close + 1, l: close - 1, c: close, v: 10 };
}

function times(buffer: CandleBuffer): number[] {
  return buffer.toArray().map((item) => item.t);
}

function expectStrictlyAscending(buffer: CandleBuffer): void {
  const items = buffer.toArray();
  for (let index = 1; index < items.length; index += 1) {
    const previous = items[index - 1];
    const current = items[index];
    if (!previous || !current) throw new Error("missing item");
    expect(current.t).toBeGreaterThan(previous.t);
  }
}

describe("CandleBuffer", () => {
  it("starts empty", () => {
    const buffer = new CandleBuffer();
    expect(buffer.length).toBe(0);
    expect(buffer.oldestTime()).toBeNull();
    expect(buffer.newestTime()).toBeNull();
    expect(buffer.toArray()).toEqual([]);
  });

  it("replaceAll sorts, dedupes and keeps the newest capacity", () => {
    const buffer = new CandleBuffer(4);
    buffer.replaceAll([candle(30), candle(10), candle(20), candle(20, 99), candle(40), candle(50)]);
    expect(buffer.length).toBe(4);
    expect(times(buffer)).toEqual([20, 30, 40, 50]);
    expect(buffer.toArray()[0]?.c).toBe(99);
    expect(buffer.oldestTime()).toBe(20);
    expect(buffer.newestTime()).toBe(50);
    expectStrictlyAscending(buffer);
  });

  it("applyForming replaces the same-time last candle in place", () => {
    const buffer = new CandleBuffer();
    buffer.replaceAll([candle(10), candle(20)]);
    buffer.applyForming({ t: 20, o: 20, h: 25, l: 19, c: 24, v: 50 });
    expect(buffer.length).toBe(2);
    expect(times(buffer)).toEqual([10, 20]);
    const last = buffer.toArray()[1];
    expect(last).toEqual({ t: 20, o: 20, h: 25, l: 19, c: 24, v: 50 });
  });

  it("applyForming appends a newer candle and ignores stale candles", () => {
    const buffer = new CandleBuffer();
    buffer.replaceAll([candle(10)]);
    buffer.applyForming(candle(5)); // older than newest: ignored
    buffer.applyForming(candle(20));
    expect(times(buffer)).toEqual([10, 20]);
    expectStrictlyAscending(buffer);
  });

  it("appendClosed appends new candles and trims only from the left", () => {
    const buffer = new CandleBuffer(3);
    buffer.replaceAll([candle(1), candle(2), candle(3)]);
    buffer.appendClosed(candle(4));
    expect(buffer.length).toBe(3);
    expect(times(buffer)).toEqual([2, 3, 4]);
    expect(buffer.newestTime()).toBe(4);
    buffer.appendClosed(candle(4, 77)); // finalize same-time candle
    expect(times(buffer)).toEqual([2, 3, 4]);
    expect(buffer.toArray()[2]?.c).toBe(77);
    expectStrictlyAscending(buffer);
  });

  it("prependOlder dedupes overlap and keeps strict ascending order", () => {
    const buffer = new CandleBuffer();
    buffer.replaceAll([candle(100), candle(200)]);
    const inserted = buffer.prependOlder([candle(150), candle(50), candle(100), candle(75), candle(75, 88)]);
    expect(inserted).toBe(2);
    expect(times(buffer)).toEqual([50, 75, 100, 200]);
    expect(buffer.toArray()[1]?.c).toBe(88);
    expect(buffer.oldestTime()).toBe(50);
    expect(buffer.newestTime()).toBe(200);
    expectStrictlyAscending(buffer);
  });

  it("prependOlder never removes existing right-hand candles", () => {
    const buffer = new CandleBuffer(4);
    buffer.replaceAll([candle(4), candle(5)]);
    const inserted = buffer.prependOlder([candle(1), candle(2), candle(3)]);
    expect(inserted).toBe(2);
    expect(times(buffer)).toEqual([2, 3, 4, 5]);
    expect(buffer.newestTime()).toBe(5);

    const full = new CandleBuffer(3);
    full.replaceAll([candle(3), candle(4), candle(5)]);
    expect(full.prependOlder([candle(1), candle(2)])).toBe(0);
    expect(times(full)).toEqual([3, 4, 5]);
    expectStrictlyAscending(full);
  });

  it("prependOlder into an empty buffer keeps the newest candles up to capacity", () => {
    const buffer = new CandleBuffer(3);
    expect(buffer.prependOlder([candle(5), candle(1), candle(3), candle(2), candle(4)])).toBe(3);
    expect(times(buffer)).toEqual([3, 4, 5]);
  });

  it("enforces the default 5000-candle cap with append and prepend mixes", () => {
    const buffer = new CandleBuffer();
    for (let index = 1; index <= MAX_CANDLES + 25; index += 1) {
      buffer.appendClosed(candle(index));
    }
    expect(buffer.length).toBe(MAX_CANDLES);
    expect(buffer.oldestTime()).toBe(26);
    expect(buffer.newestTime()).toBe(MAX_CANDLES + 25);
    expect(buffer.prependOlder([candle(1), candle(2)])).toBe(0);
    expect(buffer.newestTime()).toBe(MAX_CANDLES + 25);
    expect(buffer.toArray()).toHaveLength(MAX_CANDLES);
    expectStrictlyAscending(buffer);
  });

  it("keeps invariants through applied steps and prepends", () => {
    const buffer = new CandleBuffer(6);
    buffer.replaceAll([candle(10), candle(20), candle(30)]);
    buffer.applyForming(candle(30, 31));
    buffer.appendClosed(candle(30, 32));
    buffer.appendClosed(candle(40));
    buffer.prependOlder([candle(5), candle(10), candle(15)]);
    buffer.applyForming(candle(40, 41));
    buffer.applyForming(candle(50));
    buffer.appendClosed(candle(60));
    expect(buffer.length).toBeLessThanOrEqual(6);
    expect(buffer.newestTime()).toBe(60);
    expectStrictlyAscending(buffer);
  });
});
