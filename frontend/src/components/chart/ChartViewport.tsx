/** Chart panel: canvas container plus lightweight loading/error overlays. */

import { useRef } from "react";
import type { RefObject } from "react";

import type { SymbolSpec } from "../../api/types";
import { useSessionStore } from "../../store/sessionStore";
import { useTradeBoxInteraction } from "./useTradeBoxInteraction";
import { useTradeOverlaySync } from "./useTradeOverlaySync";
import {
  useLightweightChart,
  type ChartController,
  type LogicalRangeLike,
} from "./useLightweightChart";

interface ChartViewportProps {
  controllerRef: RefObject<ChartController | null>;
  spec: SymbolSpec | null;
  onVisibleLogicalRangeChange: (range: LogicalRangeLike | null) => void;
}

export function ChartViewport({
  controllerRef,
  spec,
  onVisibleLogicalRangeChange,
}: ChartViewportProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  useLightweightChart(containerRef, controllerRef, {
    spec,
    onVisibleLogicalRangeChange,
  });
  useTradeOverlaySync(controllerRef, spec);
  useTradeBoxInteraction(containerRef, controllerRef, spec);

  const sessionId = useSessionStore((state) => state.sessionId);
  const loading = useSessionStore((state) => state.loading);
  const error = useSessionStore((state) => state.error);

  return (
    <div className="relative h-full min-h-0 w-full overflow-hidden bg-[#0b1120]">
      <div ref={containerRef} className="h-full w-full" />

      {!sessionId ? (
        <div className="pointer-events-none absolute inset-0 flex items-center justify-center px-6 text-center text-sm text-slate-500">
          Create a session to load candles and start replaying.
        </div>
      ) : null}

      {sessionId && loading ? (
        <div className="pointer-events-none absolute inset-0 flex items-center justify-center bg-slate-950/30">
          <span className="rounded-md border border-slate-700 bg-slate-900/95 px-3 py-1.5 text-xs text-slate-300 shadow">
            Loading candles…
          </span>
        </div>
      ) : null}

      {error ? (
        <div className="pointer-events-none absolute left-1/2 top-3 z-20 max-w-[90%] -translate-x-1/2 rounded-md border border-red-800 bg-red-950/95 px-3 py-1.5 text-xs text-red-200 shadow">
          {error}
        </div>
      ) : null}
    </div>
  );
}
