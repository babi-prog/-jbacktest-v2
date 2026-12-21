/**
 * Splits per-frame chart work from React-visible store updates.
 *
 * Candle buffers and `series.update()` run for every WS frame, while state
 * updates visible to React are coalesced to at most 20/s (50 ms). Trade events
 * are still processed immediately so fills/closes toast and pause autoplay.
 */

import type { StepResponse } from "../api/types";

export const FRAME_SYNC_INTERVAL_MS = 50;

export interface FrameSyncDeps {
  applyState: (frame: StepResponse) => void;
  processEvents: (frame: StepResponse) => boolean;
  onPauseRequested: () => void;
  intervalMs?: number;
  now?: () => number;
}

export interface FrameSync {
  push: (frame: StepResponse, immediate?: boolean) => void;
  flush: () => void;
  cancel: () => void;
}

export function createFrameSync(deps: FrameSyncDeps): FrameSync {
  const interval = deps.intervalMs ?? FRAME_SYNC_INTERVAL_MS;
  const now = deps.now ?? (() => Date.now());
  let pending: StepResponse | null = null;
  let timer: ReturnType<typeof setTimeout> | null = null;
  let lastFlush = Number.NEGATIVE_INFINITY;

  function clearTimer(): void {
    if (timer === null) return;
    clearTimeout(timer);
    timer = null;
  }

  function applyPending(): void {
    if (!pending) return;
    const frame = pending;
    pending = null;
    lastFlush = now();
    deps.applyState(frame);
  }

  function flush(): void {
    clearTimer();
    applyPending();
  }

  function schedule(): void {
    const elapsed = now() - lastFlush;
    if (elapsed >= interval) {
      clearTimer();
      applyPending();
      return;
    }
    if (timer !== null) return;
    timer = setTimeout(() => {
      timer = null;
      applyPending();
    }, Math.max(0, interval - elapsed));
  }

  function push(frame: StepResponse, immediate = false): void {
    const shouldPause = deps.processEvents(frame);
    pending = frame;
    if (immediate) {
      flush();
    } else if (frame.finished) {
      flush();
    } else {
      schedule();
    }
    if (shouldPause) {
      flush();
      deps.onPauseRequested();
    }
  }

  return {
    push,
    flush,
    cancel: () => {
      clearTimer();
      pending = null;
    },
  };
}
