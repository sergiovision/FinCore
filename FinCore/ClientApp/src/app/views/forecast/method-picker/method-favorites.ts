/** Favorite methods, per catalogue, kept in this browser. */
export type MethodCatalogue = 'price';

const DEFAULTS: Record<MethodCatalogue, string[]> = {
  price: ['hmm_mc', 'sf_autoarima', 'theta', 'mlf_lightgbm', 'chronos2'],
};

const key = (c: MethodCatalogue) => `fincore-forecast-favorites-${c}`;

export function readFavorites(c: MethodCatalogue): string[] {
  try {
    const list = JSON.parse(localStorage.getItem(key(c)) || 'null');
    if (Array.isArray(list)) { return list.filter(v => typeof v === 'string'); }
  } catch { /* storage unavailable or corrupt */ }
  return [...DEFAULTS[c]];
}

export function saveFavorites(c: MethodCatalogue, list: string[]): void {
  try { localStorage.setItem(key(c), JSON.stringify(list)); } catch { /* storage unavailable */ }
}
