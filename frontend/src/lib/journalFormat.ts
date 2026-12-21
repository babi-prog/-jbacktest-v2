/** Pure helpers for the trade journal UI. */

export const MAX_CLIENT_EQUITY_POINTS = 3_000;
export const MAX_PAGE_CACHE = 3;
export const PAGE_SIZE = 100;

export function formatR(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  const sign = value >= 0 ? "+" : "";
  return `${sign}${value.toFixed(1)}R`;
}

export function formatPercent(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  return `${value.toFixed(1)}%`;
}

export function formatProfitFactor(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  if (!Number.isFinite(value)) return "∞";
  return value.toFixed(2);
}

export function signedMoney(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  const sign = value >= 0 ? "+" : "-";
  return `${sign}$${Math.abs(value).toFixed(2)}`;
}

export function pnlColorClass(value: number): string {
  if (value > 0) return "text-emerald-300";
  if (value < 0) return "text-red-300";
  return "text-slate-300";
}

export function appendEquityPoint<T extends { t: number; equity: number }>(
  points: T[],
  next: T,
  maxPoints: number = MAX_CLIENT_EQUITY_POINTS,
): T[] {
  const result = [...points, next];
  if (result.length <= maxPoints) return result;
  // Drop every second point of the older half, keep the recent half intact.
  const split = Math.floor(result.length / 2);
  const older = result.slice(0, split);
  const recent = result.slice(split);
  const decimatedOlder = older.filter((_item, index) => index % 2 === 0);
  return [...decimatedOlder, ...recent];
}

export function setCachedPage<T>(
  cache: Map<number, T>,
  page: number,
  value: T,
  maxPages: number = MAX_PAGE_CACHE,
): Map<number, T> {
  const next = new Map(cache);
  if (next.has(page)) next.delete(page);
  next.set(page, value);
  while (next.size > maxPages) {
    const oldest = next.keys().next().value;
    if (oldest === undefined) break;
    next.delete(oldest);
  }
  return next;
}
