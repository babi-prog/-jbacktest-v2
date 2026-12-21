import { afterEach, describe, expect, it, vi } from "vitest";

import type { StepUnit } from "../api/types";
import { createReplayCore, STEP_THROTTLE_MS, type ReplaySnapshot } from "./replayControllerCore";

const baseState: ReplaySnapshot = {
  sessionId: "sess-1",
  playing: false,
  speed: 10,
  finished: false,
  loading: false,
};

afterEach(() => {
  vi.restoreAllMocks();
});

function makeCore(overrides: {
  step?: (n: number, unit: StepUnit) => Promise<void>;
  state?: () => ReplaySnapshot;
  now?: () => number;
  onInFlight?: (value: boolean) => void;
} = {}) {
  const calls: [number, StepUnit][] = [];
  const flags: boolean[] = [];
  const core = createReplayCore({
    step: (n, unit) => {
      calls.push([n, unit]);
      return overrides.step ? overrides.step(n, unit) : Promise.resolve();
    },
    jump: async () => undefined,
    play: vi.fn(),
    pause: vi.fn(),
    setSpeed: vi.fn(),
    getState: overrides.state ?? (() => baseState),
    now: overrides.now ?? (() => 1_000),
    onInFlight: overrides.onInFlight ?? ((value) => flags.push(value)),
  });
  return { core, calls, flags };
}

async function flush(): Promise<void> {
  await new Promise((resolve) => setTimeout(resolve, 0));
}

describe("useReplayController in-flight guard", () => {
  it("drops rapid presses while a step request is still in flight", async () => {
    const pending: { resolve?: () => void } = {};
    const { core, calls, flags } = makeCore({
      step: () =>
        new Promise<void>((resolve) => {
          pending.resolve = resolve;
        }),
    });

    expect(core.stepOne()).toBe(true);
    expect(core.stepOne()).toBe(false);
    expect(core.stepOne()).toBe(false);
    expect(calls).toEqual([[1, "base"]]);
    expect(core.getInFlight()).toBe(true);
    expect(flags).toEqual([true]);

    pending.resolve?.();
    await flush();
    expect(core.getInFlight()).toBe(false);
    expect(flags).toEqual([true, false]);
    expect(calls).toHaveLength(1);
  });

  it("throttles repeat steps to 20 per second after completion", async () => {
    let nowMs = 1_000;
    const { core, calls } = makeCore({ now: () => nowMs });

    expect(core.stepOne()).toBe(true);
    await flush();
    nowMs += STEP_THROTTLE_MS - 10;
    expect(core.stepOne()).toBe(false);
    nowMs += 20;
    expect(core.stepOne()).toBe(true);
    await flush();
    expect(calls).toEqual([[1, "base"], [1, "base"]]);
  });

  it("maps hotkey step actions to base/view units and speeds", async () => {
    const setSpeed = vi.fn();
    let nowMs = 1_000;
    const { core, calls } = makeCore({ now: () => nowMs });
    expect(core.stepN(10)).toBe(true);
    await flush();
    nowMs += STEP_THROTTLE_MS;
    expect(core.stepView()).toBe(true);
    await flush();
    expect(calls).toEqual([[10, "base"], [1, "view"]]);

    const core2 = createReplayCore({
      step: async (n, unit) => { calls.push([n, unit]); },
      jump: async () => undefined,
      play: vi.fn(),
      pause: vi.fn(),
      setSpeed,
      getState: () => ({ ...baseState, speed: 5 }),
      now: () => 2_000,
    });
    expect(core2.stepView()).toBe(true);
    expect(calls[calls.length - 1]).toEqual([1, "view"]);
    core2.speedUp();
    expect(setSpeed).toHaveBeenCalledWith(10);
    core2.speedDown();
    expect(setSpeed).toHaveBeenCalledWith(2);
  });

  it("does not step while playing, loading or finished", async () => {
    for (const state of [
      { ...baseState, playing: true },
      { ...baseState, loading: true },
      { ...baseState, finished: true },
      { ...baseState, sessionId: null },
    ]) {
      const { core, calls } = makeCore({ state: () => state });
      expect(core.stepOne()).toBe(false);
      expect(calls).toHaveLength(0);
    }
  });

  it("reports step failures and clears in-flight state", async () => {
    const onError = vi.fn();
    const errors: unknown[] = [];
    const flags: boolean[] = [];
    const core = createReplayCore({
      step: async () => {
        throw new Error("network down");
      },
      jump: async () => undefined,
      play: vi.fn(),
      pause: vi.fn(),
      setSpeed: vi.fn(),
      getState: () => baseState,
      now: () => 3_000,
      onInFlight: (value) => flags.push(value),
      onError: (error) => {
        onError(error);
        errors.push(error);
      },
    });
    expect(core.stepOne()).toBe(true);
    await flush();
    expect(errors).toHaveLength(1);
    expect(onError).toHaveBeenCalledTimes(1);
    expect(core.getInFlight()).toBe(false);
    expect(flags).toEqual([true, false]);
  });
});
