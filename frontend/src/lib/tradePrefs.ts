/** Local storage preferences: only risk % and default RR are persisted. */

export const RISK_PCT_KEY = "jb.riskPct";
export const DEFAULT_RR_KEY = "jb.defaultRR";
export const DEFAULT_RISK_PCT = 1;
export const DEFAULT_RR = 2;

function storageAvailable(): boolean {
  return typeof localStorage !== "undefined";
}

export function readNumberPref(key: string, fallback: number): number {
  try {
    if (!storageAvailable()) return fallback;
    const raw = localStorage.getItem(key);
    if (raw === null) return fallback;
    const parsed = Number(raw);
    return Number.isFinite(parsed) && parsed > 0 ? parsed : fallback;
  } catch {
    return fallback;
  }
}

export function writeNumberPref(key: string, value: number): void {
  try {
    if (!storageAvailable()) return;
    if (!Number.isFinite(value) || value <= 0) return;
    localStorage.setItem(key, String(value));
  } catch {
    // Private mode or quota errors: preferences stay in memory only.
  }
}
