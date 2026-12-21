import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type {
  Account,
  Candle,
  EngineEvent,
  Position,
  StepResponse,
  SymbolInfo,
} from "../api/types";
import { buildDraft } from "../lib/tradeDraft";
import { useSessionStore } from "./sessionStore";
import { useTradeStore } from "./tradeStore";

const spec = {
  contract_size: 100, tick_size: 0.01, decimals: 2, lot_step: 0.01,
  min_lot: 0.01, max_lot: 100, spread: 0.3, leverage: 100,
};
const symbolInfo: SymbolInfo = {
  symbol: "XAUUSD", timeframe_s: 60, rows: 10, first_ts: 1, last_ts: 10, spec,
};
const account: Account = {
  balance: 10_000, equity: 10_000, floating_pnl: 0, realized_pnl: 0,
  used_margin: 0, free_margin: 10_000, margin_level: null,
};
const candles: Candle[] = [
  { t: 1, o: 2000, h: 2004, l: 1998, c: 2002, v: 1 },
  { t: 2, o: 2002, h: 2006, l: 2001, c: 2004, v: 1 },
  { t: 3, o: 2004, h: 2005, l: 2002, c: 2004, v: 1 },
];
const position: Position = {
  id: 7, side: "long", qty: 0.5, entry_price: 2000, entry_ts: 1, sl: 1998,
  tp: 2005, commission_paid: 0, risk_amount: 100, mae: 0, mfe: 0, margin: 1000,
};

function memoryStorage() {
  const data = new Map<string, string>();
  return {
    data,
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => { data.set(key, value); },
    removeItem: (key: string) => { data.delete(key); },
    clear: () => { data.clear(); },
    key: (index: number) => Array.from(data.keys())[index] ?? null,
    get length() { return data.size; },
  };
}

function makeFrame(overrides: Partial<StepResponse> = {}): StepResponse {
  return {
    cursor_ts: 3,
    advanced: 1,
    finished: false,
    candle: null,
    new_closed: [],
    truncated: false,
    events: [],
    account,
    positions: [],
    pending_orders: [],
    partial: false,
    ...overrides,
  };
}

function resetStores(): void {
  useSessionStore.setState({
    sessionId: "sess-1",
    symbol: "XAUUSD",
    symbols: [symbolInfo],
    baseTfS: 60,
    viewTf: "1m",
    account,
    positions: [],
    pendingOrders: [],
    playing: false,
    loading: false,
    finished: false,
  });
  const store = useTradeStore.getState();
  store.resetForSession();
  useTradeStore.setState({
    riskPct: 1,
    defaultRR: 2,
    pauseOnFill: true,
    previewNonce: 0,
    lastPrice: null,
  });
}

