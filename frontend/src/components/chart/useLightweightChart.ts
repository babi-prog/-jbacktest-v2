/** Creates and owns the Lightweight-Charts v5 chart for a container element. */

import { useEffect, useRef } from "react";
import type { RefObject } from "react";
import { CandlestickSeries, createChart, createSeriesMarkers } from "lightweight-charts";
import type {
  CandlestickData,
  IChartApi,
  ISeriesApi,
  ISeriesMarkersPluginApi,
  Time,
  UTCTimestamp,
} from "lightweight-charts";

import type { Candle, SymbolSpec } from "../../api/types";
import type { TradeMarker } from "../../lib/tradeEvents";
import { buildChartOptions, buildSeriesOptions } from "./chartTheme";
import { markerPluginOptions, toSeriesMarkers } from "./markersLayer";
import type { TradeBoxModel } from "./tradeBoxModel";
import { TradeBoxPrimitive } from "./tradeBoxPrimitive";

export interface LogicalRangeLike {
  from: number;
  to: number;
}

export interface ChartController {
  setData: (candles: readonly Candle[]) => void;
  update: (candle: Candle) => void;
  getVisibleLogicalRange: () => LogicalRangeLike | null;
  setVisibleLogicalRange: (range: LogicalRangeLike) => void;
  showLatest: (totalBars: number, visibleBars?: number) => void;
  fitContent: () => void;
  setTradeBoxModel: (model: TradeBoxModel) => void;
  setMarkers: (markers: readonly TradeMarker[]) => void;
  setInteractionLocked: (locked: boolean) => void;
  priceToY: (price: number) => number | null;
  yToPrice: (y: number) => number | null;
  hitTestTradeLine: (x: number, y: number) => string | null;
}

export interface UseLightweightChartOptions {
  spec: SymbolSpec | null;
  onVisibleLogicalRangeChange?: (range: LogicalRangeLike | null) => void;
}

interface ChartHandles {
  chart: IChartApi;
  series: ISeriesApi<"Candlestick">;
  primitive: TradeBoxPrimitive;
}

function toSeriesCandle(candle: Candle): CandlestickData<UTCTimestamp> {
  return {
    time: candle.t as UTCTimestamp,
    open: candle.o,
    high: candle.h,
    low: candle.l,
    close: candle.c,
  };
}

function applySpecOptions(
  series: ISeriesApi<"Candlestick"> | null,
  spec: SymbolSpec | null,
): void {
  if (!series) return;
  series.applyOptions(buildSeriesOptions(spec));
}

function buildController(
  chart: IChartApi,
  series: ISeriesApi<"Candlestick">,
  primitive: TradeBoxPrimitive,
  markers: ISeriesMarkersPluginApi<Time>,
): ChartController {
  return {
    setData: (candles) => series.setData(candles.map(toSeriesCandle)),
    update: (candle) => series.update(toSeriesCandle(candle)),
    getVisibleLogicalRange: () => {
      const range = chart.timeScale().getVisibleLogicalRange();
      return range ? { from: range.from, to: range.to } : null;
    },
    setVisibleLogicalRange: (range) => {
      chart.timeScale().setVisibleLogicalRange({ from: range.from, to: range.to });
    },
    showLatest: (totalBars, visibleBars = 120) => {
      if (totalBars <= 0) return;
      const from = totalBars - visibleBars;
      chart.timeScale().setVisibleLogicalRange({ from, to: from + visibleBars + 6 });
    },
    fitContent: () => chart.timeScale().fitContent(),
    setTradeBoxModel: (model) => primitive.setModel(model),
    setMarkers: (items) => markers.setMarkers(toSeriesMarkers(items)),
    setInteractionLocked: (locked) => {
      chart.applyOptions({ handleScroll: !locked, handleScale: !locked });
    },
    priceToY: (price) => {
      const coordinate = series.priceToCoordinate(price);
      return coordinate === null ? null : Number(coordinate);
    },
    yToPrice: (y) => {
      const price = series.coordinateToPrice(y);
      return price === null ? null : Number(price);
    },
    hitTestTradeLine: (x, y) => primitive.hitTest(x, y)?.externalId ?? null,
  };
}

export function useLightweightChart(
  containerRef: RefObject<HTMLDivElement | null>,
  controllerRef: RefObject<ChartController | null>,
  options: UseLightweightChartOptions,
): void {
  const optionsRef = useRef(options);
  optionsRef.current = options;
  const handlesRef = useRef<ChartHandles | null>(null);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;
    const chart = createChart(container, {
      ...buildChartOptions(),
      width: container.clientWidth,
      height: container.clientHeight,
    });
    const series = chart.addSeries(
      CandlestickSeries,
      buildSeriesOptions(optionsRef.current.spec),
    );
    const primitive = new TradeBoxPrimitive();
    series.attachPrimitive(primitive);
    const markers = createSeriesMarkers(series, [], markerPluginOptions());
    handlesRef.current = { chart, series, primitive };

    const handleRangeChange = (range: LogicalRangeLike | null): void => {
      optionsRef.current.onVisibleLogicalRangeChange?.(range);
    };
    chart.timeScale().subscribeVisibleLogicalRangeChange(handleRangeChange);

    const controller = buildController(chart, series, primitive, markers);
    controllerRef.current = controller;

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
      chart.timeScale().unsubscribeVisibleLogicalRangeChange(handleRangeChange);
      if (controllerRef.current === controller) controllerRef.current = null;
      handlesRef.current = null;
      series.detachPrimitive(primitive);
      markers.detach();
      chart.remove();
    };
    // Chart lifetime is tied to the container mount, not callback identity.
  }, [containerRef, controllerRef]);

  useEffect(() => {
    applySpecOptions(handlesRef.current?.series ?? null, options.spec);
  }, [options.spec]);
}
