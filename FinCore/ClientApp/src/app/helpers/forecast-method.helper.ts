import { MethodInfo, ParamDef } from '../models/Forecast';

/** Default of a parameter: its own field, else the "(default: X)" part of the description. */
export function paramDefault(p: ParamDef): string {
  if (p.default !== undefined && p.default !== null) { return `${p.default}`; }
  const m = /\(default:\s*(.+?)\)\.?\s*$/i.exec(p.description || '');
  return m ? m[1] : '';
}

/** Text typed for a parameter, converted to the JSON value its declared type needs. `undefined` = use the default. */
export function coerceParam(p: ParamDef, raw: string): unknown {
  const val = raw.trim();
  if (val === '') { return undefined; }
  const type = (p.type || '').toLowerCase();
  if (/^[[{]/.test(val)) {
    try { return JSON.parse(val); } catch { /* not JSON, handled below */ }
  }
  const isList = /list|tuple/.test(type);
  if (isList && (val.includes(',') || !/int|float|str/.test(type))) {
    return val.replace(/^[[(]|[\])]$/g, '').split(',').map(v => v.trim()).filter(v => v !== '').map(scalar);
  }
  // A plain string parameter must stay a string even when it looks like a number.
  if (/^str(\|null)?$/.test(type)) { return val; }
  return scalar(val);
}

function scalar(val: string): unknown {
  if (/^true$/i.test(val)) { return true; }
  if (/^false$/i.test(val)) { return false; }
  const n = Number(val);
  return val !== '' && Number.isFinite(n) ? n : val;
}

/** Favorites first, then the rest, each in catalogue order. */
export function favoritesFirst(methods: MethodInfo[], favorites: string[]): MethodInfo[] {
  const fav = new Set(favorites);
  return [...methods.filter(m => fav.has(m.method)), ...methods.filter(m => !fav.has(m.method))];
}
