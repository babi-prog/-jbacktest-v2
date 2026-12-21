/** Helpers that apply candle windows and stepped frames to the chart/buffer. */

import type { RefObject } from "react";

import type { Candle, CandleList, StepResponse } from "../api/types";
import type { ChartController } from "../components/chart/useLightweightChart";
import { CandleBuffer, MAX_CANDLES } from "../store/candleBuffer";
import { useSessionStore } from "../store/sessionStore";
import { useTradeStore } from "../store/tradeStore";

export const WINDOW_LIMIT = 500;
export const LATEST_VISIBLE_BARS = 120;

export interface FeedRefs {
  chartRef: RefObject<ChartController | null>;
  bufferRef: RefObject<CandleBuffer | null>;
}

/** Replace the active buffer from a window response and repaint the chart. */
export function applyCandleWindow(refs: FeedRefs, list: CandleList): CandleBuffer {
  const buffer = new CandleBuffer(MAX_CANDLES);
  buffer.replaceAll(list.candles);
  refs.bufferRef.current = buffer;
  const store = useSessionStore.getState();
  store.setBufferLength(buffer.length);
  store.setHasMoreHistory(list.has_more);
  store.setHistoryLoading(false);
  const chart = refs.chartRef.current;
  if (chart) {
    chart.setData(buffer.toArray());
    chart.showLatest(buffer.length, LATEST_VISIBLE_BARS);
  }
  syncLastPrice(buffer);
  return buffer;
}

function syncLastPrice(buffer: CandleBuffer): void {
  const newest = buffer.newestCandle();
  if (!newest) return;
  const session = useSessionStore.getState();
  const info = session.symbol
    ? session.symbols.find((item) => item.symbol === session.symbol)
    : undefined;
  useTradeStore.getState().setLastPrice(newest.c, info?.spec.tick_size ?? 0.01);
}

/** Last ``count`` candles inside the visible logical range (or buffer tail). */
export function pickVisibleTail(
  buffer: CandleBuffer,
  range: { from: number; to: number } | null,
  count: number,
): Candle[] {
  const total = buffer.length;
  if (total === 0) return [];
  let end = total - 1;
  let start = Math.max(0, total - count);
  if (range) {
    const visibleEnd = Math.min(total - 1, Math.floor(range.to));
    const visibleStart = Math.max(0, Math.ceil(range.from));
    if (visibleEnd >= visibleStart) {
      end = visibleEnd;
      start = Math.max(visibleStart, end - count + 1);
    }
  }
  return buffer.toArray().slice(start, end + 1);
}

/** Apply closed and forming candles from a non-truncated step frame. */
export function applyFrameCandles(
  buffer: CandleBuffer,
  chart: ChartController | null,
  frame: StepResponse,
): void {
  for (const closed of frame.new_closed) {
    buffer.appendClosed(closed);
    chart?.update(closed);
  }
  if (frame.candle) {
    buffer.applyForming(frame.candle);
    chart?.update(frame.candle);
  }
}
