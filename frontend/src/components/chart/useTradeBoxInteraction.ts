/**
 * Pointer-drag interaction for trade-box lines.
 *
 * The trade box is drawn by a Lightweight-Charts v5 series primitive, which
 * exposes `hitTest`, so no separate overlay canvas is needed. (If a future
 * chart version lacks primitive hit-testing, the documented fallback is a
 * transparent absolutely-positioned canvas above the chart, redrawn via
 * requestAnimationFrame only while a draft/position/order exists.)
 *
 * Pointer coordinates are converted to prices with the live price scale on
 * every move; chart scroll/scale are disabled during a drag and restored on
 * pointerup/cancel.
 */

import { useEffect, useRef } from "react";
import type { RefObject } from "react";

import type { SymbolSpec } from "../../api/types";
import { snapToTick } from "../../lib/priceMath";
import { useTradeStore } from "../../store/tradeStore";
import type { TradeLineField } from "../../store/tradeStore";
import type { ChartController } from "./useLightweightChart";

export interface ParsedTradeLine {
  kind: "draft" | "position" | "order";
  id: number;
  field: TradeLineField;
}

interface DragState extends ParsedTradeLine {
  pointerId: number;
  previous: number;
  moved: boolean;
}

export function parseTradeLineId(lineId: string): ParsedTradeLine | null {
  const parts = lineId.split(":");
  const field = parts[1];
  if (parts[0] === "draft") {
    if (field !== "entry" && field !== "sl" && field !== "tp") return null;
    return { kind: "draft", id: 0, field };
  }
  if ((parts[0] === "position" || parts[0] === "order") && parts.length === 3) {
    const id = Number(parts[1]);
    const lineField = parts[2];
    if (!Number.isInteger(id)) return null;
    if (lineField !== "entry" && lineField !== "sl" && lineField !== "tp") return null;
    if (parts[0] === "position" && lineField === "entry") return null;
    return { kind: parts[0], id, field: lineField };
  }
  return null;
}

function currentLineValue(target: ParsedTradeLine): number | null {
  const state = useTradeStore.getState();
  if (target.kind === "draft") {
    if (!state.draft) return null;
    if (target.field === "entry") return state.draft.entry;
    return target.field === "sl" ? state.draft.sl : state.draft.tp;
  }
  if (target.kind === "position") {
    const position = state.positions.find((item) => item.id === target.id);
    if (!position) return null;
    return target.field === "sl" ? position.sl : position.tp;
  }
  const order = state.pendingOrders.find((item) => item.id === target.id);
  if (!order) return null;
  if (target.field === "entry") return order.price;
  return target.field === "sl" ? order.sl : order.tp;
}

function applyDragToStore(target: ParsedTradeLine, price: number, tick: number): void {
  const store = useTradeStore.getState();
  const snapped = snapToTick(price, tick);
  if (target.kind === "draft") store.setDraftField(target.field, snapped, tick);
  else if (target.kind === "position") {
    store.previewPositionLine(target.id, target.field, snapped, tick);
  } else {
    store.previewOrderLine(target.id, target.field, snapped, tick);
  }
}

function commitDrag(target: DragState, tick: number): void {
  const store = useTradeStore.getState();
  if (target.kind === "draft") {
    store.requestPreview();
    return;
  }
  const value = currentLineValue(target);
  if (value === null) return;
  if (target.kind === "position") {
    void store.commitPositionLine(target.id, target.field, value, target.previous, tick);
  } else {
    void store.commitOrderLine(target.id, target.field, value, target.previous, tick);
  }
}

export function useTradeBoxInteraction(
  containerRef: RefObject<HTMLDivElement | null>,
  controllerRef: RefObject<ChartController | null>,
  spec: SymbolSpec | null,
): void {
  const tickRef = useRef(spec?.tick_size ?? 0.01);
  tickRef.current = spec?.tick_size ?? 0.01;

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;
    let drag: DragState | null = null;

    const hitAt = (clientX: number, clientY: number): ParsedTradeLine | null => {
      const rect = container.getBoundingClientRect();
      const lineId = controllerRef.current?.hitTestTradeLine(
        clientX - rect.left,
        clientY - rect.top,
      );
      return lineId ? parseTradeLineId(lineId) : null;
    };

    const priceAt = (clientY: number): number | null => {
      const rect = container.getBoundingClientRect();
      return controllerRef.current?.yToPrice(clientY - rect.top) ?? null;
    };

    const onPointerDown = (event: PointerEvent): void => {
      if (event.button !== 0) return;
      const target = hitAt(event.clientX, event.clientY);
      if (!target) return;
      const previous = currentLineValue(target);
      if (target.kind !== "draft" && previous === null) return;
      event.preventDefault();
      event.stopPropagation();
      drag = {
        ...target,
        pointerId: event.pointerId,
        previous: previous ?? 0,
        moved: false,
      };
      controllerRef.current?.setInteractionLocked(true);
      useTradeStore.getState().setDraggingLine(true);
      try {
        container.setPointerCapture(event.pointerId);
      } catch {
        // Pointer capture is best-effort; window listeners still track the drag.
      }
      container.style.cursor = "ns-resize";
    };

    const onPointerMove = (event: PointerEvent): void => {
      if (drag) {
        if (event.pointerId !== drag.pointerId) return;
        event.preventDefault();
        const price = priceAt(event.clientY);
        if (price === null) return;
        applyDragToStore(drag, price, tickRef.current);
        drag.moved = true;
        return;
      }
      if (!container.contains(event.target as Node | null)) return;
      container.style.cursor = hitAt(event.clientX, event.clientY) ? "ns-resize" : "";
    };

    const finishDrag = (event: PointerEvent): void => {
      if (!drag || event.pointerId !== drag.pointerId) return;
      const finished = drag;
      drag = null;
      controllerRef.current?.setInteractionLocked(false);
      container.style.cursor = "";
      try {
        container.releasePointerCapture(finished.pointerId);
      } catch {
        // Already released.
      }
      useTradeStore.getState().setDraggingLine(false);
      if (!finished.moved) return;
      commitDrag(finished, tickRef.current);
    };

    container.addEventListener("pointerdown", onPointerDown, true);
    window.addEventListener("pointermove", onPointerMove, true);
    window.addEventListener("pointerup", finishDrag);
    window.addEventListener("pointercancel", finishDrag);
    return () => {
      container.removeEventListener("pointerdown", onPointerDown, true);
      window.removeEventListener("pointermove", onPointerMove, true);
      window.removeEventListener("pointerup", finishDrag);
      window.removeEventListener("pointercancel", finishDrag);
      if (drag) {
        controllerRef.current?.setInteractionLocked(false);
        container.style.cursor = "";
        useTradeStore.getState().setDraggingLine(false);
      }
    };
  }, [containerRef, controllerRef]);
}
