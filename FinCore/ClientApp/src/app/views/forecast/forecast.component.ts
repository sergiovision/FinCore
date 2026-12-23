import {
  AfterViewInit, Component, ElementRef, HostListener, OnDestroy, OnInit, ViewChild
} from '@angular/core';
import { forkJoin } from 'rxjs';
import { finalize } from 'rxjs/operators';
import notify from 'devextreme/ui/notify';
import { BaseComponent } from '../../base/base.component';
import { ForecastService } from '../../services/forecast.service';
import { ChartOverlay, ForecastPayload, HistoryBar, Instrument, MethodInfo } from '../../models/Forecast';
import { ChartHoverInfo, OhlcChartComponent } from './ohlc-chart/ohlc-chart.component';

const STORAGE_KEY = 'fincore-forecast-view';
const RECENT_KEY = 'fincore-forecast-recent';
const PRIMARY_TIMEFRAMES = ['M1', 'M5', 'M15', 'M30', 'H1', 'H4', 'D1', 'W1', 'MN1'];
const HISTORY_LIMIT_INITIAL = 500;
const HISTORY_LIMIT_MAX = 5000;
/** Forecasts kept on the chart at once; each method holds one colour slot. */
const MAX_FORECASTS = 3;
const FORECAST_SLOT_COLORS = ['#60a5fa', '#2dd4bf', '#228b22'];
const FORECAST_OVERLAY_RE = /^(Forecast|CI Lower|CI Upper)(: .*)?$/;

interface LegendItem { name: string; color: string; }

/**
 * Forecast workspace, ported from FinCore: command bar (symbol, timeframe, view tools),
 * lightweight-charts OHLC chart and the right-hand Analysis panel with the price prediction
 * models of the fincorepy sidecar.
 */
@Component({
  templateUrl: 'forecast.component.html',
  selector: 'app-forecast',
  providers: [ForecastService]
})
export class ForecastComponent extends BaseComponent implements OnInit, AfterViewInit, OnDestroy {
  @ViewChild(OhlcChartComponent) chart?: OhlcChartComponent;
  @ViewChild('symbolInput') symbolInput?: ElementRef<HTMLInputElement>;

  symbol = '';
  timeframe = 'H1';
  timeframes: string[] = [];
  primaryTimeframes: string[] = PRIMARY_TIMEFRAMES.filter(t => ['M15', 'M30', 'H1', 'H4', 'D1'].includes(t));
  otherTimeframes: string[] = [];
  methods: MethodInfo[] = [];

  bars: HistoryBar[] = [];
  overlays: ChartOverlay[] = [];
  anchorTime: number | null = null;
  anchorMode = false;
  showVolume = true;
  showForecastPanel = true;
  hover: ChartHoverInfo | null = null;
  isLoading = false;
  loadError = '';
  serviceError = '';
  lastLoadedAt: Date | null = null;
  historyLimit = HISTORY_LIMIT_INITIAL;
  hasMoreHistory = true;
  containerHeight = 'calc(100vh - 120px)';

  // Symbol picker
  symbolSearch = '';
  searchOpen = false;
  instruments: Instrument[] = [];
  activeInstrument = -1;
  recentSymbols: string[] = [];

  private forecastSlots: (string | null)[] = [];
  private nextForecastSlot = 0;
  private loadSeq = 0;
  private searchBlurTimer: ReturnType<typeof setTimeout> | null = null;

  constructor(private forecastService: ForecastService, private host: ElementRef<HTMLElement>) {
    super();
  }

  ngOnInit(): void {
    super.ngOnInit();
    this.recentSymbols = this.readRecent();
    this.subs.sink = forkJoin([this.forecastService.getTimeframes(), this.forecastService.getMethods()]).subscribe({
      next: ([tfs, methods]) => {
        this.timeframes = tfs;
        this.primaryTimeframes = PRIMARY_TIMEFRAMES.filter(t => tfs.includes(t));
        this.otherTimeframes = tfs.filter(t => !PRIMARY_TIMEFRAMES.includes(t));
        this.methods = methods;
        this.serviceError = '';
      },
      error: err => this.serviceError = `Forecast service unavailable: ${err}`
    });
    const saved = this.readView();
    if (saved.symbol) {
      this.openSymbol(saved.symbol, saved.timeframe || this.timeframe);
    }
  }

