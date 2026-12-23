// Types of the fincorepy forecast API (api/forecast/*), ported from FinCore's models/Forecast.ts.

export interface Instrument {
  name: string;
  group?: string;
  description?: string;
}

export interface HistoryBar {
  time: number; // epoch seconds (bar open, terminal time)
  open: number;
  high: number;
  low: number;
  close: number;
  tick_volume?: number;
}

export interface HistoryResponse {
  symbol: string;
  timeframe: string;
  bars: HistoryBar[];
}

export interface ParamDef {
  name: string;
  type: string;
  default?: unknown;
  description?: string;
}

export interface MethodInfo {
  method: string;
  available: boolean;
  requires: string[];
  description: string;
  params: ParamDef[];
  supports?: { price?: boolean; return?: boolean; ci?: boolean };
  /** Method family, filled from `MethodsMeta.categories`. */
  category?: string;
}

export interface MethodsMeta {
  methods: MethodInfo[];
  total?: number;
  /** Family name → method names. */
  categories?: Record<string, string[]>;
}

export interface ForecastPriceBody {
  symbol: string;
  timeframe: string;
  method: string;
  horizon: number;
  lookback?: number;
  params?: Record<string, unknown>;
  ci_alpha?: number;
  target?: 'price' | 'return';
  /** Optional history; without it fincorepy reads the bars from the MetaTrader 5 terminal. */
  bars?: { time: number; close: number }[];
}

export interface ForecastPayload {
  success?: boolean;
  symbol?: string;
  method?: string;
  timeframe?: string;
  horizon?: number;
  forecast_epoch?: number[];
  forecast_price?: number[];
  forecast_return?: number[];
  lower_price?: number[];
  upper_price?: number[];
  ci_alpha?: number;
  /** Last bar the forecast was made from (epoch seconds). */
  last_epoch?: number;
  last_close?: number;
  bars_used?: number;
  digits?: number;
  params_used?: Record<string, unknown>;
}

/** A line drawn over the candles (forecast path, CI edges). */
export interface ChartOverlay {
  name: string;
  points: { time: number; value: number }[];
  color?: string;
  lineWidth?: number;
  lineStyle?: 'solid' | 'dashed' | 'dotted';
  priceScaleId?: string;
  label?: string;
}
