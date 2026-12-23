import {
  Component, ElementRef, EventEmitter, Input, OnChanges, OnDestroy, Output, type SimpleChanges
} from '@angular/core';
import { Subscription } from 'rxjs';
import { finalize } from 'rxjs/operators';
import notify from 'devextreme/ui/notify';
import { ForecastService } from '../../../services/forecast.service';
import { coerceParam, paramDefault } from '../../../helpers/forecast-method.helper';
import { ForecastPayload, ForecastPriceBody, HistoryBar, MethodInfo, ParamDef } from '../../../models/Forecast';

/** One finished price forecast, kept so methods can be compared side by side. */
interface ForecastRun {
  method: string;
  fromAnchor: boolean;
  payload: ForecastPayload;
  points: number;
  /** Close of the bar the forecast starts from; null when that bar is not loaded. */
  ref: number | null;
  end: number;
  changePct: number;
  min: number;
  max: number;
  lower: number | null;
  upper: number | null;
  /** Width of the interval at the last bar, in percent of the end price. */
  ciWidthPct: number | null;
  /** Expected move divided by the distance to the adverse edge of the interval. */
  rewardRisk: number | null;
}

const WIDTH_KEY = 'fincore-forecast-panel-width';
const WIDTH_DEFAULT = 420;
const WIDTH_MIN = 320;
const WIDTH_MAX = 1000;
/** Space always left for the chart. */
const CHART_MIN = 320;
const MAX_RUNS = 8;

/**
 * Right-hand Analysis panel of the Forecast page: the "Price forecast" tab of FinCore's panel
 * (method picker, parameters, horizon/target/CI/lookback, results and run comparison).
 */
@Component({
  selector: 'app-forecast-panel',
  templateUrl: './forecast-panel.component.html',
})
export class ForecastPanelComponent implements OnChanges, OnDestroy {
  @Input() open = false;
  @Input() symbol = '';
  @Input() timeframe = 'H1';
  @Input() anchor: number | null = null;
  @Input() methods: MethodInfo[] = [];
  /** Bars of the current symbol/timeframe; empty while they are loading. */
  @Input() bars: HistoryBar[] = [];
  @Input() priceFormat = '1.2-5';

  @Output() closed = new EventEmitter<void>();
  @Output() forecastResult = new EventEmitter<ForecastPayload>();
  /** Ask the chart to drop every forecast overlay. */
  @Output() clearRequested = new EventEmitter<void>();

  readonly paramDefault = paramDefault;
  readonly horizonPresets = [12, 24, 48, 96];
  width = this.readWidth();
  resizing = false;

  selectedMethod = '';
  horizon = 50;
  target: 'price' | 'return' = 'price';
  lookback: number | null = null;
  ciAlpha = 0.1;
  /** Typed parameter text, per method, so switching methods never mixes their values. */
  private paramText: Record<string, Record<string, string>> = {};
  isForecastLoading = false;
  forecastError = '';
  runs: ForecastRun[] = [];
  activeRun: ForecastRun | null = null;

  /** In-flight request; cancelled when a newer one starts or the chart changes symbol. */
  private forecastRun?: Subscription;

  constructor(private forecastService: ForecastService, private host: ElementRef<HTMLElement>) {}

  ngOnDestroy(): void {
    this.forecastRun?.unsubscribe();
  }

  ngOnChanges(changes: SimpleChanges): void {
    // Results belong to one symbol/timeframe — never show them against another chart.
    const symbolChanged = changes.symbol && !changes.symbol.firstChange;
    const tfChanged = changes.timeframe && !changes.timeframe.firstChange;
    if (symbolChanged || tfChanged) {
      this.forecastRun?.unsubscribe();
      this.resetResults();
    }
  }

  resetResults(): void {
    this.runs = [];
    this.activeRun = null;
    this.forecastError = '';
  }

  clearAll(): void {
    this.resetResults();
    this.clearRequested.emit();
  }

  get hasResults(): boolean {
    return !!this.activeRun;
  }

  get anchorLabel(): string {
    if (!this.anchor) { return ''; }
    return new Date(this.anchor * 1000).toISOString().replace('T', ' ').slice(0, 16);
  }

  // ---- Forecast runs ----

