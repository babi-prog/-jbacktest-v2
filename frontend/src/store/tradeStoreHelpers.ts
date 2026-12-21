/** Shared helpers for trade-store slices: toasts, markers and server sync. */

import type { SessionState, SymbolSpec } from "../api/types";
import type { Toast, ToastTone, TradeMarker } from "../lib/tradeEvents";
import { useSessionStore } from "./sessionStore";
import type { TradeGet, TradeHelpers, TradeSet } from "./tradeStoreTypes";

export const MAX_MARKERS = 1_500;
export const MAX_TOASTS = 5;

export function pushToastWithSeq(
  toasts: readonly Toast[],
  seq: number,
  text: string,
  tone: ToastTone,
): { toasts: Toast[]; toastSeq: number } {
  const nextSeq = seq + 1;
  return {
    toasts: [...toasts, { id: nextSeq, text, tone }].slice(-MAX_TOASTS),
    toastSeq: nextSeq,
  };
}

export function activeSessionId(): string | null {
  return useSessionStore.getState().sessionId;
}

export function activeSpec(): SymbolSpec | null {
  const state = useSessionStore.getState();
  if (!state.symbol) return null;
  return state.symbols.find((item) => item.symbol === state.symbol)?.spec ?? null;
}

export function tickNow(): number {
  return activeSpec()?.tick_size ?? 0.01;
}

export function resolveSpec(spec: SymbolSpec | null): SymbolSpec | null {
  return spec ?? activeSpec();
}

export function createTradeHelpers(set: TradeSet, get: TradeGet): TradeHelpers {
  function toast(text: string, tone: ToastTone = "info"): void {
    const state = get();
    set(pushToastWithSeq(state.toasts, state.toastSeq, text, tone));
  }

  function addMarker(marker: TradeMarker): void {
    const current = get().markers;
    if (current.some((item) => item.id === marker.id)) return;
    set({ markers: [...current, marker].slice(-MAX_MARKERS) });
  }

  function applyServerState(state: SessionState): void {
    useSessionStore.getState().syncSession(state);
    set({ positions: state.positions, pendingOrders: state.pending_orders });
  }

  return { toast, addMarker, applyServerState };
}
