/** Dark theme and option builders for Lightweight-Charts v5. */

import type {
  CandlestickSeriesPartialOptions,
  ChartOptions,
  DeepPartial,
  Time,
} from "lightweight-charts";

import type { SymbolSpec } from "../../api/types";
import { formatChartTime } from "../../lib/format";

export const chartTheme = {
  background: "#0b1120",
  textColor: "#94a3b8",
  gridColor: "rgba(148, 163, 184, 0.08)",
  borderColor: "rgba(148, 163, 184, 0.16)",
  crosshairColor: "rgba(148, 163, 184, 0.45)",
  labelBackgroundColor: "#334155",
  fontFamily:
    "ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, 'Liberation Mono', monospace",
  fontSize: 11,
  upColor: "#22c55e",
  downColor: "#ef4444",
} as const;

export function buildChartOptions(): DeepPartial<ChartOptions> {
  return {
    layout: {
      background: { color: chartTheme.background },
      textColor: chartTheme.textColor,
      fontSize: chartTheme.fontSize,
      fontFamily: chartTheme.fontFamily,
    },
    grid: {
      vertLines: { color: chartTheme.gridColor },
      horzLines: { color: chartTheme.gridColor },
    },
    crosshair: {
      vertLine: {
        color: chartTheme.crosshairColor,
        labelBackgroundColor: chartTheme.labelBackgroundColor,
      },
      horzLine: {
        color: chartTheme.crosshairColor,
        labelBackgroundColor: chartTheme.labelBackgroundColor,
      },
    },
    rightPriceScale: {
      borderColor: chartTheme.borderColor,
      scaleMargins: { top: 0.1, bottom: 0.1 },
      minimumWidth: 150,
    },
    timeScale: {
      borderColor: chartTheme.borderColor,
      timeVisible: true,
      secondsVisible: false,
      rightOffset: 5,
    },
    localization: {
      locale: "en-US",
      timeFormatter: (time: Time) => formatChartTime(time),
    },
  };
}

export function buildSeriesOptions(
  spec: SymbolSpec | null,
): CandlestickSeriesPartialOptions {
  return {
    upColor: chartTheme.upColor,
    downColor: chartTheme.downColor,
    borderUpColor: chartTheme.upColor,
    borderDownColor: chartTheme.downColor,
    wickUpColor: chartTheme.upColor,
    wickDownColor: chartTheme.downColor,
    priceFormat: {
      type: "price",
      minMove: spec?.tick_size ?? 0.01,
      precision: spec?.decimals ?? 2,
    },
    priceLineVisible: false,
  };
}