  private buildRun(payload: ForecastPayload, method: string, fromAnchor: boolean): ForecastRun | null {
    const prices = payload.forecast_price;
    if (!prices?.length) { return null; }
    const ref = this.closeAt(payload.last_epoch) ?? payload.last_close ?? null;
    const end = prices[prices.length - 1];
    const base = ref ?? prices[0];
    const bounds = (values?: number[]) => (values || []).filter(v => Number.isFinite(v));
    const lows = bounds(payload.lower_price);
    const highs = bounds(payload.upper_price);
    const lower = lows.length ? lows[lows.length - 1] : null;
    const upper = highs.length ? highs[highs.length - 1] : null;
    let rewardRisk: number | null = null;
    if (ref !== null && lows.length && highs.length && end !== ref) {
      // Adverse edge = the worst point of the interval along the whole path.
      const risk = end > ref ? ref - Math.min(...lows) : Math.max(...highs) - ref;
      if (risk > 0) { rewardRisk = Math.abs(end - ref) / risk; }
    }
    return {
      method, fromAnchor, payload, ref, end, lower, upper, rewardRisk,
      points: prices.length,
      changePct: base ? ((end - base) / base) * 100 : 0,
      min: Math.min(...prices),
      max: Math.max(...prices),
      ciWidthPct: lower !== null && upper !== null && end ? ((upper - lower) / end) * 100 : null,
    };
  }

  /** Close of the last loaded bar at or before `epoch`. */
  private closeAt(epoch: number | null | undefined): number | null {
    if (!epoch) { return null; }
    for (let i = this.bars.length - 1; i >= 0; i--) {
      if (this.bars[i].time <= epoch) { return this.bars[i].close; }
    }
    return null;
  }

  /** Draw an earlier run on the chart again. */
  showRun(run: ForecastRun): void {
    this.activeRun = run;
    this.forecastResult.emit({ ...run.payload, method: run.method });
  }

  get runsUp(): number { return this.runs.filter(r => r.changePct > 0).length; }
  get runsDown(): number { return this.runs.filter(r => r.changePct < 0).length; }

  // ---- Method choice & parameters ----

  selectMethod(method: string): void {
    this.selectedMethod = method;
    this.forecastError = '';
  }

  get selectedMeta(): MethodInfo | undefined {
    return this.methods.find(m => m.method === this.selectedMethod);
  }

  /** Some methods only model prices. */
  get supportsReturn(): boolean {
    return this.selectedMeta?.supports?.return !== false;
  }

  /** Editable parameters: the confidence selector already drives `ci_alpha`. */
  editableParams(meta: MethodInfo | undefined): ParamDef[] {
    return (meta?.params || []).filter(p => p.name !== 'ci_alpha');
  }

  paramValue(method: string, name: string): string {
    return this.paramText[method]?.[name] ?? '';
  }

  setParam(method: string, name: string, value: string): void {
    this.paramText[method] = { ...this.paramText[method], [name]: value };
  }

  hasParamValues(method: string): boolean {
    return Object.values(this.paramText[method] || {}).some(v => v.trim() !== '');
  }

  resetParams(method: string): void {
    delete this.paramText[method];
  }

  private typedParams(meta: MethodInfo): Record<string, unknown> {
    const params: Record<string, unknown> = {};
    for (const p of this.editableParams(meta)) {
      const value = coerceParam(p, this.paramValue(meta.method, p.name));
      if (value !== undefined) { params[p.name] = value; }
    }
    return params;
  }

  /** Nominal length of `bars` bars, e.g. "2d 2h"; empty for an unknown timeframe. */
  horizonSpan(bars: number): string {
    const m = /^(M|H|D|W|MN)(\d+)$/.exec(this.timeframe);
    if (!m || !(bars > 0)) { return ''; }
    const unit = { M: 1, H: 60, D: 1440, W: 10080, MN: 43200 }[m[1]];
    const total = bars * unit * Number(m[2]);
    const d = Math.floor(total / 1440);
    const h = Math.floor((total % 1440) / 60);
    const min = total % 60;
    return [d ? `${d}d` : '', h ? `${h}h` : '', min && !d ? `${min}m` : ''].filter(v => v).join(' ');
  }

  private atLeast(value: number | null, min: number, fallback: number): number {
    return Number.isFinite(value) ? Math.max(min, Math.round(value)) : fallback;
  }

