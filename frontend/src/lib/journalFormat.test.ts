import { describe, expect, it } from "vitest";

import {
  appendEquityPoint,
  formatR,
  MAX_CLIENT_EQUITY_POINTS,
  setCachedPage,
} from "./journalFormat";

describe("journal formatters", () => {
  it("formats R with sign", () => {
    expect(formatR(1.8)).toBe("+1.8R");
    expect(formatR(-0.5)).toBe("-0.5R");
    expect(formatR(null)).toBe("—");
  });

  it("caps client equity points by decimating older half", () => {
    const points = Array.from({ length: MAX_CLIENT_EQUITY_POINTS + 100 }, (_, index) => ({
      t: index,
      equity: index,
    }));
    const next = appendEquityPoint(points, { t: MAX_CLIENT_EQUITY_POINTS + 100, equity: 5 });
    expect(next.length).toBeLessThanOrEqual(MAX_CLIENT_EQUITY_POINTS);
    expect(next.some((point) => point.t === MAX_CLIENT_EQUITY_POINTS + 100)).toBe(true);
  });

  it("keeps at most three cached pages", () => {
    let cache = new Map<number, string>();
    cache = setCachedPage(cache, 0, "a");
    cache = setCachedPage(cache, 1, "b");
    cache = setCachedPage(cache, 2, "c");
    cache = setCachedPage(cache, 3, "d");
    expect(cache.size).toBe(3);
    expect(cache.has(0)).toBe(false);
    expect(cache.get(3)).toBe("d");
  });
});
