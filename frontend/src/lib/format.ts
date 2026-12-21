/** Formatting helpers, timeframe catalogue and UTC market-session labels. */

export type MarketSession = "asia" | "london" | "newyork" | "off";

export interface TimeframeOption {
  label: string;
  seconds: number;
}

export const TIMEFRAMES: readonly TimeframeOption[] = [
  { label: "1m", seconds: 60 },
  { label: "5m", seconds: 300 },
  { label: "15m", seconds: 900 },
  { label: "1h", seconds: 3_600 },
  { label: "4h", seconds: 14_400 },
  { label: "1D", seconds: 86_400 },
];

export const SESSION_LABELS: Record<MarketSession, string> = {
  asia: "Asia",
  london: "London",
  newyork: "New York",
  off: "Off",
};

export function timeframeLabelFromSeconds(seconds: number): string {
  const match = TIMEFRAMES.find((option) => option.seconds === seconds);
  return match ? match.label : `${seconds}s`;
}

export function timeframeSeconds(label: string): number | null {
  const match = TIMEFRAMES.find((option) => option.label === label);
  return match ? match.seconds : null;
}

export function isTimeframeAllowed(seconds: number, baseTfS: number): boolean {
  return baseTfS > 0 && seconds >= baseTfS && seconds % baseTfS === 0;
}

function pad2(value: number): string {
  return String(value).padStart(2, "0");
}

export function formatUtcDateTime(tsSeconds: number | null | undefined): string {
  if (tsSeconds === null || tsSeconds === undefined) return "—";
  const date = new Date(tsSeconds * 1000);
  if (Number.isNaN(date.getTime())) return "—";
  const yyyy = date.getUTCFullYear();
  const mm = pad2(date.getUTCMonth() + 1);
  const dd = pad2(date.getUTCDate());
  const hh = pad2(date.getUTCHours());
  const mi = pad2(date.getUTCMinutes());
  const ss = pad2(date.getUTCSeconds());
  return `${yyyy}-${mm}-${dd} ${hh}:${mi}:${ss} UTC`;
}

export interface BusinessDayLike {
  year: number;
  month: number;
  day: number;
}

export function formatChartTime(time: number | string | BusinessDayLike): string {
  if (typeof time === "number") {
    const date = new Date(time * 1000);
    if (Number.isNaN(date.getTime())) return "";
    return `${date.getUTCFullYear()}-${pad2(date.getUTCMonth() + 1)}-${pad2(
      date.getUTCDate(),
    )} ${pad2(date.getUTCHours())}:${pad2(date.getUTCMinutes())}`;
  }
  if (typeof time === "string") return time;
  return `${time.year}-${pad2(time.month)}-${pad2(time.day)}`;
}

export function formatMoney(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(value);
}

export function marketSessionOf(tsSeconds: number): MarketSession {
  const date = new Date(tsSeconds * 1000);
  const day = date.getUTCDay();
  if (day === 0 || day === 6) return "off";
  const hour = date.getUTCHours();
  if (hour < 7) return "asia";
  if (hour < 12) return "london";
  if (hour < 21) return "newyork";
  return "off";
}
