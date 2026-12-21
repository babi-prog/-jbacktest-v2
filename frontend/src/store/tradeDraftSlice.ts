/** Draft order, preview and preference actions for the trade store. */

import type { Candle, OrderDraft, OrderType, Side, SymbolSpec } from "../api/types";
import { DEFAULT_RR_KEY, RISK_PCT_KEY, writeNumberPref } from "../lib/tradePrefs";
import {
  applyDefaultRR,
  applyDraftField,
  applyDraftType,
  buildDraft,
  mirrorDraftSide,
  type DraftField,
} from "../lib/tradeDraft";
import { resolveSpec } from "./tradeStoreHelpers";
import type { TradeGet, TradeSet, TradeStoreState } from "./tradeStoreTypes";

export type DraftActions = Pick<
  TradeStoreState,
  | "createDraft"
  | "discardDraft"
  | "setDraftSide"
  | "setDraftType"
  | "setDraftField"
  | "setRiskPct"
  | "setDefaultRR"
  | "setDraggingLine"
  | "setPreview"
  | "setPreviewLoading"
  | "setPreviewError"
  | "setPauseOnFill"
  | "requestPreview"
>;

export function createDraftActions(set: TradeSet, get: TradeGet): DraftActions {
  return {
    createDraft: (side: Side, candles: readonly Candle[], spec: SymbolSpec | null) => {
      const resolved = resolveSpec(spec);
      if (!resolved) return;
      const state = get();
      const draft: OrderDraft | null = buildDraft(
        side,
        candles,
        resolved,
        state.riskPct,
        state.defaultRR,
      );
      if (!draft) return;
      set({
        draft,
        preview: null,
        previewError: null,
        lastPrice: draft.entry,
        previewNonce: state.previewNonce + 1,
      });
    },

    discardDraft: () => {
      set({ draft: null, preview: null, previewLoading: false, previewError: null });
    },

    setDraftSide: (side: Side, tickSize: number) => {
      const draft = get().draft;
      if (!draft) return;
      set({ draft: mirrorDraftSide(draft, side, tickSize), previewError: null });
    },

    setDraftType: (type: OrderType, tickSize: number) => {
      const draft = get().draft;
      if (!draft) return;
      set({
        draft: applyDraftType(draft, type, tickSize, get().lastPrice),
        previewError: null,
      });
    },

    setDraftField: (field: DraftField, price: number, tickSize: number) => {
      const draft = get().draft;
      if (!draft) return;
      const next = applyDraftField(draft, field, price, tickSize, get().lastPrice);
      if (next !== draft) set({ draft: next, previewError: null });
    },

    setRiskPct: (pct: number) => {
      if (!Number.isFinite(pct) || pct <= 0) return;
      writeNumberPref(RISK_PCT_KEY, pct);
      const draft = get().draft;
      set({
        riskPct: pct,
        ...(draft ? { draft: { ...draft, riskPct: pct }, previewError: null } : {}),
      });
    },

    setDefaultRR: (rr: number, tickSize: number) => {
      if (!Number.isFinite(rr) || rr <= 0) return;
      writeNumberPref(DEFAULT_RR_KEY, rr);
      const draft = get().draft;
      if (!draft) {
        set({ defaultRR: rr });
        return;
      }
      set({
        defaultRR: rr,
        draft: applyDefaultRR(draft, rr, tickSize),
        previewError: null,
      });
    },

    setDraggingLine: (dragging: boolean) => set({ draggingLine: dragging }),
    setPreview: (preview) => set({ preview, previewLoading: false, previewError: null }),
    setPreviewLoading: (loading: boolean) => set({ previewLoading: loading }),
    setPreviewError: (error: string | null) => set({ previewError: error, previewLoading: false }),
    setPauseOnFill: (value: boolean) => set({ pauseOnFill: value }),
    requestPreview: () => set({ previewNonce: get().previewNonce + 1 }),
  };
}
