import type { InputType, Page, Profile, Slot } from "../types";

/** So viele Schritte merkt sich der Editor. */
export const HISTORY_LENGTH = 100;

/** Änderungen an derselben Stelle in diesem Abstand zählen als eine. */
export const MERGE_MS = 1000;

export type HistoryLabel =
  | "slot"
  | "slotMoved"
  | "pageCreated"
  | "pageDeleted"
  | "pageRenamed"
  | "pageMoved"
  | "wallpaper";

/** Eine Änderung im Editor samt dem Weg zurück und wieder vor. */
export interface HistoryEntry {
  label: HistoryLabel;
  /** Das Deck, an dem geändert wurde. Es zeigt die Stelle bevorzugt wieder. */
  deck: string;
  profileId: string;
  /**
   * Gleiche Kennung kurz hintereinander heißt: dieselbe Änderung geht weiter.
   * Sonst wäre jeder Buchstabe einer Beschriftung ein eigener Schritt.
   */
  mergeKey?: string;
  time: number;
  /** Beide melden, ob es geklappt hat. */
  undo: () => Promise<boolean>;
  redo: () => Promise<boolean>;
}

export interface SlotChange {
  inputType: InputType;
  index: number;
  before: Slot | null;
  after: Slot | null;
}

/** Was beim Löschen eines Zweigs verschwindet, für den Weg zurück. */
export interface DeletedPages {
  pageId: string;
  pages: Page[];
  /** Tasten auf anderen Seiten, die dorthin führten. */
  references: { pageId: string; inputType: InputType; index: number; slot: Slot }[];
}

/** Die Stelle einer Seite unter ihren Geschwistern. */
export function pagePosition(profile: Profile, pageId: string): number {
  const parent = profile.pages[pageId]?.parent_id ?? null;
  return Object.values(profile.pages)
    .filter((page) => page.parent_id === parent)
    .sort((a, b) => (a.order ?? 0) - (b.order ?? 0))
    .findIndex((page) => page.id === pageId);
}

/** ``profile`` ist der Stand vor dem Löschen. */
export function deletedPages(profile: Profile, pageId: string, deleted: string[]): DeletedPages {
  const gone = new Set(deleted);
  const pages = deleted.flatMap((id) => (profile.pages[id] ? [structuredClone(profile.pages[id])] : []));
  const root = pages.find((page) => page.id === pageId);
  if (root) root.order = pagePosition(profile, pageId);

  const leadsThere = (part: { plugin_id: string; settings: Record<string, unknown> }) =>
    part.plugin_id === "streamdeck" && gone.has(String(part.settings.page_id ?? ""));
  const references = Object.values(profile.pages)
    .filter((page) => !gone.has(page.id))
    .flatMap((page) =>
      slotsOf(page)
        .filter(({ slot }) => [slot, ...(slot.steps ?? []), ...(slot.steps_off ?? [])].some(leadsThere))
        .map((place) => ({ ...structuredClone(place), pageId: page.id })),
    );
  return { pageId, pages, references };
}

/** Alle Belegungen einer Seite mit ihrem Platz. */
export function slotsOf(page: Page): { inputType: InputType; index: number; slot: Slot }[] {
  const list = (inputType: InputType, slots: Record<string, Slot> | undefined) =>
    Object.entries(slots ?? {}).map(([index, slot]) => ({ inputType, index: Number(index), slot }));
  return [...list("key", page.keys), ...list("dial", page.dials), ...list("infobar", page.infobar)];
}