  ngAfterViewInit(): void {
    setTimeout(() => this.measureHeight());
  }

  ngOnDestroy(): void {
    if (this.searchBlurTimer) { clearTimeout(this.searchBlurTimer); }
    super.ngOnDestroy();
  }

  @HostListener('window:resize')
  onWindowResize(): void {
    this.measureHeight();
  }

  @HostListener('document:keydown.escape')
  onEscape(): void {
    if (this.searchOpen) { this.closeSearch(); } else if (this.anchorMode) { this.anchorMode = false; }
  }

  /** The workspace fills the window below the CoreUI header. */
  private measureHeight(): void {
    const top = this.host.nativeElement.getBoundingClientRect().top;
    const offset = Math.max(0, Math.round(top + window.scrollY));
    this.containerHeight = `calc(100vh - ${offset + 50}px)`; // 50px: CoreUI footer
  }

  // ---- Derived state ----

  get dataKey(): string {
    return this.symbol ? `${this.symbol}|${this.timeframe}` : '';
  }

  get watermark(): string {
    return this.symbol ? `${this.symbol} · ${this.timeframe}` : '';
  }

  get lastPrice(): number | null {
    return this.bars.length ? this.bars[this.bars.length - 1].close : null;
  }

  get priceDigits(): number {
    const p = this.lastPrice ?? this.hover?.close ?? 0;
    if (p >= 1000) { return 2; }
    if (p >= 10) { return 3; }
    return 5;
  }

  get priceFormat(): string {
    const d = this.priceDigits;
    return `1.${d}-${d}`;
  }

  /** Bar shown in the legend: the hovered one, else the latest loaded bar. */
  get legendBar(): ChartHoverInfo | null {
    if (this.hover) { return this.hover; }
    const n = this.bars.length;
    if (!n) { return null; }
    const bar = this.bars[n - 1];
    const prev = n > 1 ? this.bars[n - 2] : bar;
    const change = bar.close - prev.close;
    return {
      time: bar.time, open: bar.open, high: bar.high, low: bar.low, close: bar.close,
      volume: bar.tick_volume, change, changePct: prev.close ? (change / prev.close) * 100 : 0,
    };
  }

  get hasAnalysis(): boolean { return this.overlays.length > 0; }

  get rangeFrom(): number | null { return this.bars.length ? this.bars[0].time * 1000 : null; }
  get rangeTo(): number | null { return this.bars.length ? this.bars[this.bars.length - 1].time * 1000 : null; }

  /** Colour legend for everything drawn besides candles. */
  get legendItems(): LegendItem[] {
    const items: LegendItem[] = [];
    const seen = new Set<string>();
    for (const ov of this.overlays) {
      const method = /^CI (Lower|Upper)(: .*)$/.exec(ov.name)?.[2] || '';
      const name = ov.name.startsWith('CI ') ? 'CI band' + method : ov.name;
      if (!seen.has(name)) { seen.add(name); items.push({ name, color: ov.color || FORECAST_SLOT_COLORS[0] }); }
    }
    return items;
  }

  // ---- Symbol picker ----

  searchInstruments(): void {
    const q = (this.symbolSearch || '').trim();
    if (!q) {
      this.instruments = [];
      this.activeInstrument = -1;
      return;
    }
    this.searchOpen = true;
    this.subs.sink = this.forecastService.getInstruments(q, 30).subscribe({
      next: (items) => {
        // Exact / prefix matches first so "EUR" shows EURUSD before XEUR-style symbols.
        const uq = q.toUpperCase();
        this.instruments = [...items].sort((a, b) => this.rankInstrument(a, uq) - this.rankInstrument(b, uq));
        this.activeInstrument = this.instruments.length ? 0 : -1;
      },
      error: () => { this.instruments = []; this.activeInstrument = -1; }
    });
  }

  private rankInstrument(i: Instrument, q: string): number {
    const n = (i.name || '').toUpperCase();
    if (n === q) { return 0; }
    if (n.startsWith(q)) { return 1; }
    if (n.includes(q)) { return 2; }
    return 3;
  }

