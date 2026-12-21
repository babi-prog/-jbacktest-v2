/** Optimistic SL/TP/entry drag edits for open positions and pending orders. */

import {
  apiErrorMessage,
  modifyOrder as apiModifyOrder,
  modifyPosition as apiModifyPosition,
} from "../api/client";
import type {
  OrderPatch,
  PendingOrder,
  Position,
  PositionPatch,
} from "../api/types";
import { clampEntryPrice, clampSlPrice, clampTpPrice, snapToTick } from "../lib/priceMath";
import { activeSessionId } from "./tradeStoreHelpers";
import type {
  TradeGet,
  TradeHelpers,
  TradeLineField,
  TradeSet,
  TradeStoreState,
} from "./tradeStoreTypes";

export type LineActions = Pick<
  TradeStoreState,
  | "previewPositionLine"
  | "commitPositionLine"
  | "previewOrderLine"
  | "commitOrderLine"
>;

type LineKind = "position" | "order";

function clampPositionValue(
  target: Position,
  field: TradeLineField,
  value: number,
  tick: number,
): number {
  const snapped = snapToTick(value, tick);
  if (field === "sl") {
    return snapToTick(clampSlPrice(target.side, target.entry_price, snapped, tick), tick);
  }
  return snapToTick(clampTpPrice(target.side, target.entry_price, snapped, tick), tick);
}

function clampOrderEntry(target: PendingOrder, price: number, tick: number): number {
  let value = price;
  if (target.sl !== null) {
    value = target.side === "long"
      ? Math.max(value, target.sl + tick)
      : Math.min(value, target.sl - tick);
  }
  if (target.tp !== null) {
    value = target.side === "long"
      ? Math.min(value, target.tp - tick)
      : Math.max(value, target.tp + tick);
  }
  return snapToTick(value, tick);
}

function clampOrderValue(
  target: PendingOrder,
  field: TradeLineField,
  value: number,
  tick: number,
): number {
  const snapped = snapToTick(value, tick);
  const entry = target.price ?? snapped;
  if (field === "sl") {
    return snapToTick(clampSlPrice(target.side, entry, snapped, tick), tick);
  }
  if (field === "tp") {
    return snapToTick(clampTpPrice(target.side, entry, snapped, tick), tick);
  }
  if (target.sl !== null && target.tp !== null) {
    return snapToTick(clampEntryPrice(target.side, snapped, target.sl, target.tp, tick), tick);
  }
  return clampOrderEntry(target, snapped, tick);
}

function orderKey(field: TradeLineField): "price" | "sl" | "tp" {
  return field === "entry" ? "price" : field;
}

interface LineCommit {
  kind: LineKind;
  id: number;
  field: TradeLineField;
  price: number;
  previous: number | null;
  tickSize: number;
}

function lineValueForCommit(
  get: TradeGet,
  kind: LineKind,
  id: number,
  field: TradeLineField,
  previous: number | null,
): number | null {
  if (kind === "position") {
    const target = get().positions.find((item) => item.id === id);
    return target?.[field === "sl" ? "sl" : "tp"] ?? previous;
  }
  const target = get().pendingOrders.find((item) => item.id === id);
  return target?.[orderKey(field)] ?? previous;
}

function rollbackLine(
  set: TradeSet,
  get: TradeGet,
  kind: LineKind,
  id: number,
  field: TradeLineField,
  previous: number | null,
): void {
  if (kind === "position") {
    const key = field === "sl" ? "sl" : "tp";
    set({
      positions: get().positions.map((item) =>
        item.id === id ? { ...item, [key]: previous } : item,
      ),
    });
    return;
  }
  const key = orderKey(field);
  set({
    pendingOrders: get().pendingOrders.map((item) =>
      item.id === id ? { ...item, [key]: previous } : item,
    ),
  });
}

export function createLineActions(
  set: TradeSet,
  get: TradeGet,
  helpers: TradeHelpers,
): LineActions {
  async function patchLine(
    fetchPatch: (sid: string) => Promise<void>,
    rollback: () => void,
  ): Promise<void> {
    const sid = activeSessionId();
    if (!sid) return;
    try {
      await fetchPatch(sid);
    } catch (error) {
      rollback();
      helpers.toast(apiErrorMessage(error), "error");
    }
  }

  async function commitLine(commit: LineCommit): Promise<void> {
    const sid = activeSessionId();
    const { kind, id, field, price, previous, tickSize } = commit;
    if (!sid || (kind === "position" && field === "entry")) return;
    if (kind === "position") get().previewPositionLine(id, field, price, tickSize);
    else get().previewOrderLine(id, field, price, tickSize);
    const value = lineValueForCommit(get, kind, id, field, previous);
    if (value === null) return;
    if (kind === "position") {
      const body: PositionPatch = field === "sl" ? { sl: value } : { tp: value };
      await patchLine(
        async (active) => {
          const result = await apiModifyPosition(active, id, body);
          helpers.applyServerState(result.state);
        },
        () => rollbackLine(set, get, kind, id, field, previous),
      );
      return;
    }
    const body: OrderPatch = { [orderKey(field)]: value };
    await patchLine(
      async (active) => {
        const result = await apiModifyOrder(active, id, body);
        helpers.applyServerState(result.state);
      },
      () => rollbackLine(set, get, kind, id, field, previous),
    );
  }

  return {
    previewPositionLine: (id, field, price, tickSize) => {
      if (field === "entry" || !Number.isFinite(price)) return;
      const positions = get().positions;
      const target = positions.find((item) => item.id === id);
      if (!target) return;
      const value = clampPositionValue(target, field, price, tickSize);
      set({
        positions: positions.map((item) =>
          item.id === id ? { ...item, [field]: value } : item,
        ),
      });
    },

    commitPositionLine: (id, field, price, previous, tickSize) =>
      commitLine({ kind: "position", id, field, price, previous, tickSize }),

    previewOrderLine: (id, field, price, tickSize) => {
      if (!Number.isFinite(price)) return;
      const orders = get().pendingOrders;
      const target = orders.find((item) => item.id === id);
      if (!target) return;
      const value = clampOrderValue(target, field, price, tickSize);
      const key = orderKey(field);
      set({
        pendingOrders: orders.map((item) =>
          item.id === id ? { ...item, [key]: value } : item,
        ),
      });
    },

    commitOrderLine: (id, field, price, previous, tickSize) =>
      commitLine({ kind: "order", id, field, price, previous, tickSize }),
  };
}
