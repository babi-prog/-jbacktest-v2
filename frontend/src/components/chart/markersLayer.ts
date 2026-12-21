/** Conversion of trade-store markers into Lightweight-Charts series markers. */

import type { SeriesMarker, UTCTimestamp } from "lightweight-charts";

import type { TradeMarker } from "../../lib/tradeEvents";

const ENTRY_LONG = "#22c55e";
const ENTRY_SHORT = "#ef4444";
const EXIT_WIN = "#22c55e";
const EXIT_LOSS = "#ef4444";

function toMarker(marker: TradeMarker): SeriesMarker<UTCTimestamp> {
  const time = marker.ts as UTCTimestamp;
  if (marker.kind === "entry") {
    const long = marker.side === "long";
    return {
      id: marker.id,
      time,
      position: long ? "belowBar" : "aboveBar",
      shape: long ? "arrowUp" : "arrowDown",
      color: long ? ENTRY_LONG : ENTRY_SHORT,
      size: 1.2,
    };
  }
  const pnl = marker.pnl ?? 0;
  const text = typeof marker.pnl === "number"
    ? `${pnl >= 0 ? "+" : "-"}$${Math.abs(pnl).toFixed(2)}`
    : marker.reason;
  return {
    id: marker.id,
    time,
    position: "atPriceMiddle",
    price: marker.price,
    shape: "circle",
    color: pnl >= 0 ? EXIT_WIN : EXIT_LOSS,
    size: 1.2,
    ...(text ? { text } : {}),
  };
}

/** Build sorted, deduplicated series markers from trade fill/close markers. */
export function toSeriesMarkers(
  markers: readonly TradeMarker[],
): SeriesMarker<UTCTimestamp>[] {
  const seen = new Set<string>();
  const result: SeriesMarker<UTCTimestamp>[] = [];
  for (const marker of markers) {
    if (seen.has(marker.id)) continue;
    seen.add(marker.id);
    result.push(toMarker(marker));
  }
  result.sort((a, b) => Number(a.time) - Number(b.time));
  return result;
}

export function markerPluginOptions(): { zOrder: "aboveSeries" } {
  return { zOrder: "aboveSeries" };
}
