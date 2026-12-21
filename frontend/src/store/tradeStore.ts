/** Client trading state: draft order, server preview, books, markers and toasts. */

import { create } from "zustand";

import { createBookActions } from "./tradeBookSlice";
import { createDraftActions } from "./tradeDraftSlice";
import { createLineActions } from "./tradeLineSlice";
import { createOrderActions } from "./tradeOrderSlice";
import { createTradeHelpers } from "./tradeStoreHelpers";
import { initialTradeState, type TradeStoreState } from "./tradeStoreTypes";

export type {
  DraftField,
  Toast,
  ToastTone,
  TradeLineField,
  TradeMarker,
  TradeStoreState,
} from "./tradeStoreTypes";
export { initialTradeState } from "./tradeStoreTypes";

export const useTradeStore = create<TradeStoreState>((set, get) => {
  const helpers = createTradeHelpers(set, get);
  return {
    ...initialTradeState,
    ...createDraftActions(set, get),
    ...createBookActions(set, get, helpers),
    ...createLineActions(set, get, helpers),
    ...createOrderActions(set, get, helpers),
  };
});