  onSearchFocus(): void {
    if (this.searchBlurTimer) { clearTimeout(this.searchBlurTimer); this.searchBlurTimer = null; }
    this.searchOpen = true;
    if (!this.symbolSearch) { this.instruments = []; }
  }

  onSearchBlur(): void {
    // Delay so a click on a dropdown row still lands before the list disappears.
    this.searchBlurTimer = setTimeout(() => this.closeSearch(), 150);
  }

  onSearchKeydown(ev: KeyboardEvent): void {
    const n = this.instruments.length;
    if (ev.key === 'ArrowDown' && n) {
      ev.preventDefault();
      this.activeInstrument = (this.activeInstrument + 1) % n;
    } else if (ev.key === 'ArrowUp' && n) {
      ev.preventDefault();
      this.activeInstrument = (this.activeInstrument - 1 + n) % n;
    } else if (ev.key === 'Enter') {
      ev.preventDefault();
      if (n && this.activeInstrument >= 0) {
        this.selectSymbol(this.instruments[this.activeInstrument].name);
      } else if (this.symbolSearch.trim()) {
        // Without a MetaTrader 5 terminal there is no symbol list: take the typed name.
        this.selectSymbol(this.symbolSearch.trim().toUpperCase());
      }
    }
  }

  closeSearch(): void {
    this.searchOpen = false;
    this.instruments = [];
    this.activeInstrument = -1;
    this.symbolSearch = '';
  }

  focusSearch(): void {
    this.symbolInput?.nativeElement.focus();
  }

  selectSymbol(name: string): void {
    this.closeSearch();
    this.symbolInput?.nativeElement.blur();
    this.openSymbol(name, this.timeframe);
  }

  onTimeframeChange(tf: string): void {
    if (!tf || tf === this.timeframe) { return; }
    this.openSymbol(this.symbol, tf);
  }

  /** Switch the workspace to a symbol/timeframe pair: everything symbol-specific is dropped. */
  private openSymbol(symbol: string, timeframe: string): void {
    const changed = symbol !== this.symbol || timeframe !== this.timeframe;
    this.symbol = symbol;
    this.timeframe = timeframe;
    if (!symbol) { return; }
    if (changed) {
      this.anchorTime = null;
      this.anchorMode = false;
      this.hover = null;
      this.historyLimit = HISTORY_LIMIT_INITIAL;
      this.hasMoreHistory = true;
      this.clearAnalysis();
      this.saveView();
      this.pushRecent(symbol);
    }
    this.loadHistory();
  }

  // ---- History ----

  reload(): void {
    if (this.symbol) { this.loadHistory(); }
  }

  onNeedMoreLeft(): void {
    if (!this.symbol || this.isLoading || !this.hasMoreHistory) { return; }
    if (this.historyLimit >= HISTORY_LIMIT_MAX) { this.hasMoreHistory = false; return; }
    this.historyLimit = Math.min(HISTORY_LIMIT_MAX, this.historyLimit * 2);
    this.loadHistory();
  }

  loadHistory(): void {
    if (!this.symbol) { return; }
    const seq = ++this.loadSeq;
    const key = this.dataKey;
    const limit = this.historyLimit;
    this.isLoading = true;
    this.loadError = '';

    this.subs.sink = this.forecastService.getHistory(this.symbol, this.timeframe, limit).pipe(
      // Only the latest request owns the flag; a stale one must not clear it.
      finalize(() => { if (seq === this.loadSeq) { this.isLoading = false; } }),
    ).subscribe({
      next: (res) => {
        if (seq !== this.loadSeq || key !== this.dataKey) { return; } // stale
        const previousCount = this.bars.length;
        this.bars = (res.bars || []).filter(b => Number.isFinite(b.time));
        this.lastLoadedAt = new Date();
        if (this.bars.length < limit
          || (previousCount && this.bars.length === previousCount && limit > HISTORY_LIMIT_INITIAL)) {
          this.hasMoreHistory = false;
        }
      },
      error: (err) => {
        if (seq !== this.loadSeq) { return; }
        this.bars = [];
        this.loadError = typeof err === 'string' && err ? err : 'History fetch failed';
        notify(this.loadError, 'error', 5000);
      }
    });
  }

