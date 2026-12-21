/** Zustand store for the active replay session and feed status. */

import { create } from "zustand";

import { apiErrorMessage, listSymbols } from "../api/client";
import type {
  Account,
  Order,
  Position,
  SessionState,
  StepResponse,
  SymbolInfo,
} from "../api/types";
import { marketSessionOf } from "../lib/format";

export interface SessionStoreState {
  symbols: SymbolInfo[];
  symbolsLoading: boolean;
  symbolsError: string | null;
  loadSymbols: () => Promise<void>;

  sessionId: string | null;
  symbol: string | null;
  baseTfS: number | null;
  viewTfS: number | null;
  viewTf: string | null;
  cursorTs: number | null;
  finished: boolean;
  marketSession: string | null;
  account: Account | null;
  positions: Position[];
  pendingOrders: Order[];

  loading: boolean;
  playing: boolean;
  speed: number;
  inFlight: boolean;
  error: string | null;
  bufferLength: number;
  historyLoading: boolean;
  hasMoreHistory: boolean;

  startSession: (session: SessionState, viewTf: string) => void;
  syncSession: (session: SessionState, viewTf?: string) => void;
  applyStep: (step: StepResponse) => void;
  resetFeed: () => void;
  setLoading: (loading: boolean) => void;
  setPlaying: (playing: boolean) => void;
  setSpeed: (speed: number) => void;
  setInFlight: (inFlight: boolean) => void;
  setError: (error: string | null) => void;
  setBufferLength: (length: number) => void;
  setHistoryLoading: (loading: boolean) => void;
  setHasMoreHistory: (hasMore: boolean) => void;
}

function sessionFields(
  session: SessionState,
  viewTf: string | null | undefined,
): Pick<
  SessionStoreState,
  | "sessionId"
  | "symbol"
  | "baseTfS"
  | "viewTfS"
  | "viewTf"
  | "cursorTs"
  | "finished"
  | "marketSession"
  | "account"
  | "positions"
  | "pendingOrders"
> {
  return {
    sessionId: session.session_id,
    symbol: session.symbol,
    baseTfS: session.base_tf_s,
    viewTfS: session.view_tf_s,
    viewTf: viewTf ?? null,
    cursorTs: session.cursor_ts,
    finished: session.finished,
    marketSession: session.market_session,
    account: session.account,
    positions: session.positions,
    pendingOrders: session.pending_orders,
  };
}

export const useSessionStore = create<SessionStoreState>((set, get) => ({
  symbols: [],
  symbolsLoading: false,
  symbolsError: null,
  loadSymbols: async () => {
    if (get().symbolsLoading) return;
    set({ symbolsLoading: true, symbolsError: null });
    try {
      const symbols = await listSymbols();
      set({ symbols, symbolsLoading: false });
    } catch (error) {
      set({ symbolsLoading: false, symbolsError: apiErrorMessage(error) });
    }
  },

  sessionId: null,
  symbol: null,
  baseTfS: null,
  viewTfS: null,
  viewTf: null,
  cursorTs: null,
  finished: false,
  marketSession: null,
  account: null,
  positions: [],
  pendingOrders: [],

  loading: false,
  playing: false,
  speed: 10,
  inFlight: false,
  error: null,
  bufferLength: 0,
  historyLoading: false,
  hasMoreHistory: false,

  startSession: (session, viewTf) => {
    set({
      ...sessionFields(session, viewTf),
      loading: true,
      playing: false,
      inFlight: false,
      error: null,
      bufferLength: 0,
      historyLoading: false,
      hasMoreHistory: false,
    });
  },

  syncSession: (session, viewTf) => {
    const current = get();
    set(sessionFields(session, viewTf ?? current.viewTf));
  },

  applyStep: (step) => {
    if (!get().sessionId) return;
    set({
      cursorTs: step.cursor_ts,
      finished: step.finished,
      marketSession: marketSessionOf(step.cursor_ts),
      account: step.account,
      positions: step.positions,
      pendingOrders: step.pending_orders,
      ...(step.finished ? { playing: false } : {}),
    });
  },

  resetFeed: () => {
    set({
      loading: true,
      playing: false,
      error: null,
      bufferLength: 0,
      historyLoading: false,
      hasMoreHistory: false,
    });
  },

  setLoading: (loading) => set({ loading }),
  setPlaying: (playing) => set({ playing }),
  setSpeed: (speed) => set({ speed }),
  setInFlight: (inFlight) => set({ inFlight }),
  setError: (error) => set({ error }),
  setBufferLength: (bufferLength) => set({ bufferLength }),
  setHistoryLoading: (historyLoading) => set({ historyLoading }),
  setHasMoreHistory: (hasMoreHistory) => set({ hasMoreHistory }),
}));
