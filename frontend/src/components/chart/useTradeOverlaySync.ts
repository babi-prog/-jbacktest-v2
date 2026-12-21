/** Subscribes the chart's trade-box primitive and markers to store changes. */

import { useEffect } from "react";
import type { RefObject } from "react";

import type { SymbolSpec } from "../../api/types";
import { useSessionStore } from "../../store/sessionStore";
import { useTradeStore } from "../../store/tradeStore";
import { buildTradeBoxModel } from "./tradeBoxModel";
import type { ChartController } from "./useLightweightChart";

function balanceNow(): number | null {
  return useSessionStore.getState().account?.balance ?? null;
}

export function useTradeOverlaySync(
  controllerRef: RefObject<ChartController | null>,
  spec: SymbolSpec | null,
): void {
  useEffect(() => {
    let lastDraft = useTradeStore.getState().draft;
    let lastPreview = useTradeStore.getState().preview;
    let lastPositions = useTradeStore.getState().positions;
    let lastOrders = useTradeStore.getState().pendingOrders;
    let lastMarkers = useTradeStore.getState().markers;
    let lastBalance = balanceNow();
    let lastSpec = spec;

    const refreshModel = (): void => {
      const controller = controllerRef.current;
      if (!controller) return;
      const state = useTradeStore.getState();
      controller.setTradeBoxModel(
        buildTradeBoxModel({
          draft: state.draft,
          preview: state.preview,
          positions: state.positions,
          pendingOrders: state.pendingOrders,
          balance: balanceNow(),
          spec,
        }),
      );
    };

    const refreshModelIfChanged = (): void => {
      const state = useTradeStore.getState();
      const balance = balanceNow();
      if (
        state.draft === lastDraft &&
        state.preview === lastPreview &&
        state.positions === lastPositions &&
        state.pendingOrders === lastOrders &&
        balance === lastBalance &&
        spec === lastSpec
      ) {
        return;
      }
      lastDraft = state.draft;
      lastPreview = state.preview;
      lastPositions = state.positions;
      lastOrders = state.pendingOrders;
      lastBalance = balance;
      lastSpec = spec;
      refreshModel();
    };

    const refreshMarkersIfChanged = (): void => {
      const controller = controllerRef.current;
      const markers = useTradeStore.getState().markers;
      if (!controller || markers === lastMarkers) return;
      lastMarkers = markers;
      controller.setMarkers(markers);
    };

    const unsubscribeTrade = useTradeStore.subscribe(() => {
      refreshModelIfChanged();
      refreshMarkersIfChanged();
    });
    const unsubscribeSession = useSessionStore.subscribe((state, previous) => {
      if (
        state.account?.balance !== previous.account?.balance ||
        state.sessionId !== previous.sessionId
      ) {
        refreshModelIfChanged();
      }
    });

    refreshModel();
    refreshMarkersIfChanged();
    return () => {
      unsubscribeTrade();
      unsubscribeSession();
    };
  }, [controllerRef, spec]);
}