  /**
   * Runs the selected model. "From anchor" posts the loaded bars up to the anchor, so the
   * forecast starts at that bar and can be compared with what happened after it.
   */
  runForecast(kind: 'full' | 'partial'): void {
    if (!this.symbol) { return; }
    const meta = this.selectedMeta;
    if (!meta?.available) { return; }

    this.forecastError = '';
    const method = this.selectedMethod;
    // A cleared number input is null; the backend rejects it with a validation error.
    this.horizon = this.atLeast(this.horizon, 1, 12);
    this.lookback = this.lookback > 0 ? this.atLeast(this.lookback, 50, 50) : null;
    const params = this.typedParams(meta);
    // Simulation methods read the interval level from their own parameters.
    if (meta.params?.some(p => p.name === 'ci_alpha')) { params['ci_alpha'] = this.ciAlpha; }

    const fromAnchor = kind === 'partial' && !!this.anchor;
    const body: ForecastPriceBody = {
      symbol: this.symbol,
      timeframe: this.timeframe,
      method,
      horizon: this.horizon,
      target: this.supportsReturn ? this.target : 'price',
      lookback: this.lookback != null ? this.lookback : undefined,
      ci_alpha: this.ciAlpha,
      params: Object.keys(params).length ? params : undefined,
      bars: fromAnchor
        ? this.bars.filter(b => b.time <= this.anchor).map(b => ({ time: b.time, close: b.close }))
        : undefined,
    };
    if (fromAnchor && (body.bars?.length || 0) < 3) {
      this.forecastError = 'Not enough loaded bars before the anchor';
      return;
    }

    this.forecastRun?.unsubscribe();
    this.isForecastLoading = true;
    this.forecastRun = this.forecastService.forecastPrice(body).pipe(
      finalize(() => this.isForecastLoading = false)
    ).subscribe({
      next: (result) => {
        const run = this.buildRun(result, method, fromAnchor);
        this.activeRun = run;
        if (!run) { this.forecastError = 'Forecast failed'; }
        if (run) { this.runs = [run, ...this.runs].slice(0, MAX_RUNS); }
        this.forecastResult.emit({ ...result, method });
      },
      error: (err) => {
        this.forecastError = typeof err === 'string' && err ? err : 'Forecast failed';
        notify(`Forecast error: ${this.forecastError}`, 'error', 5000);
      }
    });
  }

  // ---- Splitter ----

  startResize(ev: PointerEvent): void {
    if (ev.button !== 0) { return; }
    ev.preventDefault();
    (ev.currentTarget as HTMLElement).setPointerCapture(ev.pointerId);
    this.resizing = true;
  }

  onResize(ev: PointerEvent): void {
    if (!this.resizing) { return; }
    // Measured from the panel's right edge, which stays put.
    const rect = this.host.nativeElement.getBoundingClientRect();
    this.width = this.clampWidth(rect.right - ev.clientX);
  }

  endResize(): void {
    if (!this.resizing) { return; }
    this.resizing = false;
    this.saveWidth();
  }

  resetWidth(): void {
    this.width = this.clampWidth(WIDTH_DEFAULT);
    this.saveWidth();
  }

  onResizeKey(ev: KeyboardEvent): void {
    if (ev.key !== 'ArrowLeft' && ev.key !== 'ArrowRight') { return; }
    ev.preventDefault();
    this.width = this.clampWidth(this.width + (ev.key === 'ArrowLeft' ? 20 : -20));
    this.saveWidth();
  }

  private clampWidth(value: number): number {
    const available = (this.host.nativeElement.parentElement?.clientWidth || 0) - CHART_MIN;
    const max = Math.max(WIDTH_MIN, Math.min(WIDTH_MAX, available > 0 ? available : WIDTH_MAX));
    return Math.round(Math.min(max, Math.max(WIDTH_MIN, value)));
  }

  private readWidth(): number {
    try {
      const n = Number(localStorage.getItem(WIDTH_KEY));
      return n >= WIDTH_MIN && n <= WIDTH_MAX ? n : WIDTH_DEFAULT;
    } catch { return WIDTH_DEFAULT; }
  }

  private saveWidth(): void {
    try { localStorage.setItem(WIDTH_KEY, `${this.width}`); } catch { /* storage unavailable */ }
  }
}
