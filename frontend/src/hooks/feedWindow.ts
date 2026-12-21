/** Helpers that apply candle windows and stepped frames to the chart/buffer. */

import type { RefObject } from "react";

import type { CandleList, StepResponse } from "../api/types";
import type { ChartController } from "../components/chart/useLightweightChart";
import { CandleBuffer, MAX_CANDLES } from "../store/candleBuffer";
import { useSessionStore } from "../store/sessionStore";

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
  return buffer;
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
