import {
  AfterViewInit, Component, ElementRef, EventEmitter, Input, NgZone, OnChanges, OnDestroy, Output,
  type SimpleChanges, ViewChild
} from '@angular/core';
import {
  CandlestickSeries, createChart, createTextWatermark, HistogramSeries, IChartApi, ISeriesApi,
  ITextWatermarkPluginApi, LineSeries, LineStyle, LogicalRange, MouseEventParams, Time,
} from 'lightweight-charts';
import { ChartOverlay, HistoryBar } from '../../../models/Forecast';

/** Bar under the crosshair (or the last bar when the pointer leaves the chart). */
export interface ChartHoverInfo {
  time: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume?: number;
  /** Close minus previous close. */
  change: number;
  /** Percent change vs previous close. */
  changePct: number;
}

const PALETTE = {
  bg: '#0f172a', text: '#94a3b8', grid: '#1e293b', border: '#1e293b',
  up: '#22c55e', down: '#ef4444', crosshair: '#64748b', watermark: 'rgba(148, 163, 184, 0.08)',
};

/** Bars kept in view after a symbol/timeframe switch (the rest is reachable by panning). */
const DEFAULT_VISIBLE_BARS = 150;
/** Empty bars kept to the right of the last candle. */
const RIGHT_OFFSET = 8;
/** How far (in bars) past the first candle the user must pan before more history is requested. */
const LOAD_MORE_THRESHOLD = 3;

/**
 * Candlestick chart wrapper around lightweight-charts v5, ported from FinCore's Forecast screen
 * (candles, volume, forecast overlays, anchor bar, watermark; no orders/fibo/price-line tools).
 *
 * Viewport policy:
 *  - `dataKey` changes (new symbol or timeframe) -> price scale back to auto, default zoom on the latest bars.
 *  - same key, new `data` (reload, more history) -> the visible range is preserved; when bars were
 *    prepended the range is shifted so the candles the user was looking at stay in place.
 *  - `overlays` extending past the last bar (forecast horizon) -> scrolls right only if the horizon is hidden.
 */
@Component({
  selector: 'app-ohlc-chart',
  // Styles: src/scss/_forecast.scss (component styles are not emitted by this build).
  template: `<div #chartContainer class="chart-host"></div>`,
})
export class OhlcChartComponent implements AfterViewInit, OnChanges, OnDestroy {
  @ViewChild('chartContainer', { static: true }) chartContainer: ElementRef<HTMLDivElement>;

  @Input() data: HistoryBar[] = [];
  /** Identity of the loaded series (e.g. `XAUUSD|H1`). A change resets zoom/scale; a reload with the same key keeps them. */
  @Input() dataKey = '';
  @Input() overlays: ChartOverlay[] = [];
  @Input() anchorTime: number | null = null;
  @Input() showVolume = true;
  /** When true a plain click sets the anchor. Otherwise Alt/Shift+click is required. */
  @Input() anchorMode = false;
  @Input() watermark = '';

  @Output() anchorClick = new EventEmitter<number>();
  /** Emitted once per data set when the user pans past the oldest bar. Argument: oldest loaded bar time. */
  @Output() needMoreLeft = new EventEmitter<number>();
  @Output() hoverChange = new EventEmitter<ChartHoverInfo | null>();

  private chart: IChartApi | null = null;
  private candleSeries: ISeriesApi<'Candlestick'> | null = null;
  private volumeSeries: ISeriesApi<'Histogram'> | null = null;
  private anchorSeries: ISeriesApi<'Candlestick'> | null = null;
  private overlaySeries: ISeriesApi<'Line'>[] = [];
  private watermarkRef: ITextWatermarkPluginApi<Time> | null = null;

  /** Time -> index map of the rendered bars, used to snap overlay points onto real candles. */
  private barIndex = new Map<number, number>();
  private barInterval = 0;
  private renderedFirstTime: number | null = null;
  /** Set when `dataKey` changes; cleared once the bars for the new key have been rendered. */
  private pendingReset = false;
  private moreRequested = false;
  private lastHoverTime: number | null = null;

