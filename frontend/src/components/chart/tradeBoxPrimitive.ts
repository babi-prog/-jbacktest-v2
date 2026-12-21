/**
 * Lightweight-Charts v5 series primitive that draws the interactive trade box.
 *
 * Pixel coordinates are always re-derived from the attached series' live price
 * scale during draw/hitTest. Nothing here caches screen coordinates, so pan,
 * zoom, rescale and streaming updates stay pixel-accurate.
 *
 * v5.4 exposes `attachPrimitive`, `priceAxisViews` and `hitTest` (see
 * ISeriesPrimitiveBase). Should that capability ever be missing,
 * `useTradeBoxInteraction` documents the transparent overlay-canvas fallback
 * (rAF redraw only while a draft/position/order exists).
 */

import type {
  IPrimitivePaneRenderer,
  IPrimitivePaneView,
  ISeriesApi,
  ISeriesPrimitive,
  ISeriesPrimitiveAxisView,
  PrimitiveHoveredItem,
  SeriesAttachedParameter,
  Time,
} from "lightweight-charts";

import {
  EMPTY_TRADE_BOX_MODEL,
  pickTradeLine,
  type HitTestCandidate,
  type TradeBoxLine,
  type TradeBoxModel,
} from "./tradeBoxModel";

const HIT_TOLERANCE_PX = 6;

type PriceSeries = Pick<ISeriesApi<"Candlestick">, "priceToCoordinate" | "coordinateToPrice">;

function axisViewFor(line: TradeBoxLine, coordinateFor: (price: number) => number | null): ISeriesPrimitiveAxisView {
  return {
    coordinate: () => coordinateFor(line.price) ?? -10_000,
    text: () => line.label,
    textColor: () => "#f8fafc",
    backColor: () => line.color,
    visible: () => {
      const y = coordinateFor(line.price);
      return y !== null && y >= 0;
    },
    tickVisible: () => false,
  };
}

export class TradeBoxPrimitive implements ISeriesPrimitive<Time> {
  private series: PriceSeries | null = null;
  private requestUpdate: (() => void) | null = null;
  private model: TradeBoxModel = EMPTY_TRADE_BOX_MODEL;
  private axisViews: readonly ISeriesPrimitiveAxisView[] = [];
  private readonly renderer: IPrimitivePaneRenderer;
  private readonly paneView: IPrimitivePaneView;
  private readonly paneViewCache: readonly IPrimitivePaneView[];
  private attachedToSeries = false;

  constructor() {
    this.renderer = {
      draw: (target) => {
        target.useMediaCoordinateSpace(({ context, mediaSize }) => {
          this.paint(context, mediaSize.width, mediaSize.height);
        });
      },
    };
    this.paneView = {
      zOrder: () => "normal",
      renderer: () => this.renderer,
    };
    this.paneViewCache = [this.paneView];
  }

  get isAttached(): boolean {
    return this.attachedToSeries;
  }

  attached(param: SeriesAttachedParameter<Time>): void {
    this.series = param.series as PriceSeries;
    this.requestUpdate = param.requestUpdate;
    this.attachedToSeries = true;
  }

  detached(): void {
    this.series = null;
    this.requestUpdate = null;
    this.attachedToSeries = false;
  }

  setModel(model: TradeBoxModel): void {
    this.model = model;
    const coordinateFor = (price: number): number | null => this.coordinateFor(price);
    this.axisViews = model.lines.map((line) => axisViewFor(line, coordinateFor));
    this.requestRedraw();
  }

  requestRedraw(): void {
    this.requestUpdate?.();
  }

  paneViews(): readonly IPrimitivePaneView[] {
    return this.paneViewCache;
  }

  priceAxisViews(): readonly ISeriesPrimitiveAxisView[] {
    return this.axisViews;
  }

  hitTest(_x: number, y: number): PrimitiveHoveredItem | null {
    const series = this.series;
    if (!series) return null;
    const candidates: HitTestCandidate[] = [];
    for (const line of this.model.lines) {
      if (!line.draggable) continue;
      const coordinate = series.priceToCoordinate(line.price);
      if (coordinate !== null) candidates.push({ id: line.id, y: Number(coordinate) });
    }
    const hit = pickTradeLine(candidates, y, HIT_TOLERANCE_PX);
    if (!hit) return null;
    return {
      externalId: hit.id,
      cursorStyle: "ns-resize",
      distance: Math.abs(hit.y - y),
      hitTestPriority: 1,
      zOrder: "normal",
      itemType: "primitive",
    };
  }

  private coordinateFor(price: number): number | null {
    const series = this.series;
    if (!series) return null;
    const coordinate = series.priceToCoordinate(price);
    return coordinate === null ? null : Number(coordinate);
  }

  private paint(context: CanvasRenderingContext2D, width: number, height: number): void {
    if (!this.series || this.model.lines.length === 0) return;
    for (const zone of this.model.zones) {
      const from = this.coordinateFor(zone.from);
      const to = this.coordinateFor(zone.to);
      if (from === null || to === null) continue;
      const top = Math.max(0, Math.min(from, to));
      const bottom = Math.min(height, Math.max(from, to));
      if (bottom <= top) continue;
      context.fillStyle = zone.color;
      context.fillRect(0, top, width, bottom - top);
    }
    for (const line of this.model.lines) {
      const y = this.coordinateFor(line.price);
      if (y === null || y < 0 || y > height) continue;
      context.strokeStyle = line.color;
      context.lineWidth = line.width;
      context.setLineDash(line.draggable ? [] : [4, 3]);
      context.beginPath();
      context.moveTo(0, y + 0.5);
      context.lineTo(width, y + 0.5);
      context.stroke();
    }
    context.setLineDash([]);
  }
}

export { pickTradeLine } from "./tradeBoxModel";
