/** Lightweight-Charts equity curve with drawdown area. */

import { useEffect, useRef } from "react";

import { AreaSeries, createChart, LineSeries } from "lightweight-charts";
import type { UTCTimestamp } from "lightweight-charts";

import { useJournalStore } from "../../store/journalStore";
import { buildChartOptions } from "../chart/chartTheme";

interface Handles {
  chart: ReturnType<typeof createChart>;
  equitySeries: ReturnType<ReturnType<typeof createChart>["addSeries"]>;
  drawdownSeries: ReturnType<ReturnType<typeof createChart>["addSeries"]>;
}

export function EquityCurve() {
  const equity = useJournalStore((state) => state.equity);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const handlesRef = useRef<Handles | null>(null);
  const previousLengthRef = useRef(0);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;
    const chart = createChart(container, {
      ...buildChartOptions(),
      width: container.clientWidth,
      height: container.clientHeight,
    });
    const equitySeries = chart.addSeries(LineSeries, {
      color: "#38bdf8",
      lineWidth: 2,
      priceFormat: { type: "price", precision: 2, minMove: 0.01 },
    });
    const drawdownSeries = chart.addSeries(AreaSeries, {
      lineColor: "#ef4444",
      topColor: "rgba(239, 68, 68, 0.35)",
      bottomColor: "rgba(239, 68, 68, 0.04)",
      priceScaleId: "dd",
      priceFormat: { type: "percent", precision: 1 },
    });
    chart.priceScale("dd").applyOptions({
      scaleMargins: { top: 0.72, bottom: 0 },
      visible: false,
    });
    handlesRef.current = { chart, equitySeries, drawdownSeries };

    const resize = (): void => {
      const width = Math.floor(container.clientWidth);
      const height = Math.floor(container.clientHeight);
      if (width > 0 && height > 0) chart.resize(width, height);
    };
    const resizeObserver = new ResizeObserver(resize);
    resizeObserver.observe(container);
    resize();

    return () => {
      resizeObserver.disconnect();
      chart.remove();
      handlesRef.current = null;
      previousLengthRef.current = 0;
    };
  }, []);

  useEffect(() => {
    const handles = handlesRef.current;
    if (!handles || equity.length === 0) return;
    const last = equity[equity.length - 1];
    if (
      previousLengthRef.current > 0 &&
      equity.length === previousLengthRef.current + 1 &&
      last
    ) {
      handles.equitySeries.update({
        time: last.t as UTCTimestamp,
        value: last.equity,
      });
      handles.drawdownSeries.update({
        time: last.t as UTCTimestamp,
        value: last.dd_pct,
      });
    } else {
      handles.equitySeries.setData(
        equity.map((point) => ({
          time: point.t as UTCTimestamp,
          value: point.equity,
        })),
      );
      handles.drawdownSeries.setData(
        equity.map((point) => ({
          time: point.t as UTCTimestamp,
          value: point.dd_pct,
        })),
      );
    }
    previousLengthRef.current = equity.length;
  }, [equity]);

  return (
    <div className="relative h-full min-h-0 w-full overflow-hidden rounded border border-slate-800 bg-[#0b1120]">
      <div ref={containerRef} className="h-full w-full" />
      {equity.length === 0 ? (
        <div className="pointer-events-none absolute inset-0 flex items-center justify-center text-xs text-slate-500">
          No equity data yet.
        </div>
      ) : null}
    </div>
  );
}
