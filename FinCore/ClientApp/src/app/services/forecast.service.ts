import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';
import { map } from 'rxjs/operators';
import { BaseService } from './base.service';
import {
  ForecastPayload, ForecastPriceBody, HistoryResponse, Instrument, MethodInfo, MethodsMeta
} from '../models/Forecast';

/**
 * Price prediction models of the fincorepy sidecar, reached through FinCore's api/forecast proxy
 * (which adds the sidecar key server-side).
 */
@Injectable()
export class ForecastService extends BaseService {
  constructor(http: HttpClient) { super(http); }

  private url(path: string): string {
    return `${this.baseURL}/api/forecast/${path}`;
  }

  getTimeframes(): Observable<string[]> {
    return this.http.get<{ timeframes: string[] }>(this.url('timeframes'), { headers: this.authHeaders })
      .pipe(map(res => res.timeframes || []));
  }

  /** Methods with their family copied from `categories`, available ones first. */
  getMethods(): Observable<MethodInfo[]> {
    return this.http.get<MethodsMeta>(this.url('methods'), { headers: this.authHeaders })
      .pipe(map(meta => ForecastService.withCategories(meta)));
  }

  getInstruments(search?: string, limit = 200): Observable<Instrument[]> {
    const query = search ? `?search=${encodeURIComponent(search)}&limit=${limit}` : `?limit=${limit}`;
    return this.http.get<{ items: Instrument[] }>(this.url('instruments') + query, { headers: this.authHeaders })
      .pipe(map(res => res.items || []));
  }

  getHistory(symbol: string, timeframe: string, limit: number): Observable<HistoryResponse> {
    const query = `?symbol=${encodeURIComponent(symbol)}&timeframe=${encodeURIComponent(timeframe)}&limit=${limit}`;
    return this.http.get<HistoryResponse>(this.url('history') + query, { headers: this.authHeaders });
  }

  forecastPrice(body: ForecastPriceBody): Observable<ForecastPayload> {
    return this.http.post<ForecastPayload>(this.url('price'), JSON.stringify(body), { headers: this.authHeaders });
  }

  static withCategories(meta: MethodsMeta): MethodInfo[] {
    const familyOf: Record<string, string> = {};
    Object.entries(meta?.categories || {}).forEach(([family, names]) =>
      (names || []).forEach(name => familyOf[name] = family));
    return (meta?.methods || [])
      .map(m => ({ ...m, category: familyOf[m.method] || 'other' }))
      .sort((a, b) => Number(b.available) - Number(a.available)
        || a.category.localeCompare(b.category) || a.method.localeCompare(b.method));
  }
}
