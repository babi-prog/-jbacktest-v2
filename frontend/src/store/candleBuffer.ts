/** Fixed-capacity ring buffer of candles, ordered strictly by ascending time. */

import type { Candle } from "../api/types";

export const MAX_CANDLES = 5_000;

function normalizeCandles(candles: readonly Candle[]): Candle[] {
  const byTime = new Map<number, Candle>();
  for (const candle of candles) byTime.set(candle.t, candle);
  return Array.from(byTime.values()).sort((a, b) => a.t - b.t);
}

export class CandleBuffer {
  private readonly items: (Candle | undefined)[];
  private readonly capacity: number;
  private head = 0;
  private count = 0;

  constructor(capacity: number = MAX_CANDLES) {
    if (!Number.isInteger(capacity) || capacity < 1) {
      throw new RangeError("capacity must be a positive integer");
    }
    this.capacity = capacity;
    this.items = new Array<Candle | undefined>(capacity);
  }

  get length(): number {
    return this.count;
  }

  replaceAll(candles: readonly Candle[]): void {
    this.head = 0;
    this.count = 0;
    this.items.fill(undefined);
    const normalized = normalizeCandles(candles);
    const start = Math.max(0, normalized.length - this.capacity);
    for (let index = start; index < normalized.length; index += 1) {
      const candle = normalized[index];
      if (!candle) continue;
      this.setAt(this.count, candle);
      this.count += 1;
    }
  }

  applyForming(candle: Candle): void {
    const last = this.at(this.count - 1);
    if (!last) {
      this.pushRight(candle);
      return;
    }
    if (candle.t === last.t) {
      this.setAt(this.count - 1, candle);
      return;
    }
    if (candle.t > last.t) this.pushRight(candle);
  }

  appendClosed(candle: Candle): void {
    const last = this.at(this.count - 1);
    if (!last) {
      this.pushRight(candle);
      return;
    }
    if (candle.t === last.t) {
      this.setAt(this.count - 1, candle);
      return;
    }
    if (candle.t > last.t) this.pushRight(candle);
  }

  /**
   * Prepend older history, skipping any overlap with existing times.
   * Existing (newer) candles are never removed; only what fits is inserted.
   * Returns the number of candles actually inserted.
   */
  prependOlder(candles: readonly Candle[]): number {
    const normalized = normalizeCandles(candles);
    if (normalized.length === 0) return 0;
    if (this.count === 0) {
      const kept = normalized.slice(Math.max(0, normalized.length - this.capacity));
      for (let index = 0; index < kept.length; index += 1) {
        const candle = kept[index];
        if (candle) this.setAt(index, candle);
      }
      this.count = kept.length;
      return kept.length;
    }
    const oldest = this.at(0);
    if (!oldest) return 0;
    const free = this.capacity - this.count;
    if (free <= 0) return 0;
    const olderOnly = normalized.filter((candle) => candle.t < oldest.t);
    const kept = olderOnly.slice(Math.max(0, olderOnly.length - free));
    if (kept.length === 0) return 0;
    const newHead = ((this.head - kept.length) % this.capacity + this.capacity) % this.capacity;
    for (let index = 0; index < kept.length; index += 1) {
      const candle = kept[index];
      if (candle) this.items[(newHead + index) % this.capacity] = candle;
    }
    this.head = newHead;
    this.count += kept.length;
    return kept.length;
  }

  oldestTime(): number | null {
    return this.at(0)?.t ?? null;
  }

  newestTime(): number | null {
    return this.at(this.count - 1)?.t ?? null;
  }

  newestCandle(): Candle | null {
    return this.at(this.count - 1) ?? null;
  }

  tail(count: number): Candle[] {
    const limit = Math.max(0, Math.floor(count));
    const start = Math.max(0, this.count - limit);
    const result: Candle[] = [];
    for (let index = start; index < this.count; index += 1) {
      const candle = this.at(index);
      if (candle) result.push(candle);
    }
    return result;
  }

  toArray(): Candle[] {
    const result: Candle[] = [];
    for (let index = 0; index < this.count; index += 1) {
      const candle = this.at(index);
      if (candle) result.push(candle);
    }
    return result;
  }

  private at(index: number): Candle | undefined {
    if (index < 0 || index >= this.count) return undefined;
    return this.items[(this.head + index) % this.capacity];
  }

  private setAt(index: number, candle: Candle): void {
    this.items[(this.head + index) % this.capacity] = candle;
  }

  /** Append at the right; when full, overwrite and drop the oldest (left) candle. */
  private pushRight(candle: Candle): void {
    if (this.count < this.capacity) {
      this.setAt(this.count, candle);
      this.count += 1;
      return;
    }
    this.setAt(0, candle);
    this.head = (this.head + 1) % this.capacity;
  }
}
