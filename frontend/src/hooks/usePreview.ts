/** Subscribes to draft/risk changes and schedules debounced, abortable previews. */

import { useEffect } from "react";

import { previewOrder } from "../api/client";
import type { OrderDraft } from "../api/types";
import { buildOrderRequest } from "../lib/tradeDraft";
import { useSessionStore } from "../store/sessionStore";
import { useTradeStore } from "../store/tradeStore";
import { PreviewScheduler, type PreviewRequest } from "./previewScheduler";

function currentTickSize(symbol: string | null): number {
  if (!symbol) return 0.01;
  const info = useSessionStore.getState().symbols.find((item) => item.symbol === symbol);
  return info?.spec.tick_size ?? 0.01;
}

function createScheduler(): PreviewScheduler {
  return new PreviewScheduler(
    (args) => previewOrder(args.sessionId, args.body, args.signal),
    {
      onStart: () => {
        const store = useTradeStore.getState();
        store.setPreviewLoading(true);
        store.setPreviewError(null);
      },
      onSuccess: (result) => {
        const store = useTradeStore.getState();
        store.setPreview(result);
        store.setPreviewLoading(false);
        store.setPreviewError(null);
      },
      onError: (message) => {
        const store = useTradeStore.getState();
        store.setPreviewError(message);
        store.setPreviewLoading(false);
      },
      onClear: () => {
        const store = useTradeStore.getState();
        store.setPreview(null);
        store.setPreviewLoading(false);
        store.setPreviewError(null);
      },
    },
  );
}

export function usePreview(): void {
  const sessionId = useSessionStore((state) => state.sessionId);
  const symbol = useSessionStore((state) => state.symbol);

  useEffect(() => {
    const scheduler = createScheduler();
    const tick = currentTickSize(symbol);
    let lastDraft: OrderDraft | null = null;
    let lastNonce = useTradeStore.getState().previewNonce;

    const sync = (): void => {
      const state = useTradeStore.getState();
      const draft = state.draft;
      if (!sessionId || !draft) {
        if (lastDraft !== null) {
          lastDraft = null;
          scheduler.schedule(null);
        }
        return;
      }
      if (state.draggingLine) return;
      const immediate = state.previewNonce !== lastNonce;
      lastNonce = state.previewNonce;
      if (draft === lastDraft && !immediate) return;
      lastDraft = draft;
      const request: PreviewRequest = {
        sessionId,
        body: buildOrderRequest(draft, tick),
      };
      scheduler.schedule(request, immediate);
    };

    const unsubscribe = useTradeStore.subscribe(sync);
    sync();
    return () => {
      unsubscribe();
      scheduler.cancel();
    };
  }, [sessionId, symbol]);
}