  constructor(private zone: NgZone) {}

  // ---- Lifecycle ----

  ngAfterViewInit(): void {
    this.zone.runOutsideAngular(() => this.initChart());
  }

  ngOnChanges(changes: SimpleChanges): void {
    if (!this.chart) { return; } // initChart() applies every input on first render.

    const keyChanged = !!changes.dataKey && changes.dataKey.previousValue !== changes.dataKey.currentValue;
    const dataChanged = !!changes.data;
    const prevFirstTime = this.renderedFirstTime;
    const savedRange = keyChanged ? null : this.chart.timeScale().getVisibleLogicalRange();

    if (keyChanged) {
      this.pendingReset = true;
      this.moreRequested = false;
      this.lastHoverTime = null;
    }
    if (dataChanged) { this.applyData(); }
    if (changes.showVolume) { this.volumeSeries?.applyOptions({ visible: this.showVolume }); }
    if (changes.overlays || dataChanged) { this.applyOverlays(); }
    if (changes.anchorTime || dataChanged) { this.applyAnchor(); }
    if (changes.watermark) { this.applyWatermark(); }

    // The bars for a new key usually arrive one change-detection cycle after the key itself,
    // so keep resetting until data has changed at least once under the new key.
    const reset = this.pendingReset || prevFirstTime === null;
    if (this.pendingReset && dataChanged) { this.pendingReset = false; }

    this.applyViewport(reset, dataChanged, !!changes.overlays, savedRange, prevFirstTime);

    if (dataChanged) { this.emitHover(null); }
  }

  ngOnDestroy(): void {
    if (this.chart) {
      this.watermarkRef?.detach();
      this.watermarkRef = null;
      this.chart.remove();
      this.chart = null;
      this.candleSeries = null;
      this.volumeSeries = null;
      this.anchorSeries = null;
      this.overlaySeries = [];
    }
  }

  // ---- Public view controls (toolbar) ----

  /** Default zoom on the most recent bars with auto price scale. */
  resetView(): void {
    if (!this.chart) { return; }
    this.chart.priceScale('right').applyOptions({ autoScale: true });
    const n = this.data?.length || 0;
    if (!n) { return; }
    const visible = Math.min(n, DEFAULT_VISIBLE_BARS);
    this.chart.timeScale().setVisibleLogicalRange({ from: n - visible - 0.5, to: n - 1 + RIGHT_OFFSET });
  }

  /** Fit every loaded bar (and overlay) into the viewport. */
  fitAll(): void {
    if (!this.chart) { return; }
    this.chart.priceScale('right').applyOptions({ autoScale: true });
    this.chart.timeScale().fitContent();
  }

  /** Scroll to the latest bar, keeping the current zoom level. */
  scrollToLatest(): void {
    this.chart?.timeScale().scrollToRealTime();
  }

  // ---- Init ----

