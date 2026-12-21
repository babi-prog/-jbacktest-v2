/** Server book mirroring and replay-frame event/state processing. */

import type { EngineEvent, StepResponse } from "../api/types";
import { useJournalStore } from "./journalStore";
import { applyLastPriceToDraft } from "../lib/tradeDraft";
import {
  eventMarker,
  eventPausesAutoplay,
  eventToast,
  type Toast,
  type TradeMarker,
} from "../lib/tradeEvents";
import { snapToTick } from "../lib/priceMath";
import {
  MAX_MARKERS,
  MAX_TOASTS,
  pushToastWithSeq,
  tickNow,
} from "./tradeStoreHelpers";
import type {
  TradeGet,
  TradeHelpers,
  TradeSet,
  TradeStoreState,
} from "./tradeStoreTypes";

export type BookActions = Pick<
  TradeStoreState,
  | "syncBook"
  | "processFrameEvents"
  | "applyStepFrame"
  | "setLastPrice"
  | "addToast"
  | "dismissToast"
  | "resetForSession"
>;

interface EventResult {
  markers: TradeMarker[];
  toasts: Toast[];
  toastSeq: number;
  changed: boolean;
  pause: boolean;
}

function collectEvents(
  events: readonly EngineEvent[],
  state: TradeStoreState,
): EventResult {
  let markers = state.markers;
  let toasts = state.toasts;
  let toastSeq = state.toastSeq;
  let changed = false;
  let pause = false;
  for (const event of events) {
    const marker = eventMarker(event);
    if (marker && !markers.some((item) => item.id === marker.id)) {
      markers = [...markers, marker].slice(-MAX_MARKERS);
      changed = true;
    }
    const info = eventToast(event);
    if (info) {
      const next = pushToastWithSeq(toasts, toastSeq, info.text, info.tone);
      toasts = next.toasts.slice(-MAX_TOASTS);
      toastSeq = next.toastSeq;
      changed = true;
    }
    if (eventPausesAutoplay(event)) pause = true;
  }
  return { markers, toasts, toastSeq, changed, pause };
}

function pickStepClose(frame: StepResponse): number | undefined {
  const lastClosed = frame.new_closed[frame.new_closed.length - 1];
  return frame.candle?.c ?? lastClosed?.c;
}

function applyFrameState(
  set: TradeSet,
  get: TradeGet,
  frame: StepResponse,
): void {
  const state = get();
  const lastClose = pickStepClose(frame);
  const tick = tickNow();
  let draft = state.draft;
  let lastPrice = state.lastPrice;
  if (lastClose !== undefined) {
    lastPrice = snapToTick(lastClose, tick);
    if (draft) draft = applyLastPriceToDraft(draft, lastPrice, tick);
  }
  set({
    positions: frame.positions,
    pendingOrders: frame.pending_orders,
    lastPrice,
    ...(draft !== state.draft ? { draft } : {}),
  });
}

export function createBookActions(
  set: TradeSet,
  get: TradeGet,
  helpers: TradeHelpers,
): BookActions {
  return {
    syncBook: (positions, pendingOrders) => set({ positions, pendingOrders }),

    processFrameEvents: (frame) => {
      const events = frame.events ?? [];
      if (events.length === 0) return false;
      const state = get();
      const result = collectEvents(events, state);
      if (events.some((event) => event.type === "close")) {
        useJournalStore.getState().bumpCloseVersion();
      }
      if (result.changed) {
        set({
          markers: result.markers,
          toasts: result.toasts,
          toastSeq: result.toastSeq,
        });
      }
      return result.pause && state.pauseOnFill;
    },

    applyStepFrame: (frame) => applyFrameState(set, get, frame),

    setLastPrice: (price, tickSize) => {
      if (!Number.isFinite(price)) return;
      const snapped = snapToTick(price, tickSize);
      const state = get();
      if (!state.draft) {
        if (state.lastPrice !== snapped) set({ lastPrice: snapped });
        return;
      }
      const draft = applyLastPriceToDraft(state.draft, snapped, tickSize);
      if (state.lastPrice === snapped && draft === state.draft) return;
      set({ lastPrice: snapped, ...(draft !== state.draft ? { draft } : {}) });
    },

    addToast: (text, tone = "info") => helpers.toast(text, tone),

    dismissToast: (id) => set({ toasts: get().toasts.filter((item) => item.id !== id) }),

    resetForSession: () => {
      set({
        draft: null,
        preview: null,
        previewLoading: false,
        previewError: null,
        previewNonce: 0,
        positions: [],
        pendingOrders: [],
        markers: [],
        toasts: [],
        draggingLine: false,
        placing: false,
        lastPrice: null,
        toastSeq: 0,
      });
    },
  };
}
