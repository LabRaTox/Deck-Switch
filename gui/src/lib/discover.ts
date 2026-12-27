/** Die drei Reihen der Startseite, berechnet aus dem Katalog. */
import type { StorePlugin } from "../types";

/** So viele Kacheln hat eine Reihe höchstens. */
export const ROW_LENGTH = 12;

export interface DiscoverRows {
  /** Das neueste Plugin. Es steht groß oben und fehlt darum in `fresh`. */
  hero: StorePlugin | null;
  fresh: StorePlugin[];
  updated: StorePlugin[];
  rated: StorePlugin[];
}

const time = (date: string) => Date.parse(date) || 0;

/** Ein älterer Store nennt das Datum nicht, dann zählt die neueste Fassung. */
export function firstRelease(plugin: StorePlugin): number {
  return time(plugin.first_released_at ?? plugin.latest.released_at);
}

export function discoverRows(catalog: StorePlugin[]): DiscoverRows {
  const latest = (p: StorePlugin) => time(p.latest.released_at);
  const score = (p: StorePlugin) => p.rating.up - p.rating.down;
  const top = (
    list: StorePlugin[],
    order: (a: StorePlugin, b: StorePlugin) => number,
    length = ROW_LENGTH,
  ) => [...list].sort((a, b) => order(a, b) || a.name.localeCompare(b.name)).slice(0, length);

  const byRelease = top(catalog, (a, b) => firstRelease(b) - firstRelease(a), ROW_LENGTH + 1);

  return {
    hero: byRelease[0] ?? null,
    fresh: byRelease.slice(1),
    updated: top(
      catalog.filter((p) => latest(p) > firstRelease(p)),
      (a, b) => latest(b) - latest(a),
    ),
    rated: top(
      catalog.filter((p) => score(p) > 0),
      (a, b) => score(b) - score(a) || b.rating.up - a.rating.up,
    ),
  };
}

export interface PopularEntry {
  slug: string;
  /** Downloads im Zeitraum, den der Store nennt. */
  recent: number;
}

/** Die meistgeladenen Plugins, in der Reihenfolge des Stores. */
export function popularRow(
  catalog: StorePlugin[],
  popular: PopularEntry[],
): { plugin: StorePlugin; recent: number }[] {
  const bySlug = new Map(catalog.map((p) => [p.slug, p]));
  return popular
    .flatMap(({ slug, recent }) => {
      const plugin = bySlug.get(slug);
      return plugin ? [{ plugin, recent }] : [];
    })
    .slice(0, ROW_LENGTH);
}
