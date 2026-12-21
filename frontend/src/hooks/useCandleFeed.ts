/** Replay feed: initial window, REST stepping, WS autoplay and timeframe switch. */

import { useEffect, useRef } from "react";
import type { RefObject } from "react";

import {
  apiErrorMessage,
  getCandles,
  patchSession,
  stepSession,
} from "../api/client";
import type { StepResponse } from "../api/types";
import { ReplaySocket } from "../api/ws";
import type { ChartController } from "../components/chart/useLightweightChart";
import {
  isTimeframeAllowed,
  timeframeLabelFromSeconds,
  timeframeSeconds,
} from "../lib/format";
import { CandleBuffer, MAX_CANDLES } from "../store/candleBuffer";
import { useSessionStore } from "../store/sessionStore";
import {
  applyCandleWindow,
  applyFrameCandles,
  WINDOW_LIMIT,
  type FeedRefs,
} from "./feedWindow";
import { useHistoryLoader } from "./useHistoryLoader";
import type { LogicalRangeLike } from "../components/chart/useLightweightChart";

export interface CandleFeed {
  onVisibleLogicalRangeChange: (range: LogicalRangeLike | null) => void;
  step: () => Promise<void>;
  play: () => void;
  pause: () => void;
  setSpeed: (barsPerSec: number) => void;
  changeTimeframe: (viewTf: string) => Promise<void>;
}

export function useCandleFeed(
  chartRef: RefObject<ChartController | null>,
): CandleFeed {
  const sessionId = useSessionStore((state) => state.sessionId);
  const sessionTokenRef = useRef(0);
  const loadGenerationRef = useRef(0);
  const bufferRef = useRef<CandleBuffer | null>(null);
  const socketRef = useRef<ReplaySocket | null>(null);
  const stepQueueRef = useRef<Promise<void>>(Promise.resolve());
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
      if (!isCurrentSession(sessionToken)) return;
      if (loadGenerationRef.current !== generation) return;
      if (useSessionStore.getState().sessionId !== sid) return;
      applyCandleWindow(refs, list);
      useSessionStore.getState().setLoading(false);
    } catch (error) {
      if (!isCurrentSession(sessionToken)) return;
      if (loadGenerationRef.current !== generation) return;
      const store = useSessionStore.getState();
      store.setError(apiErrorMessage(error));
      store.setLoading(false);
    }
  }

  function applyFrame(
    frame: StepResponse,
    sid: string,
    sessionToken: number,
  ): void {
    if (!isCurrentSession(sessionToken)) return;
    const store = useSessionStore.getState();
    if (store.sessionId !== sid) return;
    store.applyStep(frame);
    if (frame.truncated) {
      void loadWindow(sid, sessionToken, "refetch");
      return;
    }
    const buffer = bufferRef.current;
    if (!buffer) return;
    applyFrameCandles(buffer, chartRef.current, frame);
    useSessionStore.getState().setBufferLength(buffer.length);
    if (frame.finished) useSessionStore.getState().setPlaying(false);
  }

  function openSocket(sid: string, sessionToken: number): void {
    closeSocket();
    let sock: ReplaySocket | null = null;
    sock = new ReplaySocket(sid, {
      onFrame: (frame) => {
        if (socketRef.current !== sock) return;
        applyFrame(frame, sid, sessionToken);
      },
      onPaused: () => {
        if (socketRef.current === sock) useSessionStore.getState().setPlaying(false);
      },
      onFinished: () => {
        if (socketRef.current === sock) useSessionStore.getState().setPlaying(false);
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
    if (!sid) {
      closeSocket();
      bufferRef.current = null;
      return;
    }
    useSessionStore.getState().resetFeed();
    bufferRef.current = new CandleBuffer(MAX_CANDLES);
    void loadWindow(sid, sessionToken, "initial");
    openSocket(sid, sessionToken);
    return () => {
      sessionTokenRef.current += 1;
      loadGenerationRef.current += 1;
      history.cancelHistory();
      closeSocket();
      bufferRef.current = null;
    };
    // Session lifecycle only; feed helpers read refs and store state directly.
  }, [sessionId]);

  async function performStep(): Promise<void> {
    const state = useSessionStore.getState();
    const sid = state.sessionId;
    if (!sid || state.finished || state.loading || state.playing) return;
    const sessionToken = sessionTokenRef.current;
    try {
      const frame = await stepSession(sid, { n: 1, unit: "base" });
      if (!isCurrentSession(sessionToken)) return;
      if (useSessionStore.getState().sessionId !== sid) return;
      applyFrame(frame, sid, sessionToken);
    } catch (error) {
      if (!isCurrentSession(sessionToken)) return;
      if (useSessionStore.getState().sessionId !== sid) return;
      useSessionStore.getState().setError(apiErrorMessage(error));
    }
  }

  function step(): Promise<void> {
    const next = stepQueueRef.current.then(() => performStep());
    stepQueueRef.current = next.catch(() => undefined);
    return next;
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

  function pause(): void {
    useSessionStore.getState().setPlaying(false);
    socketRef.current?.pause();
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
    const store = useSessionStore.getState();
    store.setPlaying(false);
    store.setError(null);
    store.setLoading(true);
    const generation = ++loadGenerationRef.current;
    try {
      const patched = await patchSession(sid, { view_tf: viewTf });
      if (!isCurrentSession(sessionToken)) return;
      if (loadGenerationRef.current !== generation) return;
      if (useSessionStore.getState().sessionId !== sid) return;
      useSessionStore
        .getState()
        .syncSession(patched, timeframeLabelFromSeconds(patched.view_tf_s));
      const list = await getCandles(sid, { limit: WINDOW_LIMIT });
      if (!isCurrentSession(sessionToken)) return;
      if (loadGenerationRef.current !== generation) return;
      if (useSessionStore.getState().sessionId !== sid) return;
      applyCandleWindow(refs, list);
      useSessionStore.getState().setLoading(false);
      openSocket(sid, sessionToken);
    } catch (error) {
      if (!isCurrentSession(sessionToken)) return;
      if (loadGenerationRef.current !== generation) return;
      if (useSessionStore.getState().sessionId !== sid) return;
      const current = useSessionStore.getState();
      current.setError(apiErrorMessage(error));
      current.setLoading(false);
      openSocket(sid, sessionToken);
    }
  }

  return {
    onVisibleLogicalRangeChange: history.onVisibleLogicalRangeChange,
    step,
    play,
    pause,
    setSpeed,
    changeTimeframe,
  };
}
