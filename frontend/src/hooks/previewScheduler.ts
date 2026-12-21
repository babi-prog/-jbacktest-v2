/** Debounced preview scheduler: cancels stale requests before they can apply. */

import { apiErrorMessage } from "../api/client";
import type { OrderRequest, PreviewResult } from "../api/types";

export interface PreviewFetchArgs {
  sessionId: string;
  body: OrderRequest;
  signal: AbortSignal;
}

export interface PreviewSchedulerCallbacks {
  onStart: () => void;
  onSuccess: (result: PreviewResult) => void;
  onError: (message: string) => void;
  onClear: () => void;
}

export interface PreviewRequest {
  sessionId: string;
  body: OrderRequest;
}

export const PREVIEW_DEBOUNCE_MS = 120;

export class PreviewScheduler {
  private timer: ReturnType<typeof setTimeout> | null = null;
  private controller: AbortController | null = null;
  private sequence = 0;

  constructor(
    private readonly fetcher: (args: PreviewFetchArgs) => Promise<PreviewResult>,
    private readonly callbacks: PreviewSchedulerCallbacks,
    private readonly delayMs: number = PREVIEW_DEBOUNCE_MS,
  ) {}

  schedule(request: PreviewRequest | null, immediate = false): void {
    this.sequence += 1;
    this.cancelPending();
    if (!request) {
      this.callbacks.onClear();
      return;
    }
    const seq = this.sequence;
    const run = (): void => {
      this.timer = null;
      if (seq !== this.sequence) return;
      const controller = new AbortController();
      this.controller = controller;
      this.callbacks.onStart();
      this.fetcher({
        sessionId: request.sessionId,
        body: request.body,
        signal: controller.signal,
      })
        .then((result) => {
          if (seq !== this.sequence || controller.signal.aborted) return;
          this.controller = null;
          this.callbacks.onSuccess(result);
        })
        .catch((error: unknown) => {
          if (seq !== this.sequence || controller.signal.aborted) return;
          this.controller = null;
          this.callbacks.onError(apiErrorMessage(error));
        });
    };
    if (immediate) run();
    else this.timer = setTimeout(run, this.delayMs);
  }

  cancel(): void {
    this.sequence += 1;
    this.cancelPending();
  }

  private cancelPending(): void {
    if (this.timer !== null) {
      clearTimeout(this.timer);
      this.timer = null;
    }
    const controller = this.controller;
    this.controller = null;
    controller?.abort();
  }
}
