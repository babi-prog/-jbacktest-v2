import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { PreviewResult } from "../api/types";
import {
  PREVIEW_DEBOUNCE_MS,
  PreviewScheduler,
  type PreviewFetchArgs,
  type PreviewRequest,
} from "./previewScheduler";

const preview = (qty: number): PreviewResult => ({
  qty,
  risk_amount: 100,
  reward_amount: null,
  rr: null,
  margin: 10,
  valid: true,
  reason: null,
});

const request = (qty: number): PreviewRequest => ({
  sessionId: "sess-1",
  body: { side: "long", type: "market", qty },
});

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

function setup(impl?: (args: PreviewFetchArgs) => Promise<PreviewResult>) {
  const calls: PreviewFetchArgs[] = [];
  const fetcher = vi.fn((args: PreviewFetchArgs) => {
    calls.push(args);
    return impl ? impl(args) : Promise.resolve(preview(1));
  });
  const onStart = vi.fn();
  const onSuccess = vi.fn();
  const onError = vi.fn();
  const onClear = vi.fn();
  const scheduler = new PreviewScheduler(fetcher, {
    onStart,
    onSuccess,
    onError,
    onClear,
  });
  return { scheduler, calls, fetcher, onStart, onSuccess, onError, onClear };
}

async function flush(): Promise<void> {
  await Promise.resolve();
  await Promise.resolve();
}

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("PreviewScheduler debounce", () => {
  it("coalesces rapid schedules into one request after the delay", async () => {
    const { scheduler, calls, fetcher, onStart, onSuccess } = setup();

    scheduler.schedule(request(1));
    scheduler.schedule(request(2));
    scheduler.schedule(request(3));
    expect(fetcher).not.toHaveBeenCalled();

    await vi.advanceTimersByTimeAsync(PREVIEW_DEBOUNCE_MS - 1);
    expect(fetcher).not.toHaveBeenCalled();

    await vi.advanceTimersByTimeAsync(1);
    expect(fetcher).toHaveBeenCalledTimes(1);
    expect(calls[0]?.body.qty).toBe(3);
    expect(calls[0]?.signal.aborted).toBe(false);
    expect(onStart).toHaveBeenCalledTimes(1);

    await flush();
    expect(onSuccess).toHaveBeenCalledWith(preview(1));
  });

  it("skips the debounce when immediate is true", async () => {
    const { scheduler, fetcher, onSuccess } = setup();

    scheduler.schedule(request(1), true);
    expect(fetcher).toHaveBeenCalledTimes(1);

    await flush();
    expect(onSuccess).toHaveBeenCalledTimes(1);
  });

  it("clears and cancels a pending timer when scheduled with null", async () => {
    const { scheduler, fetcher, onClear } = setup();

    scheduler.schedule(request(1));
    scheduler.schedule(null);
    expect(onClear).toHaveBeenCalledTimes(1);

    await vi.advanceTimersByTimeAsync(PREVIEW_DEBOUNCE_MS * 2);
    expect(fetcher).not.toHaveBeenCalled();
  });
});

describe("PreviewScheduler abort", () => {
  it("aborts the in-flight request and ignores its late success", async () => {
    const first = deferred<PreviewResult>();
    const second = deferred<PreviewResult>();
    const pending = [first.promise, second.promise];
    const { scheduler, calls, onStart, onSuccess } = setup(
      () => pending.shift() ?? Promise.reject(new Error("unexpected request")),
    );

    scheduler.schedule(request(1), true);
    expect(calls[0]?.signal.aborted).toBe(false);

    scheduler.schedule(request(2), true);
    expect(calls[0]?.signal.aborted).toBe(true);
    expect(calls[1]?.signal.aborted).toBe(false);
    expect(onStart).toHaveBeenCalledTimes(2);

    first.resolve(preview(1));
    await flush();
    expect(onSuccess).not.toHaveBeenCalled();

    second.resolve(preview(2));
    await flush();
    expect(onSuccess).toHaveBeenCalledTimes(1);
    expect(onSuccess).toHaveBeenCalledWith(preview(2));
  });

  it("ignores an error from an aborted request", async () => {
    const first = deferred<PreviewResult>();
    const pending = [first.promise, Promise.resolve(preview(2))];
    const { scheduler, onError } = setup(
      () => pending.shift() ?? Promise.reject(new Error("unexpected request")),
    );

    scheduler.schedule(request(1), true);
    scheduler.schedule(request(2), true);

    first.reject(new Error("aborted"));
    await flush();
    expect(onError).not.toHaveBeenCalled();
  });

  it("reports an error from the latest request only", async () => {
    const { scheduler, onError } = setup(() => Promise.reject(new Error("preview failed")));

    scheduler.schedule(request(1), true);
    await flush();
    expect(onError).toHaveBeenCalledWith("preview failed");
  });

  it("cancel aborts in-flight work and drops its late result", async () => {
    const pending = deferred<PreviewResult>();
    const { scheduler, calls, onSuccess } = setup(() => pending.promise);

    scheduler.schedule(request(1), true);
    scheduler.cancel();
    expect(calls[0]?.signal.aborted).toBe(true);

    pending.resolve(preview(1));
    await flush();
    expect(onSuccess).not.toHaveBeenCalled();
  });

  it("cancel drops a pending timer without calling the fetcher", async () => {
    const { scheduler, fetcher } = setup();

    scheduler.schedule(request(1));
    scheduler.cancel();

    await vi.advanceTimersByTimeAsync(PREVIEW_DEBOUNCE_MS * 2);
    expect(fetcher).not.toHaveBeenCalled();
  });
});
