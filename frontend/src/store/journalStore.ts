/** Zustand store for the trade journal. */

import { create } from "zustand";

import {
  getJournalEquity,
  getJournalStats,
  journalExportUrl,
  listJournalSessions,
  listJournalTrades,
  patchJournalTrade,
} from "../api/client";
import type {
  EquityPoint,
  JournalSession,
  JournalStats,
  JournalTrade,
  JournalTradePatch,
} from "../api/types";
import {
  appendEquityPoint,
  MAX_CLIENT_EQUITY_POINTS,
  PAGE_SIZE,
  setCachedPage,
} from "../lib/journalFormat";

export interface JournalPageCache {
  items: JournalTrade[];
  total: number;
}

export interface JournalStoreState {
  sessions: JournalSession[];
  viewSessionId: string | null;
  stats: JournalStats | null;
  statsLoading: boolean;
  trades: JournalTrade[];
  total: number;
  page: number;
  sort: "exit_ts" | "entry_ts" | "pnl_net";
  order: "asc" | "desc";
  tradesLoading: boolean;
  tradeCache: Map<number, JournalPageCache>;
  selectedTrade: JournalTrade | null;
  equity: EquityPoint[];
  closeVersion: number;

  loadSessions: () => Promise<void>;
  setViewSession: (sessionId: string | null) => void;
  loadStats: () => Promise<void>;
  loadTrades: (page?: number) => Promise<void>;
  setSort: (sort: "exit_ts" | "entry_ts" | "pnl_net", order: "asc" | "desc") => void;
  loadEquity: () => Promise<void>;
  selectTrade: (trade: JournalTrade | null) => void;
  updateTrade: (id: number, patch: JournalTradePatch) => Promise<void>;
  appendLivePoint: (t: number, equity: number) => void;
  bumpCloseVersion: () => void;
  reset: () => void;
}

export const useJournalStore = create<JournalStoreState>((set, get) => ({
  sessions: [],
  viewSessionId: null,
  stats: null,
  statsLoading: false,
  trades: [],
  total: 0,
  page: 0,
  sort: "exit_ts",
  order: "desc",
  tradesLoading: false,
  tradeCache: new Map(),
  selectedTrade: null,
  equity: [],
  closeVersion: 0,

  loadSessions: async () => {
    try {
      const sessions = await listJournalSessions();
      set({ sessions });
      const current = get().viewSessionId;
      const first = sessions[0];
      if (!current && first) {
        set({ viewSessionId: first.id });
      }
    } catch {
      // Ignore; UI keeps previous state.
    }
  },

  setViewSession: (sessionId) => {
    if (sessionId === get().viewSessionId) return;
    set({
      viewSessionId: sessionId,
      stats: null,
      trades: [],
      total: 0,
      page: 0,
      tradeCache: new Map(),
      selectedTrade: null,
      equity: [],
    });
  },

  loadStats: async () => {
    const sessionId = get().viewSessionId;
    set({ statsLoading: true });
    try {
      const stats = await getJournalStats({ sessionId: sessionId ?? undefined });
      set({ stats, statsLoading: false });
    } catch {
      set({ statsLoading: false });
    }
  },

  setSort: (sort, order) => {
    set({ sort, order, page: 0, tradeCache: new Map() });
    void get().loadTrades(0);
  },

  loadTrades: async (page) => {
    const state = get();
    const targetPage = page ?? state.page;
    const cached = state.tradeCache.get(targetPage);
    if (cached) {
      set({ trades: cached.items, total: cached.total, page: targetPage });
      return;
    }
    set({ tradesLoading: true });
    const sessionId = state.viewSessionId;
    try {
      const result = await listJournalTrades({
        sessionId: sessionId ?? undefined,
        limit: PAGE_SIZE,
        offset: targetPage * PAGE_SIZE,
        sort: state.sort,
        order: state.order,
      });
      const nextCache = setCachedPage(state.tradeCache, targetPage, {
        items: result.items,
        total: result.total,
      });
      set({
        trades: result.items,
        total: result.total,
        page: targetPage,
        tradeCache: nextCache,
        tradesLoading: false,
      });
    } catch {
      set({ tradesLoading: false });
    }
  },

  loadEquity: async () => {
    const sessionId = get().viewSessionId;
    try {
      const result = await getJournalEquity({
        sessionId: sessionId ?? undefined,
        maxPoints: 1500,
      });
      set({ equity: result.points });
    } catch {
      // Keep previous points.
    }
  },

  selectTrade: (trade) => set({ selectedTrade: trade }),

  updateTrade: async (id, patch) => {
    try {
      const updated = await patchJournalTrade(id, patch);
      set((state) => ({
        trades: state.trades.map((item) =>
          item.id === id ? updated : item,
        ),
        selectedTrade:
          state.selectedTrade?.id === id ? updated : state.selectedTrade,
        tradeCache: new Map(
          Array.from(state.tradeCache.entries()).map(([page, cached]) => [
            page,
            {
              ...cached,
              items: cached.items.map((item) =>
                item.id === id ? updated : item,
              ),
            },
          ]),
        ),
      }));
    } catch {
      // Ignore; UI shows previous value.
    }
  },

  appendLivePoint: (t, equity) => {
    const state = get();
    const last = state.equity[state.equity.length - 1];
    if (last && last.t === t) {
      const replaced = [...state.equity];
      replaced[replaced.length - 1] = {
        ...last,
        equity,
        balance: equity,
      };
      set({ equity: replaced });
      return;
    }
    // Compute dd_pct from running peak.
    let peak = state.equity.reduce(
      (max, point) => Math.max(max, point.equity),
      -Infinity,
    );
    if (!Number.isFinite(peak) || peak < equity) peak = equity;
    if (state.equity.length === 0) peak = equity;
    const ddPct = peak > 0 ? ((peak - equity) / peak) * 100 : 0;
    const point: EquityPoint = { t, equity, balance: equity, dd_pct: ddPct };
    const next = appendEquityPoint(state.equity, point, MAX_CLIENT_EQUITY_POINTS);
    set({ equity: next });
  },

  bumpCloseVersion: () => set((state) => ({ closeVersion: state.closeVersion + 1 })),

  reset: () =>
    set({
      sessions: [],
      viewSessionId: null,
      stats: null,
      statsLoading: false,
      trades: [],
      total: 0,
      page: 0,
      tradeCache: new Map(),
      selectedTrade: null,
      equity: [],
      closeVersion: 0,
    }),
}));

export { journalExportUrl };
export { PAGE_SIZE };