  // ---- Chart events ----

  onAnchorClick(time: number): void {
    this.anchorTime = time;
    this.anchorMode = false;
  }

  clearAnchor(): void {
    this.anchorTime = null;
  }

  toggleAnchorMode(): void {
    this.anchorMode = !this.anchorMode;
  }

  onHover(info: ChartHoverInfo | null): void {
    this.hover = info;
  }

  resetView(): void { this.chart?.resetView(); }
  fitAll(): void { this.chart?.fitAll(); }
  scrollToLatest(): void { this.chart?.scrollToLatest(); }

  toggleVolume(): void {
    this.showVolume = !this.showVolume;
  }

  toggleForecastPanel(): void {
    this.showForecastPanel = !this.showForecastPanel;
  }

  // ---- Forecast overlays ----

  onForecastResult(result: ForecastPayload): void {
    const forecasts: ChartOverlay[] = [];
    const epochs = result.forecast_epoch || [];
    const method = result.method || '';
    const suffix = method ? `: ${method}` : '';
    const color = FORECAST_SLOT_COLORS[this.forecastSlotFor(method)];
    // Start every line at the bar the model saw last so it continues from the candles.
    const start = result.last_epoch && result.last_close ? [{ time: result.last_epoch, value: result.last_close }] : [];

    if (result.forecast_price?.length && epochs.length) {
      forecasts.push({
        name: `Forecast${suffix}`,
        points: [...start, ...epochs.map((t, i) => ({ time: t, value: result.forecast_price[i] }))],
        color, lineWidth: 2, lineStyle: 'solid', label: `Forecast${suffix}`,
      });
    }
    if (result.lower_price?.length && result.upper_price?.length && epochs.length) {
      forecasts.push({
        name: `CI Lower${suffix}`,
        points: [...start, ...epochs.map((t, i) => ({ time: t, value: result.lower_price[i] }))],
        color, lineWidth: 1, lineStyle: 'dashed',
      });
      forecasts.push({
        name: `CI Upper${suffix}`,
        points: [...start, ...epochs.map((t, i) => ({ time: t, value: result.upper_price[i] }))],
        color, lineWidth: 1, lineStyle: 'dashed',
      });
    }
    // A new forecast replaces the forecast of the same method (or the one whose slot it took).
    const shown = new Set(this.forecastSlots.filter((m): m is string => m !== null));
    this.overlays = [
      ...this.overlays.filter(o => {
        const m = FORECAST_OVERLAY_RE.exec(o.name);
        return !m || (shown.has((m[2] || '').slice(2)) && (m[2] || '') !== suffix);
      }),
      ...forecasts,
    ];
  }

  clearAnalysis(): void {
    this.overlays = [];
    this.forecastSlots = [];
    this.nextForecastSlot = 0;
  }

  /**
   * Colour slot of a forecast method: the slot it already holds, else the next one in turn
   * (blue, turquoise, green, then back to blue, replacing the oldest forecast).
   */
  private forecastSlotFor(method: string): number {
    const held = this.forecastSlots.indexOf(method);
    if (held >= 0) { return held; }
    const slot = this.nextForecastSlot;
    this.forecastSlots[slot] = method;
    this.nextForecastSlot = (slot + 1) % MAX_FORECASTS;
    return slot;
  }

  // ---- Persistence ----

  private readView(): { symbol?: string; timeframe?: string } {
    try { return JSON.parse(localStorage.getItem(STORAGE_KEY) || '{}') || {}; } catch { return {}; }
  }

  private saveView(): void {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify({ symbol: this.symbol, timeframe: this.timeframe }));
    } catch { /* storage unavailable */ }
  }

  private readRecent(): string[] {
    try {
      const list = JSON.parse(localStorage.getItem(RECENT_KEY) || '[]');
      return Array.isArray(list) ? list.filter(v => typeof v === 'string').slice(0, 8) : [];
    } catch { return []; }
  }

  private pushRecent(symbol: string): void {
    this.recentSymbols = [symbol, ...this.recentSymbols.filter(s => s !== symbol)].slice(0, 8);
    try { localStorage.setItem(RECENT_KEY, JSON.stringify(this.recentSymbols)); } catch { /* ignore */ }
  }
}
