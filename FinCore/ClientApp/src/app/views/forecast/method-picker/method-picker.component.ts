import { Component, EventEmitter, Input, OnInit, Output } from '@angular/core';
import { MethodInfo, ParamDef } from '../../../models/Forecast';
import { favoritesFirst, paramDefault } from '../../../helpers/forecast-method.helper';
import { MethodCatalogue, readFavorites, saveFavorites } from './method-favorites';

/**
 * Full table of forecast methods: name on the left, description and parameters on the right,
 * favorites first. Single selection. Ported from FinCore's Forecast screen.
 */
@Component({
  selector: 'app-method-picker',
  templateUrl: './method-picker.component.html',
})
export class MethodPickerComponent implements OnInit {
  @Input() methods: MethodInfo[] = [];
  @Input() selected: string[] = [];
  @Input() catalogue: MethodCatalogue = 'price';

  @Output() selectedChange = new EventEmitter<string[]>();

  readonly paramDefault = paramDefault;
  favorites: string[] = [];

  ngOnInit(): void {
    this.favorites = readFavorites(this.catalogue);
  }

  get rows(): MethodInfo[] {
    return favoritesFirst(this.methods, this.favorites);
  }

  trackMethod(_: number, m: MethodInfo): string { return m.method; }

  isSelected(m: MethodInfo): boolean { return this.selected.includes(m.method); }
  isFavorite(m: MethodInfo): boolean { return this.favorites.includes(m.method); }

  /** Some servers send the method name itself when they have no description. */
  description(m: MethodInfo): string {
    return m.description && m.description !== m.method ? m.description : '';
  }

  paramTitle(p: ParamDef): string {
    return [p.type, p.description].filter(v => !!v).join(' · ');
  }

  familyLabel(f: string): string { return f.replace(/_/g, ' '); }

  toggle(m: MethodInfo): void {
    if (!m.available) { return; }
    this.selectedChange.emit([m.method]);
  }

  toggleFavorite(m: MethodInfo, ev: Event): void {
    ev.stopPropagation();
    this.favorites = this.isFavorite(m)
      ? this.favorites.filter(f => f !== m.method)
      : [...this.favorites, m.method];
    saveFavorites(this.catalogue, this.favorites);
  }

  onRowKey(m: MethodInfo, ev: Event): void {
    // Enter/Space on the star button must not also select the row.
    if (ev.target !== ev.currentTarget) { return; }
    ev.preventDefault();
    this.toggle(m);
  }
}
