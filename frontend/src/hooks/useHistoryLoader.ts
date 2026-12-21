/** Debounced lazy history loader with single in-flight pagination. */

import { useRef } from "react";
import type { RefObject } from "react";

import { apiErrorMessage, getCandles } from "../api/client";
import type { CandleList } from "../api/types";
import type {
  ChartController,
  LogicalRangeLike,
} from "../components/chart/useLightweightChart";
import type { CandleBuffer } from "../store/candleBuffer";
import { MAX_CANDLES } from "../store/candleBuffer";
import { useSessionStore } from "../store/sessionStore";

const HISTORY_LIMIT = 500;
const HISTORY_DEBOUNCE_MS = 150;
const HISTORY_TRIGGER_FROM = 50;

export interface HistoryLoaderDeps {
  chartRef: RefObject<ChartController | null>;
  bufferRef: RefObject<CandleBuffer | null>;
  sessionTokenRef: RefObject<number>;
  loadGenerationRef: RefObject<number>;
}

export interface HistoryLoader {
  onVisibleLogicalRangeChange: (range: LogicalRangeLike | null) => void;
  cancelHistory: () => void;
}

interface ApplyPageArgs {
  deps: HistoryLoaderDeps;
  list: CandleList;
  sid: string;
  sessionToken: number;
  generation: number;
}

interface ErrorArgs {
  deps: HistoryLoaderDeps;
  error: unknown;
  sid: string;
  sessionToken: number;
  generation: number;
  controller: AbortController;
}

function isPageActive(
  deps: HistoryLoaderDeps,
  sid: string,
  sessionToken: number,
  generation: number,
): boolean {
  if (deps.sessionTokenRef.current !== sessionToken) return false;
  if (deps.loadGenerationRef.current !== generation) return false;
  return useSessionStore.getState().sessionId === sid;
}

function applyOlderPage({
  deps,
  list,
  sid,
  sessionToken,
  generation,
}: ApplyPageArgs): void {
  if (deps.sessionTokenRef.current !== sessionToken) return;
  if (deps.loadGenerationRef.current !== generation) return;
  if (useSessionStore.getState().sessionId !== sid) return;
  const buffer = deps.bufferRef.current;
  if (!buffer) return;
  const chart = deps.chartRef.current;
  const rangeBefore = chart?.getVisibleLogicalRange() ?? null;
  const prepended = buffer.prependOlder(list.candles);
  const store = useSessionStore.getState();
  store.setHasMoreHistory(list.has_more);
  store.setBufferLength(buffer.length);
  if (prepended <= 0 || !chart) return;
  chart.setData(buffer.toArray());
  if (!rangeBefore) return;
  chart.setVisibleLogicalRange({
    from: rangeBefore.from + prepended,
    to: rangeBefore.to + prepended,
  });
}

function handleOlderError({
  deps,
  error,
  sid,
  sessionToken,
  generation,
  controller,
}: ErrorArgs): void {
  if (deps.sessionTokenRef.current !== sessionToken) return;
  if (controller.signal.aborted) return;
  if (!isPageActive(deps, sid, sessionToken, generation)) return;
  useSessionStore.getState().setError(apiErrorMessage(error));
}

export function useHistoryLoader(deps: HistoryLoaderDeps): HistoryLoader {
  const { bufferRef, sessionTokenRef, loadGenerationRef } = deps;
  const timerRef = useRef<number | null>(null);
  const inFlightRef = useRef(false);
  const abortRef = useRef<AbortController | null>(null);

  function clearTimer(): void {
    if (timerRef.current === null) return;
    window.clearTimeout(timerRef.current);
    timerRef.current = null;
  }

  function cancelHistory(): void {
    clearTimer();
    const controller = abortRef.current;
    abortRef.current = null;
    controller?.abort();
    inFlightRef.current = false;
  }

  function finishRequest(controller: AbortController, sessionToken: number): void {
    if (abortRef.current !== controller) return;
    abortRef.current = null;
    inFlightRef.current = false;
    if (sessionTokenRef.current === sessionToken) {
      useSessionStore.getState().setHistoryLoading(false);
    }
  }

  async function loadOlder(): Promise<void> {
    const state = useSessionStore.getState();
    const sid = state.sessionId;
    const buffer = bufferRef.current;
    if (!sid || !buffer || inFlightRef.current) return;
    if (!state.hasMoreHistory || buffer.length >= MAX_CANDLES) return;
    const oldest = buffer.oldestTime();
    if (oldest === null) return;
    const sessionToken = sessionTokenRef.current;
    const generation = loadGenerationRef.current;
    const controller = new AbortController();
    abortRef.current = controller;
    inFlightRef.current = true;
    useSessionStore.getState().setHistoryLoading(true);
    try {
      const list = await getCandles(
        sid,
        { before: oldest, limit: HISTORY_LIMIT },
        controller.signal,
      );
      applyOlderPage({ deps, list, sid, sessionToken, generation });
    } catch (error) {
      handleOlderError({ deps, error, sid, sessionToken, generation, controller });
    } finally {
      finishRequest(controller, sessionToken);
    }
  }

  function onVisibleLogicalRangeChange(range: LogicalRangeLike | null): void {
    if (!range) return;
    const state = useSessionStore.getState();
    const buffer = bufferRef.current;
    const eligible =
      state.sessionId !== null &&
      !state.loading &&
      buffer !== null &&
      state.hasMoreHistory &&
      buffer.length < MAX_CANDLES &&
      range.from < HISTORY_TRIGGER_FROM;
    if (!eligible) {
      clearTimer();
      return;
    }
    if (inFlightRef.current) return;
    clearTimer();
    timerRef.current = window.setTimeout(() => {
      timerRef.current = null;
      void loadOlder();
    }, HISTORY_DEBOUNCE_MS);
  }

  return { onVisibleLogicalRangeChange, cancelHistory };
}
