/** Replay feed: initial window, REST stepping/jump, WS autoplay and timeframe switch. */

import { useEffect, useRef } from "react";
import type { RefObject } from "react";

import {
  apiErrorMessage,
  getCandles,
  jump as apiJump,
  patchSession,
  stepSession,
} from "../api/client";
import type { Candle, StepResponse, StepUnit } from "../api/types";
import { ReplaySocket } from "../api/ws";
import type { ChartController } from "../components/chart/useLightweightChart";
import {
  isTimeframeAllowed,
  timeframeLabelFromSeconds,
  timeframeSeconds,
} from "../lib/format";
import { CandleBuffer, MAX_CANDLES } from "../store/candleBuffer";
import { useSessionStore } from "../store/sessionStore";
import { useTradeStore } from "../store/tradeStore";
import {
  applyCandleWindow,
  applyFrameCandles,
  pickVisibleTail,
  WINDOW_LIMIT,
  type FeedRefs,
} from "./feedWindow";
import { createFrameSync, type FrameSync } from "./frameSync";
import { useHistoryLoader } from "./useHistoryLoader";
import type { LogicalRangeLike } from "../components/chart/useLightweightChart";

export interface CandleFeed {
  onVisibleLogicalRangeChange: (range: LogicalRangeLike | null) => void;
  step: (n?: number, unit?: StepUnit) => Promise<void>;
  jump: (toTs: number) => Promise<void>;
  play: () => void;
  pause: () => void;
  setSpeed: (barsPerSec: number) => void;
  changeTimeframe: (viewTf: string) => Promise<void>;
  getRecentCandles: (count?: number) => Candle[];
  getDraftCandles: (count?: number) => Candle[];
  goToTrade: (entryTs: number) => void;
}

