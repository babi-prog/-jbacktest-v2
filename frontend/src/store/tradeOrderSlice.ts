/** Server-mutating order actions: place draft, close, cancel and close-all. */

import {
  apiErrorMessage,
  cancelOrder as apiCancelOrder,
  closePosition as apiClosePosition,
  placeOrder as apiPlaceOrder,
} from "../api/client";
import type { Fill, Trade } from "../api/types";
import { closeMarker, closeToast, fillMarker } from "../lib/tradeEvents";
import { buildOrderRequest } from "../lib/tradeDraft";
import { activeSessionId, tickNow } from "./tradeStoreHelpers";
import type { TradeGet, TradeHelpers, TradeSet, TradeStoreState } from "./tradeStoreTypes";

export type OrderActions = Pick<
  TradeStoreState,
  "placeDraft" | "closePosition" | "cancelOrder" | "closeAllPositions"
>;

function notifyFill(helpers: TradeHelpers, fill: Fill): void {
  helpers.addMarker(fillMarker(fill));
  helpers.toast(`Filled ${fill.side.toUpperCase()} ${fill.qty} @ ${fill.price}`, "info");
}

function notifyClose(helpers: TradeHelpers, trade: Trade): void {
  helpers.addMarker(closeMarker(trade));
  const info = closeToast(trade);
  helpers.toast(info.text, info.tone);
}

export function createOrderActions(
  set: TradeSet,
  get: TradeGet,
  helpers: TradeHelpers,
): OrderActions {
  return {
    placeDraft: async () => {
      const state = get();
      const draft = state.draft;
      const sid = activeSessionId();
      if (!draft || !sid || state.placing) return;
      set({ placing: true });
      try {
        const result = await apiPlaceOrder(sid, buildOrderRequest(draft, tickNow()));
        helpers.applyServerState(result.state);
        set({ draft: null, preview: null, previewLoading: false, previewError: null });
        if (result.fill) notifyFill(helpers, result.fill);
        else if (result.order) helpers.toast(`${result.order.type} order placed`, "info");
      } catch (error) {
        helpers.toast(apiErrorMessage(error), "error");
      } finally {
        set({ placing: false });
      }
    },

    closePosition: async (id: number) => {
      const sid = activeSessionId();
      if (!sid) return;
      try {
        const result = await apiClosePosition(sid, id);
        helpers.applyServerState(result.state);
        notifyClose(helpers, result.trade);
      } catch (error) {
        helpers.toast(apiErrorMessage(error), "error");
      }
    },

    cancelOrder: async (id: number) => {
      const sid = activeSessionId();
      if (!sid) return;
      try {
        const result = await apiCancelOrder(sid, id);
        helpers.applyServerState(result.state);
        helpers.toast("Order cancelled", "info");
      } catch (error) {
        helpers.toast(apiErrorMessage(error), "error");
      }
    },

    closeAllPositions: async () => {
      const ids = get().positions.map((item) => item.id);
      for (const id of ids) await get().closePosition(id);
    },
  };
}
