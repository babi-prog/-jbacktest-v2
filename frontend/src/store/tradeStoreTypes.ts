/** Types and initial state for the client trading store. */

import type {
  Candle,
  OrderDraft,
  OrderType,
  PendingOrder,
  Position,
  PreviewResult,
  SessionState,
  Side,
  StepResponse,
  SymbolSpec,
} from "../api/types";
import type { StoreApi } from "zustand";

import type { DraftField } from "../lib/tradeDraft";
import type { Toast, ToastTone, TradeMarker } from "../lib/tradeEvents";
import {
  DEFAULT_RR,
  DEFAULT_RISK_PCT,
  DEFAULT_RR_KEY,
  RISK_PCT_KEY,
  readNumberPref,
} from "../lib/tradePrefs";

export type { DraftField } from "../lib/tradeDraft";
export type TradeLineField = "entry" | "sl" | "tp";
export type { Toast, ToastTone, TradeMarker } from "../lib/tradeEvents";

export interface TradeStoreState {
  draft: OrderDraft | null;
  preview: PreviewResult | null;
  previewLoading: boolean;
  previewError: string | null;
  previewNonce: number;
  positions: Position[];
  pendingOrders: PendingOrder[];
  markers: TradeMarker[];
  toasts: Toast[];
  riskPct: number;
  defaultRR: number;
  pauseOnFill: boolean;
  draggingLine: boolean;
  placing: boolean;
  lastPrice: number | null;
  toastSeq: number;

  createDraft: (side: Side, candles: readonly Candle[], spec: SymbolSpec | null) => void;
  discardDraft: () => void;
  setDraftSide: (side: Side, tickSize: number) => void;
  setDraftType: (type: OrderType, tickSize: number) => void;
  setDraftField: (field: DraftField, price: number, tickSize: number) => void;
  setRiskPct: (pct: number) => void;
  setDefaultRR: (rr: number, tickSize: number) => void;
  setDraggingLine: (dragging: boolean) => void;
  setPreview: (preview: PreviewResult | null) => void;
  setPreviewLoading: (loading: boolean) => void;
  setPreviewError: (error: string | null) => void;
  setPauseOnFill: (value: boolean) => void;
  requestPreview: () => void;
  syncBook: (positions: Position[], pendingOrders: PendingOrder[]) => void;
  previewPositionLine: (id: number, field: TradeLineField, price: number, tickSize: number) => void;
  commitPositionLine: (
    id: number,
    field: TradeLineField,
    price: number,
    previous: number | null,
    tickSize: number,
  ) => Promise<void>;
  previewOrderLine: (id: number, field: TradeLineField, price: number, tickSize: number) => void;
  commitOrderLine: (
    id: number,
    field: TradeLineField,
    price: number,
    previous: number | null,
    tickSize: number,
  ) => Promise<void>;
  processFrameEvents: (frame: StepResponse) => boolean;
  applyStepFrame: (frame: StepResponse) => void;
  setLastPrice: (price: number, tickSize: number) => void;
  placeDraft: () => Promise<void>;
  closePosition: (id: number) => Promise<void>;
  cancelOrder: (id: number) => Promise<void>;
  closeAllPositions: () => Promise<void>;
  addToast: (text: string, tone?: ToastTone) => void;
  dismissToast: (id: number) => void;
  resetForSession: () => void;
}

export type TradeSet = StoreApi<TradeStoreState>["setState"];
export type TradeGet = () => TradeStoreState;

export interface TradeHelpers {
  toast: (text: string, tone?: ToastTone) => void;
  addMarker: (marker: TradeMarker) => void;
  applyServerState: (state: SessionState) => void;
}

export const initialTradeState = {
  draft: null as OrderDraft | null,
  preview: null as PreviewResult | null,
  previewLoading: false,
  previewError: null as string | null,
  previewNonce: 0,
  positions: [] as Position[],
  pendingOrders: [] as PendingOrder[],
  markers: [] as TradeMarker[],
  toasts: [] as Toast[],
  riskPct: readNumberPref(RISK_PCT_KEY, DEFAULT_RISK_PCT),
  defaultRR: readNumberPref(DEFAULT_RR_KEY, DEFAULT_RR),
  pauseOnFill: true,
  draggingLine: false,
  placing: false,
  lastPrice: null as number | null,
  toastSeq: 0,
};