export function useCandleFeed(
  chartRef: RefObject<ChartController | null>,
): CandleFeed {
  const sessionId = useSessionStore((state) => state.sessionId);
  const sessionTokenRef = useRef(0);
  const loadGenerationRef = useRef(0);
  const bufferRef = useRef<CandleBuffer | null>(null);
  const socketRef = useRef<ReplaySocket | null>(null);
  const syncRef = useRef<FrameSync | null>(null);
  const refs: FeedRefs = { chartRef, bufferRef };
  const history = useHistoryLoader({
    chartRef,
    bufferRef,
    sessionTokenRef,
    loadGenerationRef,
  });

  function isCurrentSession(token: number): boolean {
    return token === sessionTokenRef.current;
  }

  function closeSocket(): void {
    const existing = socketRef.current;
    socketRef.current = null;
    existing?.close();
  }

  function pause(): void {
    syncRef.current?.flush();
    useSessionStore.getState().setPlaying(false);
    socketRef.current?.pause();
  }

  async function loadWindow(
    sid: string,
    sessionToken: number,
    mode: "initial" | "refetch",
  ): Promise<void> {
    const generation = ++loadGenerationRef.current;
    if (mode === "refetch") history.cancelHistory();
    useSessionStore.getState().setLoading(true);
    try {
      const list = await getCandles(sid, { limit: WINDOW_LIMIT });
      if (!isCurrentSession(sessionToken) || loadGenerationRef.current !== generation) return;
      if (useSessionStore.getState().sessionId !== sid) return;
      applyCandleWindow(refs, list);
      useSessionStore.getState().setLoading(false);
    } catch (error) {
      if (!isCurrentSession(sessionToken) || loadGenerationRef.current !== generation) return;
      const store = useSessionStore.getState();
      store.setError(apiErrorMessage(error));
      store.setLoading(false);
    }
  }

  function applyFrame(
    frame: StepResponse,
    sid: string,
    sessionToken: number,
    immediate: boolean,
  ): void {
    if (!isCurrentSession(sessionToken)) return;
    if (useSessionStore.getState().sessionId !== sid) return;
    const sync = syncRef.current;
    if (frame.truncated) {
      sync?.push(frame, true);
      void loadWindow(sid, sessionToken, "refetch");
      return;
    }
    const buffer = bufferRef.current;
    if (!buffer) return;
    applyFrameCandles(buffer, chartRef.current, frame);
    sync?.push(frame, immediate);
  }

  function createSessionSync(sid: string): FrameSync {
    return createFrameSync({
      processEvents: (frame) => useTradeStore.getState().processFrameEvents(frame),
      applyState: (frame) => {
        if (useSessionStore.getState().sessionId !== sid) return;
        useSessionStore.getState().applyStep(frame);
        useTradeStore.getState().applyStepFrame(frame);
        const buffer = bufferRef.current;
        if (buffer) useSessionStore.getState().setBufferLength(buffer.length);
      },
      onPauseRequested: () => {
        if (useSessionStore.getState().playing) pause();
      },
    });
  }

  function openSocket(sid: string, sessionToken: number): void {
    closeSocket();
    let sock: ReplaySocket | null = null;
    sock = new ReplaySocket(sid, {
      onFrame: (frame) => {
        if (socketRef.current === sock) applyFrame(frame, sid, sessionToken, false);
      },
      onPaused: () => {
        if (socketRef.current !== sock) return;
        syncRef.current?.flush();
        useSessionStore.getState().setPlaying(false);
      },
      onFinished: () => {
        if (socketRef.current !== sock) return;
        syncRef.current?.flush();
        useSessionStore.getState().setPlaying(false);
      },
      onError: (detail) => {
        if (socketRef.current !== sock) return;
        const store = useSessionStore.getState();
        store.setError(detail);
        store.setPlaying(false);
      },
    });
    socketRef.current = sock;
    sock.connect();
  }

  useEffect(() => {
    const sid = sessionId;
    const sessionToken = ++sessionTokenRef.current;
    history.cancelHistory();
    syncRef.current?.cancel();
    syncRef.current = null;
    useTradeStore.getState().resetForSession();
    if (!sid) {
      closeSocket();
      bufferRef.current = null;
      return;
    }
    useSessionStore.getState().resetFeed();
    syncRef.current = createSessionSync(sid);
    bufferRef.current = new CandleBuffer(MAX_CANDLES);
    void loadWindow(sid, sessionToken, "initial");
    openSocket(sid, sessionToken);
    return () => {
      sessionTokenRef.current += 1;
      loadGenerationRef.current += 1;
      history.cancelHistory();
      syncRef.current?.cancel();
      syncRef.current = null;
      closeSocket();
      bufferRef.current = null;
    };
    // Session lifecycle only; feed helpers read refs and store state directly.
  }, [sessionId]);

  async function performStep(n = 1, unit: StepUnit = "base"): Promise<void> {
    const state = useSessionStore.getState();
    const sid = state.sessionId;
    if (!sid || state.finished || state.loading || state.playing) return;
    const sessionToken = sessionTokenRef.current;
    const frame = await stepSession(sid, { n, unit });
    if (!isCurrentSession(sessionToken)) return;
    if (useSessionStore.getState().sessionId !== sid) return;
    applyFrame(frame, sid, sessionToken, true);
  }

  async function jump(toTs: number): Promise<void> {
    const state = useSessionStore.getState();
    const sid = state.sessionId;
    if (!sid) return;
    const sessionToken = sessionTokenRef.current;
    const frame = await apiJump(sid, { to_ts: toTs });
    if (!isCurrentSession(sessionToken)) return;
    if (useSessionStore.getState().sessionId !== sid) return;
    applyFrame(frame, sid, sessionToken, true);
  }

  function play(): void {
    const state = useSessionStore.getState();
    if (!state.sessionId || state.loading || state.finished) return;
    if (!socketRef.current) {
      openSocket(state.sessionId, sessionTokenRef.current);
    }
    state.setError(null);
    state.setPlaying(true);
    socketRef.current?.play("base", state.speed);
  }

  function setSpeed(barsPerSec: number): void {
    useSessionStore.getState().setSpeed(barsPerSec);
    socketRef.current?.setSpeed(barsPerSec);
  }

  async function changeTimeframe(viewTf: string): Promise<void> {
    const state = useSessionStore.getState();
    const sid = state.sessionId;
    if (!sid || state.loading || viewTf === state.viewTf) return;
    const seconds = timeframeSeconds(viewTf);
    if (state.baseTfS !== null) {
      if (seconds === null || !isTimeframeAllowed(seconds, state.baseTfS)) return;
    }
    const sessionToken = sessionTokenRef.current;
    history.cancelHistory();
    closeSocket();
    syncRef.current?.flush();
    const store = useSessionStore.getState();
    store.setPlaying(false);
    store.setError(null);
    store.setLoading(true);
    const generation = ++loadGenerationRef.current;
    try {
      const patched = await patchSession(sid, { view_tf: viewTf });
      if (!isCurrentSession(sessionToken) || loadGenerationRef.current !== generation) return;
      if (useSessionStore.getState().sessionId !== sid) return;
      useSessionStore
        .getState()
        .syncSession(patched, timeframeLabelFromSeconds(patched.view_tf_s));
      const list = await getCandles(sid, { limit: WINDOW_LIMIT });
      if (!isCurrentSession(sessionToken) || loadGenerationRef.current !== generation) return;
      if (useSessionStore.getState().sessionId !== sid) return;
      applyCandleWindow(refs, list);
      useSessionStore.getState().setLoading(false);
      openSocket(sid, sessionToken);
    } catch (error) {
      if (!isCurrentSession(sessionToken) || loadGenerationRef.current !== generation) return;
      if (useSessionStore.getState().sessionId !== sid) return;
      const current = useSessionStore.getState();
      current.setError(apiErrorMessage(error));
      current.setLoading(false);
      openSocket(sid, sessionToken);
    }
  }

  function getRecentCandles(count = 20): Candle[] {
    return bufferRef.current?.tail(count) ?? [];
  }

  function getDraftCandles(count = 14): Candle[] {
    const buffer = bufferRef.current;
    if (!buffer) return [];
    const range = chartRef.current?.getVisibleLogicalRange() ?? null;
    return pickVisibleTail(buffer, range, count);
  }

  function goToTrade(entryTs: number): void {
    const buffer = bufferRef.current;
    const chart = chartRef.current;
    if (!buffer || !chart) return;
    const candles = buffer.toArray();
    if (candles.length === 0) return;
    let index = candles.findIndex((candle) => candle.t >= entryTs);
    if (index < 0) index = candles.length - 1;
    const visible = 120;
    const from = Math.max(0, index - Math.floor(visible / 2));
    const to = from + visible + 6;
    chart.setVisibleLogicalRange({ from, to });
  }

  return {
    onVisibleLogicalRangeChange: history.onVisibleLogicalRangeChange,
    step: performStep,
    jump,
    play,
    pause,
    setSpeed,
    changeTimeframe,
    getRecentCandles,
    getDraftCandles,
    goToTrade,
  };
}