  private initChart(): void {
    const el = this.chartContainer.nativeElement;
    this.chart = createChart(el, {
      autoSize: true,
      layout: {
        background: { color: PALETTE.bg },
        textColor: PALETTE.text,
        fontSize: 11,
        attributionLogo: false,
      },
      grid: { vertLines: { color: PALETTE.grid }, horzLines: { color: PALETTE.grid } },
      crosshair: {
        mode: 1,
        vertLine: { color: PALETTE.crosshair, labelBackgroundColor: '#334155' },
        horzLine: { color: PALETTE.crosshair, labelBackgroundColor: '#334155' },
      },
      rightPriceScale: { borderColor: PALETTE.border, scaleMargins: { top: 0.08, bottom: 0.22 } },
      timeScale: {
        borderColor: PALETTE.border,
        timeVisible: true,
        secondsVisible: false,
        rightOffset: RIGHT_OFFSET,
        minBarSpacing: 2,
      },
      localization: { locale: 'en-US' },
    });

    this.candleSeries = this.chart.addSeries(CandlestickSeries, {
      upColor: PALETTE.up,
      downColor: PALETTE.down,
      borderVisible: false,
      wickUpColor: PALETTE.up,
      wickDownColor: PALETTE.down,
      lastValueVisible: true,
      priceLineVisible: false,
    });

    this.volumeSeries = this.chart.addSeries(HistogramSeries, {
      priceScaleId: 'volume',
      priceFormat: { type: 'volume' },
      lastValueVisible: false,
      priceLineVisible: false,
      visible: this.showVolume,
    });
    this.volumeSeries.priceScale().applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });

    this.chart.subscribeClick((p) => this.onChartClick(p));
    this.chart.subscribeCrosshairMove((p) => this.onCrosshairMove(p));
    this.chart.timeScale().subscribeVisibleLogicalRangeChange((r) => this.onLogicalRangeChange(r));

    this.applyData();
    this.applyOverlays();
    this.applyAnchor();
    this.applyWatermark();
    this.resetView();
  }

  // ---- Event handlers ----

  private onChartClick(p: MouseEventParams<Time>): void {
    if (p?.time === undefined) { return; }
    const src = p.sourceEvent;
    const modifier = !!(src && (src.altKey || src.shiftKey));
    if (!this.anchorMode && !modifier) { return; }
    const t = Number(p.time);
    if (!Number.isFinite(t) || !this.barIndex.has(t)) { return; }
    this.zone.run(() => this.anchorClick.emit(t));
  }

  private onCrosshairMove(p: MouseEventParams<Time>): void {
    if (!p || p.time === undefined || !p.point) {
      if (this.lastHoverTime !== null) { this.emitHover(null); }
      return;
    }
    const t = Number(p.time);
    if (t === this.lastHoverTime) { return; }
    const idx = this.barIndex.get(t);
    if (idx === undefined) {
      // Pointer over the forecast horizon (no candle) — fall back to the last bar.
      if (this.lastHoverTime !== null) { this.emitHover(null); }
      return;
    }
    this.emitHover(idx);
  }

  private onLogicalRangeChange(range: LogicalRange | null): void {
    if (!range || !this.data?.length || this.moreRequested) { return; }
    if (range.from < -LOAD_MORE_THRESHOLD) {
      this.moreRequested = true;
      const oldest = this.data[0].time;
      this.zone.run(() => this.needMoreLeft.emit(oldest));
    }
  }

  private emitHover(index: number | null): void {
    const n = this.data?.length || 0;
    if (!n) {
      this.lastHoverTime = null;
      this.zone.run(() => this.hoverChange.emit(null));
      return;
    }
    const i = index ?? n - 1;
    const bar = this.data[i];
    const prev = i > 0 ? this.data[i - 1] : bar;
    const change = bar.close - prev.close;
    const info: ChartHoverInfo = {
      time: bar.time,
      open: bar.open, high: bar.high, low: bar.low, close: bar.close,
      volume: bar.tick_volume,
      change,
      changePct: prev.close ? (change / prev.close) * 100 : 0,
    };
    this.lastHoverTime = index === null ? null : bar.time;
    this.zone.run(() => this.hoverChange.emit(info));
  }

  // ---- Data ----

  private applyData(): void {
    if (!this.candleSeries || !this.volumeSeries) { return; }
    const bars = (this.data || []).filter(b => Number.isFinite(b.time));

    this.barIndex = new Map<number, number>();
    bars.forEach((b, i) => this.barIndex.set(b.time, i));
    this.barInterval = this.computeInterval(bars);
    const firstTime = bars.length ? bars[0].time : null;
    if (firstTime !== this.renderedFirstTime) {
      // New oldest bar: a new data set or prepended history — "load more" may fire again.
      this.moreRequested = false;
    }
    this.renderedFirstTime = firstTime;

    this.candleSeries.setData(bars.map(b => ({
      time: b.time as unknown as Time,
      open: b.open, high: b.high, low: b.low, close: b.close,
    })));

    const upVol = this.withAlpha(PALETTE.up, 0.35);
    const downVol = this.withAlpha(PALETTE.down, 0.35);
    this.volumeSeries.setData(bars.map(b => ({
      time: b.time as unknown as Time,
      value: Number.isFinite(b.tick_volume) ? (b.tick_volume as number) : 0,
      color: b.close >= b.open ? upVol : downVol,
    })));

    if (this.chart) {
      const secondsVisible = this.barInterval > 0 && this.barInterval < 60;
      this.chart.applyOptions({ timeScale: { timeVisible: true, secondsVisible } });
    }
  }

  /** Smallest positive spacing between consecutive bars (robust to weekend gaps). */
  private computeInterval(bars: HistoryBar[]): number {
    let min = 0;
    for (let i = 1; i < bars.length; i++) {
      const dt = bars[i].time - bars[i - 1].time;
      if (dt > 0 && (min === 0 || dt < min)) { min = dt; }
    }
    return min;
  }

  /**
   * Snap an overlay timestamp onto the candle grid so overlays never inject extra
   * slots into the time scale (which stretches/compresses the candles).
   */
  private snapTime(t: number): number {
    const bars = this.data;
    const n = bars?.length || 0;
    if (!n) { return Math.floor(t); }
    const first = bars[0].time;
    const last = bars[n - 1].time;
    const step = this.barInterval;
    if (t >= last) {
      return step > 0 ? last + Math.round((t - last) / step) * step : last;
    }
    if (t <= first) {
      return step > 0 ? first - Math.round((first - t) / step) * step : first;
    }
    let lo = 0;
    let hi = n - 1;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (bars[mid].time < t) { lo = mid + 1; } else { hi = mid; }
    }
    const right = bars[lo].time;
    const left = lo > 0 ? bars[lo - 1].time : right;
    return (t - left) <= (right - t) ? left : right;
  }

  private toLinePoints(points: { time: number; value: number }[]): { time: Time; value: number }[] {
    const byTime = new Map<number, number>();
    for (const p of points) {
      if (!Number.isFinite(p.time) || !Number.isFinite(p.value)) { continue; }
      byTime.set(this.snapTime(p.time), p.value); // last write wins for duplicates
    }
    return [...byTime.entries()]
      .sort((a, b) => a[0] - b[0])
      .map(([time, value]) => ({ time: time as unknown as Time, value }));
  }

  // ---- Overlays ----

  private applyOverlays(): void {
    if (!this.chart) { return; }
    this.overlaySeries.forEach(s => this.chart.removeSeries(s));
    this.overlaySeries = [];

    (this.overlays || []).forEach(ov => {
      if (!ov?.points?.length) { return; }
      const points = this.toLinePoints(ov.points);
      if (!points.length) { return; }

      const style = ov.lineStyle === 'dashed' ? LineStyle.Dashed
        : ov.lineStyle === 'dotted' ? LineStyle.Dotted
        : LineStyle.Solid;
      const color = ov.color || '#60a5fa';
      const series = this.chart.addSeries(LineSeries, {
        color,
        lineWidth: (ov.lineWidth ?? 2) as 1 | 2 | 3 | 4,
        lineStyle: style,
        priceScaleId: ov.priceScaleId || 'right',
        lastValueVisible: !!ov.label,
        priceLineVisible: false,
        crosshairMarkerVisible: points.length > 2,
        title: ov.label && points.length > 2 ? ov.label : undefined,
      });
      series.setData(points);
      this.overlaySeries.push(series);
    });
  }

  /** The anchor bar is drawn as a translucent yellow candle spanning the whole price range. */
  private applyAnchor(): void {
    if (!this.chart) { return; }
    if (this.anchorSeries) {
      this.chart.removeSeries(this.anchorSeries);
      this.anchorSeries = null;
    }
    const t = this.anchorTime;
    if (!this.data?.length || t === null || !Number.isFinite(t) || !this.barIndex.has(t)) { return; }

    let minLow = Number.POSITIVE_INFINITY;
    let maxHigh = Number.NEGATIVE_INFINITY;
    for (const d of this.data) {
      if (d.low < minLow) { minLow = d.low; }
      if (d.high > maxHigh) { maxHigh = d.high; }
    }
    const center = (minLow + maxHigh) / 2;

    this.anchorSeries = this.chart.addSeries(CandlestickSeries, {
      upColor: 'rgba(250, 204, 21, 0.55)',
      downColor: 'rgba(250, 204, 21, 0.55)',
      borderVisible: false,
      wickUpColor: '#facc15',
      wickDownColor: '#facc15',
      priceScaleId: 'right',
      lastValueVisible: false,
      priceLineVisible: false,
    });
    this.anchorSeries.setData([{ time: t as unknown as Time, open: center, high: maxHigh, low: minLow, close: center }]);
  }

  private applyWatermark(): void {
    if (!this.chart) { return; }
    const text = (this.watermark || '').trim();
    const lines = [{ text, color: PALETTE.watermark, fontSize: 44, fontStyle: 'bold' }];
    try {
      if (!this.watermarkRef) {
        const pane = this.chart.panes()[0];
        if (!pane) { return; }
        this.watermarkRef = createTextWatermark(pane, { horzAlign: 'center', vertAlign: 'center', visible: !!text, lines });
      } else {
        this.watermarkRef.applyOptions({ visible: !!text, lines });
      }
    } catch (err) {
      console.debug('[OhlcChartComponent] watermark unavailable', err);
    }
  }

  // ---- Viewport ----

  private applyViewport(reset: boolean, dataChanged: boolean, overlaysChanged: boolean,
                        savedRange: LogicalRange | null, prevFirstTime: number | null): void {
    if (!this.chart) { return; }
    const n = this.data?.length || 0;

    if (reset) {
      this.resetView();
      return;
    }

    if (dataChanged && savedRange && n) {
      // Keep what the user was looking at. If older bars were prepended, shift the range by that many.
      let shift = 0;
      if (prevFirstTime !== null) {
        const idx = this.barIndex.get(prevFirstTime);
        if (idx !== undefined) {
          shift = idx;
        } else if (this.data[0].time < prevFirstTime) {
          shift = Math.max(0, this.data.findIndex(b => b.time >= prevFirstTime));
        }
      }
      this.chart.timeScale().setVisibleLogicalRange({ from: savedRange.from + shift, to: savedRange.to + shift });
    }

    if (overlaysChanged && n) {
      this.revealHorizon();
    }
  }

  /** If an overlay extends past the last candle and that part is off-screen, scroll it into view. */
  private revealHorizon(): void {
    if (!this.chart || !this.data?.length) { return; }
    const last = this.data[this.data.length - 1].time;
    let maxTime = last;
    for (const ov of this.overlays || []) {
      for (const p of ov?.points || []) {
        if (Number.isFinite(p.time) && p.time > maxTime) { maxTime = p.time; }
      }
    }
    if (maxTime <= last) { return; }
    const ts = this.chart.timeScale();
    const range = ts.getVisibleRange();
    if (range && Number(range.to) >= maxTime) { return; }
    ts.scrollToRealTime();
  }

  private withAlpha(hex: string, alpha: number): string {
    const m = /^#?([0-9a-f]{6})$/i.exec(hex);
    if (!m) { return hex; }
    const n = parseInt(m[1], 16);
    return `rgba(${(n >> 16) & 0xff}, ${(n >> 8) & 0xff}, ${n & 0xff}, ${alpha})`;
  }
}
