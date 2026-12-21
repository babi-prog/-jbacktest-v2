import { describe, expect, it, vi } from "vitest";
import type { SeriesAttachedParameter, Time } from "lightweight-charts";

import type { OrderDraft, PreviewResult, SymbolSpec } from "../../api/types";
import { buildTradeBoxModel, pickTradeLine, TRADE_COLORS } from "./tradeBoxModel";
import { TradeBoxPrimitive } from "./tradeBoxPrimitive";

const spec: SymbolSpec = {
  contract_size: 100,
  tick_size: 0.01,
  decimals: 2,
  lot_step: 0.01,
  min_lot: 0.01,
  max_lot: 100,
  spread: 0.3,
  leverage: 100,
};

interface FakeSeries {
  priceToCoordinate: (price: number) => number | null;
  coordinateToPrice: (y: number) => number | null;
}

function attachPrimitive(fake: FakeSeries): { primitive: TradeBoxPrimitive; requestUpdate: ReturnType<typeof vi.fn> } {
  const primitive = new TradeBoxPrimitive();
  const requestUpdate = vi.fn();
  primitive.attached({
    series: fake,
    requestUpdate,
  } as unknown as SeriesAttachedParameter<Time>);
  return { primitive, requestUpdate };
}

describe("trade box model and hit testing", () => {
  it("picks the nearest draggable line only within 6px", () => {
    const candidates = [
      { id: "a", y: 100 },
      { id: "b", y: 120 },
    ];
    expect(pickTradeLine(candidates, 103)).toEqual({ id: "a", y: 100 });
    expect(pickTradeLine(candidates, 106)).toEqual({ id: "a", y: 100 });
    expect(pickTradeLine(candidates, 106.01)).toBeNull();
    expect(pickTradeLine(candidates, 109)).toBeNull();
    expect(pickTradeLine(candidates, 114)).toEqual({ id: "b", y: 120 });
    expect(pickTradeLine([], 100)).toBeNull();
  });

  it("exposes wire line labels, colours and zones from the model", () => {
    const draft: OrderDraft = {
      side: "long",
      type: "market",
      entry: 2000,
      sl: 1990,
      tp: 2020,
      riskPct: 1,
    };
    const preview: PreviewResult = {
      qty: 0.5,
      risk_amount: 100,
      reward_amount: 200,
      rr: 2,
      margin: 1000,
      valid: true,
      reason: null,
    };
    const model = buildTradeBoxModel({
      draft,
      preview,
      positions: [],
      pendingOrders: [],
      balance: 10_000,
      spec,
    });
    const byId = new Map(model.lines.map((line) => [line.id, line]));
    expect(byId.get("draft:entry")?.label).toBe("0.50 lots");
    expect(byId.get("draft:entry")?.draggable).toBe(false);
    expect(byId.get("draft:entry")?.color).toBe(TRADE_COLORS.entry);
    expect(byId.get("draft:sl")?.label).toBe("SL -$100.00 (1.00%)");
    expect(byId.get("draft:sl")?.color).toBe(TRADE_COLORS.sl);
    expect(byId.get("draft:tp")?.label).toBe("TP +$200.00 (RR 2.0)");
    expect(byId.get("draft:tp")?.color).toBe(TRADE_COLORS.tp);
    expect(model.zones).toHaveLength(2);
  });

  it("marks pending order entry lines draggable and labels inferred type lines", () => {
    const model = buildTradeBoxModel({
      draft: null,
      preview: null,
      positions: [],
      pendingOrders: [
        {
          id: 4,
          side: "long",
          type: "limit",
          qty: 0.25,
          price: 1995,
          sl: 1990,
          tp: 2005,
          placed_ts: 1,
          risk_pct: 1,
        },
      ],
      balance: 10_000,
      spec,
    });
    const entry = model.lines.find((line) => line.id === "order:4:entry");
    expect(entry?.draggable).toBe(true);
    expect(model.lines.some((line) => line.id === "order:4:sl" && line.draggable)).toBe(true);
  });

  it("hit-tests primitive lines within 6px and recomputes coordinates live", () => {
    let scale = 1;
    const fake: FakeSeries = {
      priceToCoordinate: (price) => price * scale,
      coordinateToPrice: (y) => y / scale,
    };
    const { primitive, requestUpdate } = attachPrimitive(fake);
    primitive.setModel({
      lines: [
        { id: "draft:entry", price: 100, color: "#3b82f6", label: "1 lots", draggable: false, width: 2 },
        { id: "draft:sl", price: 90, color: "#ef4444", label: "SL", draggable: true, width: 2 },
        { id: "draft:tp", price: 110, color: "#22c55e", label: "TP", draggable: true, width: 2 },
      ],
      zones: [],
    });
    expect(requestUpdate).toHaveBeenCalled();

    const slHit = primitive.hitTest(0, 94);
    expect(slHit?.externalId).toBe("draft:sl");
    expect(slHit?.cursorStyle).toBe("ns-resize");
    expect(slHit?.distance).toBeCloseTo(4, 10);
    expect(primitive.hitTest(0, 113.5)?.externalId).toBe("draft:tp");
    expect(primitive.hitTest(0, 100)).toBeNull();
    expect(primitive.hitTest(0, 116)).not.toBeNull();
    expect(primitive.hitTest(0, 116.01)).toBeNull();

    // Rescale prices without re-setting model: hit-test must use live coordinates.
    scale = 2;
    expect(primitive.hitTest(0, 180)?.externalId).toBe("draft:sl");
    expect(primitive.hitTest(0, 94)).toBeNull();
  });

  it("returns null from hitTest before attachment or with an empty model", () => {
    const detached = new TradeBoxPrimitive();
    expect(detached.hitTest(0, 0)).toBeNull();
    const { primitive } = attachPrimitive({
      priceToCoordinate: (price) => price,
      coordinateToPrice: (y) => y,
    });
    expect(primitive.hitTest(0, 0)).toBeNull();
    expect(primitive.isAttached).toBe(true);
  });
});