describe("trade store draft behaviour", () => {
  let storage: ReturnType<typeof memoryStorage>;

  beforeEach(() => {
    resetStores();
    storage = memoryStorage();
    vi.stubGlobal("localStorage", storage);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("creates a draft at current price with ATR SL and 2R TP", () => {
    useTradeStore.getState().createDraft("long", candles, spec);
    const draft = useTradeStore.getState().draft;
    expect(draft).not.toBeNull();
    expect(draft?.side).toBe("long");
    expect(draft?.type).toBe("market");
    expect(draft?.entry).toBe(2004);
    expect(draft?.sl).toBe(1999.33);
    expect(draft?.tp).toBe(2013.34);
    expect(draft?.riskPct).toBe(1);
    expect(useTradeStore.getState().previewNonce).toBe(1);
  });

  it("falls back to 0.2% SL distance when ATR is unavailable", () => {
    const draft = buildDraft("long", [candles[0]!], spec, 1, 2);
    expect(draft?.entry).toBe(2002);
    expect(draft?.sl).toBe(1998);
    expect(draft?.tp).toBe(2010);
  });

  it("mirrors side, infers pending type and prevents SL/TP crossing entry", () => {
    const store = useTradeStore.getState();
    store.createDraft("long", candles, spec);
    store.setDraftField("entry", 2010, 0.01);
    expect(useTradeStore.getState().draft?.type).toBe("stop");
    expect(useTradeStore.getState().draft?.entry).toBe(2010);
    useTradeStore.getState().setDraftSide("short", 0.01);
    const shortDraft = useTradeStore.getState().draft;
    expect(shortDraft?.side).toBe("short");
    expect(shortDraft?.sl).toBeGreaterThan(shortDraft?.entry ?? 0);
    expect(shortDraft?.tp).toBeLessThan(shortDraft?.entry ?? 0);
    useTradeStore.getState().setDraftField("sl", 1, 0.01);
    const slDraft = useTradeStore.getState().draft;
    expect(slDraft?.sl).toBeGreaterThan(slDraft?.entry ?? 0);
    useTradeStore.getState().setDraftField("tp", 99999, 0.01);
    const tpDraft = useTradeStore.getState().draft;
    expect(tpDraft?.tp).toBeLessThan(tpDraft?.entry ?? 0);
    useTradeStore.getState().setDraftType("market", 0.01);
    expect(useTradeStore.getState().draft?.type).toBe("market");
    expect(useTradeStore.getState().draft?.entry).toBe(2004);
  });

  it("persists only risk % and default RR preferences", () => {
    useTradeStore.getState().createDraft("long", candles, spec);
    useTradeStore.getState().setRiskPct(2.5);
    expect(useTradeStore.getState().draft?.riskPct).toBe(2.5);
    expect(Array.from(storage.data.keys())).toEqual(["jb.riskPct"]);
    expect(storage.data.get("jb.riskPct")).toBe("2.5");
    useTradeStore.getState().setDefaultRR(3, 0.01);
    expect(useTradeStore.getState().defaultRR).toBe(3);
    const draft = useTradeStore.getState().draft;
    const risk = Math.abs((draft?.entry ?? 0) - (draft?.sl ?? 0));
    const reward = Math.abs((draft?.tp ?? 0) - (draft?.entry ?? 0));
    expect(reward).toBeCloseTo(risk * 3, 1);
    expect(Array.from(storage.data.keys()).sort()).toEqual(["jb.defaultRR", "jb.riskPct"]);
  });

  it("rolls back optimistic position SL edits when the PATCH fails", async () => {
    useTradeStore.setState({ positions: [position] });
    const fetchMock = vi.fn(async () => ({
      ok: false,
      status: 400,
      statusText: "Bad Request",
      json: async () => ({ detail: "invalid_sl", code: "invalid_sl" }),
    }));
    vi.stubGlobal("fetch", fetchMock);
    await useTradeStore
      .getState()
      .commitPositionLine(7, "sl", 1995, 1998, 0.01);
    expect(useTradeStore.getState().positions[0]?.sl).toBe(1998);
    const toasts = useTradeStore.getState().toasts;
    const last = toasts[toasts.length - 1];
    expect(last?.text).toBe("invalid_sl");
    expect(last?.tone).toBe("error");
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("applies PATCH success state to positions and pending orders", async () => {
    useTradeStore.setState({ positions: [position] });
    const updated = { ...position, sl: 1995 };
    const state = {
      session_id: "sess-1",
      symbol: "XAUUSD",
      base_tf_s: 60,
      view_tf_s: 60,
      cursor_ts: 3,
      finished: false,
      market_session: "asia",
      account,
      positions: [updated],
      pending_orders: [],
    };
    const fetchMock = vi.fn(async () => ({
      ok: true,
      status: 200,
      json: async () => ({ position: updated, state }),
    }));
    vi.stubGlobal("fetch", fetchMock);
    await useTradeStore.getState().commitPositionLine(7, "sl", 1995, 1998, 0.01);
    expect(useTradeStore.getState().positions[0]?.sl).toBe(1995);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});

describe("trade store events and frame state", () => {
  beforeEach(() => {
    resetStores();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  const closeEvent = (reason: string, pnl: number): EngineEvent => ({
    type: "close",
    ts: 10,
    payload: {
      trade_id: 1,
      side: "long",
      qty: 0.5,
      entry_price: 2000,
      exit_price: 2020,
      exit_reason: reason,
      pnl_net: pnl,
      r_multiple: 2,
    },
  });

  it("turns TP/SL/stop-out events into toasts, markers and pause flags", () => {
    const tpFrame = makeFrame({ events: [closeEvent("tp", 312)] });
    expect(useTradeStore.getState().processFrameEvents(tpFrame)).toBe(true);
    let state = useTradeStore.getState();
    expect(state.toasts[state.toasts.length - 1]?.text).toBe("TP hit +$312");
    expect(state.markers.some((marker) => marker.kind === "exit" && marker.pnl === 312)).toBe(true);

    useTradeStore.getState().processFrameEvents(makeFrame({ events: [closeEvent("sl", -100)] }));
    state = useTradeStore.getState();
    expect(state.toasts[state.toasts.length - 1]?.text).toBe("SL hit -$100");

    useTradeStore
      .getState()
      .processFrameEvents(makeFrame({ events: [{ type: "stop_out", ts: 11, payload: { equity: 50 } }] }));
    state = useTradeStore.getState();
    expect(state.toasts[state.toasts.length - 1]?.text).toBe("Stop-out");

    useTradeStore.setState({ pauseOnFill: false });
    expect(
      useTradeStore.getState().processFrameEvents(makeFrame({ events: [closeEvent("tp", 312)] })),
    ).toBe(false);
  });

  it("adds a marker and toast for fill events", () => {
    const fill: EngineEvent = {
      type: "fill",
      ts: 5,
      payload: { order_id: 1, position_id: 3, side: "long", qty: 0.25, price: 2001.5, kind: "open" },
    };
    expect(useTradeStore.getState().processFrameEvents(makeFrame({ events: [fill] }))).toBe(true);
    const state = useTradeStore.getState();
    expect(state.markers.some((marker) => marker.kind === "entry" && marker.id.includes("3"))).toBe(true);
    expect(state.toasts[state.toasts.length - 1]?.text).toContain("Filled LONG 0.25");
  });

  it("applies step frame book state and trails market draft entries", () => {
    useTradeStore.getState().createDraft("long", candles, spec);
    const before = useTradeStore.getState().draft;
    const nextCandle: Candle = { t: 4, o: 2004, h: 2012, l: 2004, c: 2011, v: 1 };
    useTradeStore.getState().applyStepFrame(
      makeFrame({ candle: nextCandle, positions: [position], cursor_ts: 4 }),
    );
    const state = useTradeStore.getState();
    expect(state.positions).toEqual([position]);
    expect(state.lastPrice).toBe(2011);
    expect(state.draft?.entry).toBe(2011);
    expect(state.draft?.sl).toBeCloseTo((before?.sl ?? 0) + 7, 2);
    expect(state.draft?.tp).toBeCloseTo((before?.tp ?? 0) + 7, 2);
  });
});
