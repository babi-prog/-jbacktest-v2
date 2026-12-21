/** Pure replay controller: single-flight guard, 20/s step throttle and speed keys. */

import type { StepUnit } from "../api/types";

export const SPEED_OPTIONS = [1, 2, 5, 10, 30] as const;
export const STEP_THROTTLE_MS = 50;
export const MAX_STEP_COUNT = 5_000;

export interface ReplaySnapshot {
  sessionId: string | null;
  playing: boolean;
  speed: number;
  finished: boolean;
  loading: boolean;
}

export interface ReplayCoreDeps {
  step: (n: number, unit: StepUnit) => Promise<void>;
  jump: (toTs: number) => Promise<void>;
  play: () => void;
  pause: () => void;
  setSpeed: (barsPerSec: number) => void;
  getState: () => ReplaySnapshot;
  now?: () => number;
  minStepIntervalMs?: number;
  onInFlight?: (inFlight: boolean) => void;
  onError?: (error: unknown) => void;
}

export interface ReplayCoreApi {
  stepOne: () => boolean;
  stepN: (n: number) => boolean;
  stepView: () => boolean;
  jumpTo: (toTs: number) => boolean;
  play: () => void;
  pause: () => void;
  togglePlay: () => void;
  speedUp: () => void;
  speedDown: () => void;
  setSpeed: (barsPerSec: number) => void;
  getInFlight: () => boolean;
  dispose: () => void;
}

export function createReplayCore(deps: ReplayCoreDeps): ReplayCoreApi {
  const now = deps.now ?? (() => Date.now());
  const minInterval = deps.minStepIntervalMs ?? STEP_THROTTLE_MS;
  let inFlight = false;
  let disposed = false;
  let lastStepAt = Number.NEGATIVE_INFINITY;

  function canStep(): boolean {
    const state = deps.getState();
    return Boolean(state.sessionId) && !state.finished && !state.loading && !state.playing;
  }

  function runPromise(task: () => Promise<void>): void {
    inFlight = true;
    deps.onInFlight?.(true);
    let promise: Promise<void>;
    try {
      promise = task();
    } catch (error) {
      promise = Promise.reject(error);
    }
    promise
      .catch((error: unknown) => {
        if (!disposed) deps.onError?.(error);
      })
      .finally(() => {
        inFlight = false;
        if (!disposed) deps.onInFlight?.(false);
      });
  }

  function stepN(n: number): boolean {
    const count = Math.floor(n);
    if (!Number.isFinite(count) || count < 1 || count > MAX_STEP_COUNT) return false;
    if (inFlight || !canStep()) return false;
    const stamp = now();
    if (stamp - lastStepAt < minInterval) return false;
    lastStepAt = stamp;
    runPromise(() => deps.step(count, "base"));
    return true;
  }

  function stepOne(): boolean {
    return stepN(1);
  }

  function stepView(): boolean {
    if (inFlight || !canStep()) return false;
    const stamp = now();
    if (stamp - lastStepAt < minInterval) return false;
    lastStepAt = stamp;
    runPromise(() => deps.step(1, "view"));
    return true;
  }

  function jumpTo(toTs: number): boolean {
    const state = deps.getState();
    if (inFlight || !state.sessionId || state.loading || !Number.isFinite(toTs)) return false;
    if (state.playing) deps.pause();
    runPromise(() => deps.jump(Math.floor(toTs)));
    return true;
  }

  function play(): void {
    const state = deps.getState();
    if (!state.sessionId || state.loading || state.finished) return;
    deps.play();
  }

  function pause(): void {
    deps.pause();
  }

  function togglePlay(): void {
    if (deps.getState().playing) pause();
    else play();
  }

  function speedUp(): void {
    const current = deps.getState().speed;
    const next = SPEED_OPTIONS.find((value) => value > current) ?? SPEED_OPTIONS[SPEED_OPTIONS.length - 1];
    if (next !== undefined && next !== current) deps.setSpeed(next);
  }

  function speedDown(): void {
    const current = deps.getState().speed;
    let next: number | undefined = SPEED_OPTIONS[0];
    for (const value of SPEED_OPTIONS) {
      if (value < current) next = value;
    }
    if (next !== undefined && next !== current) deps.setSpeed(next);
  }

  function setSpeed(barsPerSec: number): void {
    if (!Number.isFinite(barsPerSec) || barsPerSec <= 0) return;
    deps.setSpeed(barsPerSec);
  }

  return {
    stepOne,
    stepN,
    stepView,
    jumpTo,
    play,
    pause,
    togglePlay,
    speedUp,
    speedDown,
    setSpeed,
    getInFlight: () => inFlight,
    dispose: () => {
      disposed = true;
    },
  };
}
