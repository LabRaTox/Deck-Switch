/**
 * Zentraler Zustand der GUI.
 *
 * Änderungen gehen sofort ans Backend (die Spec verlangt ausdrücklich kein
 * "speichern → neu starten"). Die lokale Kopie wird dabei optimistisch
 * aktualisiert, damit die Oberfläche nicht bei jedem Tastendruck flackert;
 * bei einem Fehler holen wir den echten Zustand zurück.
 */

import { create } from "zustand";
import { api, setActiveDeck } from "./api/client";
import i18n from "./i18n";
import {
  deletedPages,
  HISTORY_LENGTH,
  MERGE_MS,
  pagePosition,
  type DeletedPages,
  type HistoryEntry,
  type HistoryLabel,
  type SlotChange,
} from "./lib/history";
import type {
  BackendError,
  BackendState,
  Config,
  Profile,
  DeckInfo,
  DeviceInfo,
  DeviceSettings,
  InputType,
  Page,
  PluginInfo,
  InstallRequest,
  BackgroundPreset,
  Selection,
  Slot,
  TouchWallpaper,
  StoreAccount,
  UpdateStatus,
} from "./types";

interface StoreState {
  ready: boolean;
  /** Wann zuletzt ein Laden gelang (ms seit 1970), 0 vor dem ersten. */
  zuletztGeladen: number;
  online: boolean;
  device: DeviceInfo | null;
  /** Alle bekannten Decks — auch gerade nicht angeschlossene. */
  decks: DeckInfo[];
  /** Das Deck, das der Editor gerade bearbeitet. */
  activeDeck: string;
  config: Config | null;
  /** Version des Backends. Leer, solange nichts geladen wurde. */
  version: string;
  plugins: PluginInfo[];
  errors: BackendError[];
  backgroundPresets: BackgroundPreset[];
  currentPageId: string;
  selection: Selection | null;
  /** Erhöht sich bei jeder Änderung und bricht damit den Bild-Cache auf. */
  previewVersion: number;
  /**
   * Stand je Kachel, Schlüssel ``seite|art|index``. Ändert sich nur eine
   * Belegung, lädt nur deren Vorschau neu statt das ganze Raster.
   */
  kachelStand: Record<string, number>;
  view: "editor" | "plugins" | "settings" | "about";
  /**
   * Wer im Store angemeldet ist und was dort auf Prüfung wartet.
   *
   * Steht hier und nicht in der Store-Ansicht, weil mehrere Stellen es
   * brauchen: die Kopfzeile für die Zahl, das Einreichen für die Frage, ob
   * überhaupt jemand angemeldet ist. Wer erst hineinklicken muss, um zu
   * erfahren, dass etwas liegt, erfährt es zu spät.
   */
  storeKonto: StoreAccount | null;
  /** Neue Fassung der Anwendung. `null`, bis das Backend geantwortet hat. */
  update: UpdateStatus | null;
  /** Ist der Dialog mit den Neuerungen offen? */
  updateDialog: boolean;
  refreshUpdate: () => Promise<void>;

  load: (mitPlugins?: boolean) => Promise<void>;
  /** Neu laden, aber gebündelt: Mehrere Anlässe kurz hintereinander laden einmal. */
  /** Lädt kurz verzögert neu. ``mitPlugins=false`` lässt die Plugin-Liste aus. */
  ladeBald: (mitPlugins?: boolean) => void;
  /** Deckliste übernehmen, wie sie das Backend von sich aus meldet. */
  setDecks: (decks: DeckInfo[]) => void;
  setOnline: (online: boolean) => void;
  selectDeck: (key: string) => Promise<void>;
  activeDeckInfo: () => DeckInfo | null;
  deckSettings: () => DeviceSettings | null;
  patchDeckSettings: (mutate: (settings: DeviceSettings) => DeviceSettings) => Promise<void>;
  /** Helligkeit übernehmen, die am Gerät oder über das Leistensymbol geändert wurde. */
  uebernehmeHelligkeit: (key: string, helligkeit: number) => void;
  renameDeck: (key: string, name: string) => Promise<void>;
  forgetDeck: (key: string) => Promise<void>;
  /** Legt ein virtuelles Deck an (Overlay statt Hardware). */
  createNetworkDeck: (payload: {
    name: string;
    columns: number;
    rows: number;
    dials: number;
  }) => Promise<void>;
  setDeckPassword: (key: string, password: string) => Promise<void>;
  createVirtualDeck: (payload: {
    name: string;
    columns: number;
    rows: number;
    dials: number;
  }) => Promise<void>;
  /** Raster eines virtuellen Decks ändern. */
  setDeckGrid: (
    key: string,
    grid: {
      columns?: number;
      rows?: number;
      dials?: number;
      tile_size?: number;
      overlay_transparent?: boolean;
      hide_empty?: boolean;
      /** Das Overlay schließt sich nach einem Klick auf eine Kachel. */
      overlay_close_on_click?: boolean;
      /** Globaler Kurzbefehl fürs Overlay. Leerer Text nimmt ihn weg. */
      overlay_hotkey?: string;
      /** Nur bei Netz-Decks: ob sie im Netz angeboten werden. */
      network_enabled?: boolean;
    },
  ) => Promise<void>;
  /** Overlay zeigen/verstecken. `null` schaltet um. */
  toggleOverlay: (key: string, visible: boolean | null) => Promise<void>;
  setView: (view: StoreState["view"]) => void;
  select: (selection: Selection | null) => void;
  bumpPreview: () => void;
  bumpTile: (pageId: string, inputType: InputType, index: number) => void;
  /** Frischt die Kacheln der aktuellen Seite auf, die dieses Plugin benutzen. */
  bumpPluginTiles: (pluginId: string) => void;
  /** Übernimmt einen gemeldeten Status, ohne die Plugin-Liste neu zu holen. */
  setPluginStatus: (pluginId: string, status: PluginInfo["status"]) => void;

  currentPage: () => Page | null;
  slotAt: (selection: Selection | null) => Slot | null;

  /** ``false``, wenn das Backend die Belegung nicht angenommen hat. */
  setSlot: (
    inputType: InputType,
    index: number,
    slot: Slot | null,
    /** Gehört zur vorigen Änderung derselben Belegung, etwa beim Tippen. */
    mergeable?: boolean,
  ) => Promise<boolean>;
  updateSelectedSlot: (mutate: (slot: Slot) => Slot) => Promise<boolean>;
  moveSlot: (from: Selection, to: Selection) => Promise<void>;

  /** Was sich zurücknehmen lässt, das Jüngste hinten. */
  undoStack: HistoryEntry[];
  redoStack: HistoryEntry[];
  undo: () => Promise<void>;
  redo: () => Promise<void>;
  /** Nach dem Ersetzen der ganzen Config passen die alten Schritte nicht mehr. */
  clearHistory: () => void;
  /**
   * Zeigt eine Stelle im Editor, auch in einem anderen Profil. Zeigt es kein
   * Deck, wechselt eines dorthin.
   */
  goTo: (
    profileId: string,
    pageId: string,
    selection: Selection | null,
    preferredDeck?: string,
  ) => Promise<boolean>;
  /** Welches Deck ein Profil zeigt oder dafür wechseln müsste. */
  deckFor: (
    profileId: string,
    preferredDeck?: string,
  ) => { deck: string; switches: boolean } | null;

  /** Zwischenablage für Belegungen — überlebt Seiten- und Ansichtswechsel. */
  clipboard: Slot | null;
  copySlot: (from: Selection) => void;
  cutSlot: (from: Selection) => Promise<void>;
  pasteSlot: (to: Selection) => Promise<void>;
  /** Passt das Kopierte auf diese Eingabeart? Steuert den Menüeintrag. */
  canPasteInto: (inputType: InputType) => boolean;

  navigate: (pageId: string) => Promise<void>;
  // ``record: false`` heißt bei diesen: nicht in den Verlauf aufnehmen.
  createPage: (name: string, parentId: string | null) => Promise<Page | null>;
  renamePage: (pageId: string, name: string, record?: boolean) => Promise<boolean>;
  /** Hängt die Seite an ``parentId`` und setzt sie dort auf ``index``. */
  movePage: (
    pageId: string,
    parentId: string | null,
    index: number,
    record?: boolean,
  ) => Promise<boolean>;
  deletePage: (pageId: string, record?: boolean) => Promise<boolean>;

  patchConfig: (mutate: (config: Config) => Config) => Promise<void>;
  /** App-Einstellungen gezielt ändern, ohne die ganze Config zu schicken. */
  patchAppSettings: (patch: { language?: "de" | "en"; update_check?: boolean }) => Promise<void>;
  /** Hintergrundbild des Touchstrips dieser Seite. */
  patchTouchWallpaper: (
    pageId: string,
    patch: Partial<TouchWallpaper>,
    record?: boolean,
  ) => Promise<boolean>;
  setPluginConfig: (pluginId: string, config: Record<string, unknown>) => Promise<void>;
  setPluginEnabled: (pluginId: string, enabled: boolean) => Promise<void>;
  reloadPlugins: () => Promise<{ neu: string[]; weg: string[]; geaendert: string[] }>;
  refreshStoreKonto: () => Promise<void>;
  setPluginOrder: (order: string[]) => Promise<void>;
  uninstallPlugin: (pluginId: string) => Promise<void>;
  installRequests: InstallRequest[];
  loadInstallRequests: () => Promise<void>;
  addInstallRequest: (request: InstallRequest) => void;
  confirmInstallRequest: (requestId: string) => Promise<void>;
  dismissInstallRequest: (requestId: string) => Promise<void>;
  refreshPlugins: () => Promise<void>;
  clearErrors: () => Promise<void>;
  pushError: (error: BackendError) => void;
}

/**
 * Das Profil des Decks, das gerade bearbeitet wird.
 *
 * Jedes Deck hat ein eigenes — deshalb reicht ``active_profile_id`` allein
 * nicht mehr aus, sobald zwei Geräte angeschlossen sind.
 */
function activeProfile(config: Config, deckKey: string): Profile | undefined {
  const profileId = config.decks?.[deckKey]?.profile_id ?? config.active_profile_id;
  return config.profiles[profileId] ?? config.profiles[config.active_profile_id];
}

/**
 * Solange noch nie ein Gerät verbunden war, steht dessen Bindung in der
 * Config unter einem leeren Schlüssel, das Deck selbst hat aber eine Kennung.
 * Danach sucht die Oberfläche überall, also bekommt die Bindung sie auch.
 */
function withDeckKeys(config: Config, decks: DeckInfo[]): Config {
  const { "": placeholder, ...known } = config.decks ?? {};
  const deck = decks.find((entry) => entry.kind === "hardware" && !known[entry.id]);
  return placeholder && deck
    ? { ...config, decks: { ...known, [deck.id]: placeholder } }
    : config;
}

// --------------------------------------------------------------------------
// Schreiben ans Backend
// --------------------------------------------------------------------------

/**
 * Eine Spur je Ziel (Kachel, Deck, Seite). Pro Spur ist höchstens ein
 * Request unterwegs; was währenddessen kommt, ersetzt den Wartenden. So
 * kommen die Werte in der richtigen Reihenfolge an, ein Regler erzeugt
 * keine Flut, und der letzte Stand wird in jedem Fall geschickt.
 */
interface Spur {
  naechste: (() => Promise<void>) | null;
  wartende: { resolve: () => void; reject: (fehler: unknown) => void }[];
  laeuft: boolean;
  uhr: number | null;
}

const spuren = new Map<string, Spur>();

/** Mindestabstand zwischen zwei Requests derselben Spur. */
const SPUR_ABSTAND_MS = 80;

/** Steigt mit jeder optimistischen Änderung an der lokalen Config. */
let lokalerStand = 0;
/** Ein Laden kam, während noch geschrieben wurde — danach nachholen. */
let ladenNachSchreiben = false;
let ladeNummer = 0;

/** Per Ereignis gemeldete Status samt dem Ladestand, zu dem sie kamen. */
const gemeldeterStatus = new Map<string, { status: PluginInfo["status"]; ladeStand: number }>();

/**
 * Legt Status, die erst während dieses Ladens gemeldet wurden, über die
 * Antwort. Ältere sind in der Antwort schon enthalten und werden vergessen.
 */
function mitGemeldetemStatus(plugins: PluginInfo[], nummer: number): PluginInfo[] {
  for (const [id, eintrag] of gemeldeterStatus) {
    if (eintrag.ladeStand < nummer) gemeldeterStatus.delete(id);
  }
  if (gemeldeterStatus.size === 0) return plugins;
  return plugins.map((p) => {
    const eintrag = gemeldeterStatus.get(p.id);
    return eintrag ? { ...p, status: eintrag.status } : p;
  });
}
let ladeUhr: number | null = null;
let ladeMitPlugins = false;
/** Wie viele Ladevorgänge mit Plugin-Liste gerade unterwegs sind. */
let vollesLaden = 0;

function geaendert(): void {
  lokalerStand += 1;
}

function schreibtNoch(): boolean {
  return spuren.size > 0;
}

function schreibe(schluessel: string, aufgabe: () => Promise<void>): Promise<void> {
  let spur = spuren.get(schluessel);
  if (!spur) {
    spur = { naechste: null, wartende: [], laeuft: false, uhr: null };
    spuren.set(schluessel, spur);
  }
  spur.naechste = aufgabe;
  const fertig = new Promise<void>((resolve, reject) => {
    spur.wartende.push({ resolve, reject });
  });
  if (!spur.laeuft && spur.uhr === null) {
    const diese = spur;
    diese.uhr = window.setTimeout(() => void abarbeiten(schluessel, diese), 0);
  }
  return fertig;
}

async function abarbeiten(schluessel: string, spur: Spur): Promise<void> {
  spur.uhr = null;
  if (spur.laeuft || !spur.naechste) return;
  const aufgabe = spur.naechste;
  const wartende = spur.wartende;
  spur.naechste = null;
  spur.wartende = [];
  spur.laeuft = true;
  try {
    await aufgabe();
    for (const w of wartende) w.resolve();
  } catch (fehler) {
    // Was jetzt lokal steht, stimmt womöglich nicht mehr. Statt einen alten
    // Schnappschuss zurückzuspielen, wird nach dem Schreiben neu geladen.
    ladenNachSchreiben = true;
    for (const w of wartende) w.reject(fehler);
  } finally {
    spur.laeuft = false;
    if (spur.naechste) {
      spur.uhr = window.setTimeout(() => void abarbeiten(schluessel, spur), SPUR_ABSTAND_MS);
    } else {
      spuren.delete(schluessel);
      if (!schreibtNoch() && ladenNachSchreiben) {
        ladenNachSchreiben = false;
        useStore.getState().ladeBald();
      }
    }
  }
}

/**
 * Eigene Änderungen, deren Meldung über den WebSocket noch aussteht.
 *
 * Das Backend meldet jede gespeicherte Belegung zurück. Für die eigene
 * neu zu laden, wäre überflüssig und überschriebe, was gerade getippt wird.
 */
const erwarteteEchos = new Map<string, number>();

function echoErwarten(schluessel: string): void {
  erwarteteEchos.set(schluessel, (erwarteteEchos.get(schluessel) ?? 0) + 1);
}

function echoVergessen(schluessel: string): void {
  const anzahl = (erwarteteEchos.get(schluessel) ?? 0) - 1;
  if (anzahl > 0) erwarteteEchos.set(schluessel, anzahl);
  else erwarteteEchos.delete(schluessel);
}

/** War diese Meldung die eigene? Zählt sie dabei ab. */
export function istEigenesEcho(schluessel: string): boolean {
  if (!erwarteteEchos.has(schluessel)) return false;
  echoVergessen(schluessel);
  return true;
}

/** Nach einem Verbindungsabriss kommen ausstehende Meldungen nie mehr an. */
export function echosVergessen(): void {
  erwarteteEchos.clear();
}

export function slotEcho(deck: string, pageId: string, inputType: string, index: number): string {
  return `slot|${deck}|${pageId}|${inputType}|${index}`;
}

export function seitenEcho(pageId: string): string {
  return `page|${pageId}`;
}

/**
 * Die Belegungen einer Eingabeart auf einer Seite. Die Infoleiste fehlt in
 * Configs aus älteren Fassungen. Nur wer schreiben will (``anlegen``), legt
 * sie an: Lesen läuft auch in Selektoren, und die dürfen nichts ändern.
 */
function belegungen(page: Page, inputType: InputType, anlegen = false): Record<string, Slot> {
  if (inputType === "key") return page.keys;
  if (inputType === "dial") return page.dials;
  if (anlegen) page.infobar ??= {};
  return page.infobar ?? {};
}

/**
 * Kann diese Belegung auf dieser Eingabeart liegen?
 *
 * Kennt die GUI die Aktion nicht, etwa weil das Plugin inzwischen
 * deaktiviert ist, steht sie nicht im Weg und lässt das Backend entscheiden.
 * Ein grundlos gesperrter Eintrag ärgert mehr als eine Fehlerkachel, die man
 * sofort wieder löschen kann.
 */
function passtAuf(plugins: PluginInfo[], slot: Slot, inputType: InputType): boolean {
  const action = plugins
    .find((p) => p.id === slot.plugin_id)
    ?.manifest.actions.find((a) => a.id === slot.action_id);
  return action ? action.inputs.includes(inputType) : true;
}

function kachelSchluessel(pageId: string, inputType: string, index: number): string {
  return `${pageId}|${inputType}|${index}`;
}

/** Versionsangabe für eine Vorschau-Adresse: global plus je Kachel. */
export function vorschauStand(
  s: Pick<StoreState, "previewVersion" | "kachelStand">,
  pageId: string,
  inputType: string,
  index: number,
): string {
  return `${s.previewVersion}.${s.kachelStand[kachelSchluessel(pageId, inputType, index)] ?? 0}`;
}

export const useStore = create<StoreState>((set, get) => ({
  ready: false,
  zuletztGeladen: 0,
  online: false,
  device: null,
  decks: [],
  activeDeck: "",
  config: null,
  version: "",
  plugins: [],
  errors: [],
  backgroundPresets: [],
  currentPageId: "",
  selection: null,
  previewVersion: 0,
  kachelStand: {},
  view: "editor",
  update: null,
  updateDialog: false,

  load: async (mitPlugins = true) => {
    const nummer = ++ladeNummer;
    const standVorher = lokalerStand;
    // Ein späteres Laden verdrängt ein früheres. Wartet noch eines mit
    // Plugin-Liste, muss das spätere sie ebenfalls holen.
    const plugins = mitPlugins || vollesLaden > 0;
    if (plugins) vollesLaden += 1;
    let state: BackendState;
    try {
      state = await api.state(plugins);
    } finally {
      if (plugins) vollesLaden -= 1;
    }
    // Ein späteres Laden ist schon unterwegs: Dessen Antwort ist die neuere.
    if (nummer !== ladeNummer) return;
    const decks = state.decks ?? [];

    // Die Config nur übernehmen, wenn lokal nichts Neueres steht. Sonst
    // spränge ein Feld auf einen älteren Stand zurück, während man tippt.
    const configSicher = standVorher === lokalerStand && !schreibtNoch();
    if (!configSicher) {
      if (schreibtNoch()) ladenNachSchreiben = true;
      else get().ladeBald();
    }

    // Das bearbeitete Deck beibehalten, solange es noch da ist — ein
    // Neuladen wegen einer Config-Änderung darf die Ansicht nicht
    // wegspringen lassen.
    const previous = get().activeDeck;
    const active =
      decks.find((deck) => deck.id === previous)?.id ??
      state.active_deck ??
      decks[0]?.id ??
      "";
    setActiveDeck(active);

    const activeInfo = decks.find((deck) => deck.id === active);
    const currentPageId =
      previous === active && get().currentPageId
        ? get().currentPageId
        : (activeInfo?.current_page_id ?? state.current_page_id);

    set({
      ready: true,
      device: activeInfo ?? state.device,
      decks,
      activeDeck: active,
      // Ein anderes Deck hat andere Tasten: Die alte Auswahl zeigte sonst
      // auf eine Taste, die es dort nicht gibt, oder auf eine fremde Belegung.
      ...(previous !== active ? { selection: null } : {}),
      ...(configSicher || !get().config
        ? { config: withDeckKeys(state.config, decks), previewVersion: get().previewVersion + 1 }
        : {}),
      version: state.version ?? "",
      ...(state.plugins ? { plugins: mitGemeldetemStatus(state.plugins, nummer) } : {}),
      zuletztGeladen: Date.now(),
      errors: state.errors,
      backgroundPresets: state.backgrounds,
      currentPageId,
    });
  },

  ladeBald: (mitPlugins = true) => {
    if (ladeUhr !== null) window.clearTimeout(ladeUhr);
    // Will einer der gesammelten Anlässe die Plugins, werden sie mitgeholt.
    ladeMitPlugins = ladeMitPlugins || mitPlugins;
    ladeUhr = window.setTimeout(() => {
      ladeUhr = null;
      const plugins = ladeMitPlugins;
      ladeMitPlugins = false;
      void get()
        .load(plugins)
        .catch(() => undefined);
    }, 150);
  },

  setDecks: (decks) => {
    const { activeDeck, config } = get();
    const aktiv = decks.find((deck) => deck.id === activeDeck);
    set(aktiv ? { decks, device: aktiv } : { decks });
    // Ein neues Deck bringt eine eigene Bindung samt Profil mit, ein
    // verschwundenes nimmt die bearbeitete Ansicht mit: beides steht nur in
    // der vollständigen Config.
    const unbekannt = decks.some((deck) => !config?.decks?.[deck.id]);
    if (!aktiv || unbekannt) get().ladeBald();
  },

  selectDeck: async (key) => {
    const deck = get().decks.find((entry) => entry.id === key);
    if (!deck) return;
    setActiveDeck(key);
    set({
      activeDeck: key,
      device: deck,
      currentPageId: deck.current_page_id,
      selection: null,
      previewVersion: get().previewVersion + 1,
    });

    // Nachfragen, auf welcher Seite das Deck *jetzt* steht: Der Stand in
    // der Deckliste ist der vom letzten Laden, und in der Zwischenzeit kann
    // am Gerät oder im Overlay geblättert worden sein. Der Editor soll
    // zeigen, was das Deck zeigt.
    try {
      const { current_page_id } = await api.pages();
      if (current_page_id && get().activeDeck === key) {
        set({ currentPageId: current_page_id });
      }
    } catch {
      /* Backend kurz weg — dann bleibt der gemerkte Stand */
    }
  },

  activeDeckInfo: () => {
    const { decks, activeDeck } = get();
    return decks.find((deck) => deck.id === activeDeck) ?? decks[0] ?? null;
  },

  deckSettings: () => {
    const { config, activeDeck } = get();
    return config?.decks?.[activeDeck]?.device ?? config?.device ?? null;
  },

  patchDeckSettings: async (mutate) => {
    const { config, activeDeck } = get();
    const current = config?.decks?.[activeDeck]?.device;
    if (!config || !current) return;

    const next = mutate(structuredClone(current));
    // Optimistisch, damit Regler flüssig bleiben. Die Geräteeinstellungen
    // ändern kein Tastenbild, die Vorschau bleibt also stehen.
    const optimistic = structuredClone(config);
    optimistic.decks[activeDeck].device = next;
    geaendert();
    set({ config: optimistic });

    const deck = activeDeck;
    try {
      await schreibe(`deck|${deck}`, async () => {
        // Geschickt wird, was beim Abschicken gilt: Bei einem Regler ist
        // das der jüngste Wert, nicht der, der die Spur geöffnet hat.
        const stand = get().config?.decks?.[deck]?.device ?? next;
        await api.updateDeck(deck, { device: stand });
      });
    } catch (error) {
      get().pushError(toError(error, "deck"));
    }
  },

  uebernehmeHelligkeit: (key, helligkeit) => {
    const { config } = get();
    const binding = config?.decks?.[key];
    // Wird gerade am Regler gezogen, gilt der Regler.
    if (!config || !binding || spuren.has(`deck|${key}`)) return;
    if (binding.device.brightness === helligkeit) return;
    // Ein Laden, das schon unterwegs ist, brächte sonst den alten Wert zurück.
    geaendert();
    set({
      config: {
        ...config,
        decks: {
          ...config.decks,
          [key]: { ...binding, device: { ...binding.device, brightness: helligkeit } },
        },
      },
    });
  },

  renameDeck: async (key, name) => {
    try {
      await api.updateDeck(key, { name });
      await get().load();
    } catch (error) {
      get().pushError(toError(error, "deck"));
    }
  },

  createVirtualDeck: async (payload) => {
    try {
      await api.createVirtualDeck(payload);
      await get().load();
    } catch (error) {
      get().pushError(toError(error, "deck"));
    }
  },

  createNetworkDeck: async (payload) => {
    try {
      await api.createNetworkDeck(payload);
      await get().load();
    } catch (error) {
      get().pushError(toError(error, "deck"));
    }
  },

  setDeckPassword: async (key, password) => {
    try {
      await api.setDeckPassword(key, password);
      set({ decks: await api.decks() });
    } catch (error) {
      get().pushError(toError(error, "deck"));
    }
  },

  setDeckGrid: async (key, grid) => {
    try {
      await api.updateDeck(key, grid);
      await get().load();
    } catch (error) {
      get().pushError(toError(error, "deck"));
    }
  },

  toggleOverlay: async (key, visible) => {
    try {
      await api.setOverlay(key, visible);
      set({ decks: await api.decks() });
    } catch (error) {
      get().pushError(toError(error, "overlay"));
    }
  },

  forgetDeck: async (key) => {
    try {
      await api.forgetDeck(key);
      await get().load();
    } catch (error) {
      get().pushError(toError(error, "deck"));
    }
  },

  setOnline: (online) => set({ online }),
  setView: (view) => set({ view }),
  select: (selection) => set({ selection }),
  bumpPreview: () => set((s) => ({ previewVersion: s.previewVersion + 1 })),
  bumpPluginTiles: (pluginId) => {
    const page = get().currentPage();
    if (!page) return;
    // Auch eine Multi-Aktion oder ein Dial-Stapel kann das Plugin enthalten,
    // deshalb wird die ganze Belegung durchsucht.
    const nadel = `"plugin_id":${JSON.stringify(pluginId)}`;
    const stand = { ...get().kachelStand };
    let geaendert = false;
    for (const [inputType, slots] of [
      ["key", page.keys],
      ["dial", page.dials],
      ["infobar", page.infobar ?? {}],
    ] as const) {
      for (const [index, slot] of Object.entries(slots)) {
        if (!JSON.stringify(slot).includes(nadel)) continue;
        const schluessel = kachelSchluessel(page.id, inputType, Number(index));
        stand[schluessel] = (stand[schluessel] ?? 0) + 1;
        geaendert = true;
      }
    }
    if (geaendert) set({ kachelStand: stand });
  },
  setPluginStatus: (pluginId, status) => {
    // Gemerkt mit dem Stand der Ladevorgänge: Ein Laden, das vor dieser
    // Meldung begann, brächte sonst den alten Status zurück.
    gemeldeterStatus.set(pluginId, { status, ladeStand: ladeNummer });
    set((s) => ({
      plugins: s.plugins.map((p) => (p.id === pluginId ? { ...p, status } : p)),
    }));
  },
  bumpTile: (pageId, inputType, index) =>
    set((s) => {
      const schluessel = kachelSchluessel(pageId, inputType, index);
      return {
        kachelStand: { ...s.kachelStand, [schluessel]: (s.kachelStand[schluessel] ?? 0) + 1 },
      };
    }),

  currentPage: () => {
    const { config, currentPageId } = get();
    if (!config) return null;
    const profile = activeProfile(config, get().activeDeck);
    if (!profile) return null;
    // Gehört die gemerkte Seite nicht zu diesem Profil — etwa direkt nach
    // einem Deckwechsel oder nach dem Löschen —, auf die Startseite
    // zurückfallen statt eine leere Ansicht zu zeigen.
    return profile.pages[currentPageId] ?? profile.pages[profile.root_page_id] ?? null;
  },

  slotAt: (selection) => {
    if (!selection) return null;
    const page = get().currentPage();
    if (!page) return null;
    return belegungen(page, selection.inputType)[String(selection.index)] ?? null;
  },

  setSlot: async (inputType, index, slot, mergeable = false) => {
    // Über ``currentPage()`` und nicht über die gemerkte ID: Nach einem
    // Deckwechsel kann die ID zu einem fremden Profil gehören — dann würde
    // hier ins Leere geschrieben.
    const page = get().currentPage();
    if (!page) return false;
    const before = belegungen(page, inputType)[String(index)] ?? null;
    if (!before && !slot) return true;
    return changeSlots("slot", page.id, [{ inputType, index, before, after: slot }], mergeable);
  },

  updateSelectedSlot: async (mutate) => {
    const { selection } = get();
    const slot = get().slotAt(selection);
    if (!selection || !slot) return false;
    return get().setSlot(
      selection.inputType,
      selection.index,
      mutate(structuredClone(slot)),
      true,
    );
  },

  moveSlot: async (from, to) => {
    if (from.inputType === to.inputType && from.index === to.index) return;
    const page = get().currentPage();
    const source = get().slotAt(from);
    if (!page || !source) return;
    const target = get().slotAt(to);
    // Getauscht wird nur, wenn beide Belegungen an der neuen Stelle laufen.
    // Sonst läge ein Ordner auf einem Dial oder eine Lautstärke auf einer Taste.
    if (!passtAuf(get().plugins, source, to.inputType)) return;
    if (target && !passtAuf(get().plugins, target, from.inputType)) return;

    // Tauschen statt überschreiben — beim Umsortieren die freundlichere Geste.
    // Scheitert eine Hälfte, lädt die Schreibspur den echten Stand nach.
    await changeSlots("slotMoved", page.id, [
      { ...to, before: target, after: source },
      { ...from, before: source, after: target },
    ]);
    set({ selection: to });
  },

  undoStack: [],
  redoStack: [],
  undo: () => stepHistory("undo"),
  redo: () => stepHistory("redo"),
  clearHistory: () => set({ undoStack: [], redoStack: [] }),

  goTo: async (profileId, pageId, selection, preferredDeck) => {
    const target = get().deckFor(profileId, preferredDeck);
    const { config } = get();
    if (!config || !target || !config.profiles[profileId]?.pages[pageId]) {
      get().pushError(toError(new Error(i18n.t("history.gone")), "editor"));
      return false;
    }
    set({ view: "editor" });
    if (target.deck !== get().activeDeck) await get().selectDeck(target.deck);
    if (target.switches) {
      try {
        await api.updateDeck(target.deck, { profile_id: profileId });
      } catch (error) {
        get().pushError(toError(error, "deck"));
        return false;
      }
      // Gleich hier eintragen: Das Nachladen kommt erst mit der Meldung des
      // Backends, und bis dahin zeigte der Editor noch das alte Profil.
      const fresh = get().config;
      const binding = fresh?.decks?.[target.deck];
      if (fresh && binding) {
        geaendert();
        set({
          config: {
            ...fresh,
            decks: { ...fresh.decks, [target.deck]: { ...binding, profile_id: profileId } },
          },
        });
      }
    }
    if (get().currentPageId !== pageId) await get().navigate(pageId);
    // Nach einem Profilwechsel meldet das Backend erst noch dessen letzte
    // Seite. Darum steht die Seite hier noch einmal.
    set({ currentPageId: pageId, selection });
    return true;
  },

  deckFor: (profileId, preferredDeck) => {
    const { config, decks, activeDeck } = get();
    if (!config) return null;
    const shown = (key: string) =>
      (config.decks?.[key]?.profile_id ?? config.active_profile_id) === profileId;
    const known = (key: string | undefined): key is string =>
      key !== undefined && decks.some((deck) => deck.id === key);
    const order = [preferredDeck, activeDeck, ...decks.map((deck) => deck.id)].filter(known);
    const showing = order.find(shown);
    if (showing !== undefined) return { deck: showing, switches: false };
    return order.length ? { deck: order[0], switches: true } : null;
  },

  clipboard: null,

  copySlot: (from) => {
    const slot = get().slotAt(from);
    // Kopie ablegen, nicht die Referenz: Sonst würde jede spätere Änderung
    // an der Quellkachel auch das Kopierte verändern.
    if (slot) set({ clipboard: structuredClone(slot) });
  },

  cutSlot: async (from) => {
    const slot = get().slotAt(from);
    if (!slot) return;
    set({ clipboard: structuredClone(slot) });
    // Erst kopieren, dann löschen — scheitert das Backend, liegt die
    // Belegung wenigstens noch in der Zwischenablage.
    await get().setSlot(from.inputType, from.index, null);
  },

  pasteSlot: async (to) => {
    const { clipboard } = get();
    if (!clipboard || !get().canPasteInto(to.inputType)) return;
    // Auch hier klonen, damit mehrfaches Einfügen keine Kacheln koppelt.
    await get().setSlot(to.inputType, to.index, structuredClone(clipboard));
    set({ selection: to });
  },

  canPasteInto: (inputType) => {
    const { clipboard, plugins } = get();
    if (!clipboard) return false;
    return passtAuf(plugins, clipboard, inputType);
  },

  navigate: async (pageId) => {
    set({ currentPageId: pageId, selection: null });
    try {
      await api.navigate(pageId);
    } catch (error) {
      get().pushError(toError(error, "navigate"));
    }
    set((s) => ({ previewVersion: s.previewVersion + 1 }));
  },

  createPage: async (name, parentId) => {
    let page: Page;
    try {
      page = await api.createPage(name, parentId);
    } catch (error) {
      get().pushError(toError(error, "pages"));
      return null;
    }
    const config = get().config;
    if (config) {
      const profile = activeProfile(config, get().activeDeck);
      if (profile) profile.pages[page.id] = page;
      geaendert();
      set({ config: { ...config } });
      const created: DeletedPages = {
        pageId: page.id,
        pages: [structuredClone(page)],
        references: [],
      };
      record("pageCreated", {
        undo: () => get().deletePage(page.id, false),
        redo: () => restorePages(created),
      });
    }
    return page;
  },

  renamePage: async (pageId, name, recorded = true) => {
    const before = get().config && activeProfile(get().config!, get().activeDeck)?.pages[pageId]?.name;
    try {
      await api.updatePage(pageId, { name });
    } catch (error) {
      get().pushError(toError(error, "pages"));
      return false;
    }
    const config = get().config;
    if (config) {
      const page = activeProfile(config, get().activeDeck)?.pages[pageId];
      if (page) page.name = name;
      geaendert();
      set({ config: { ...config }, previewVersion: get().previewVersion + 1 });
    }
    if (recorded && typeof before === "string") {
      record("pageRenamed", {
        undo: () => get().renamePage(pageId, before, false),
        redo: () => get().renamePage(pageId, name, false),
      });
    }
    return true;
  },

  movePage: async (pageId, parentId, index, recorded = true) => {
    const previous = get().config;
    if (!previous) return false;
    // Festhalten: Wird während der Anfrage das Deck gewechselt, gehört die
    // Antwort trotzdem zu diesem.
    const deck = get().activeDeck;

    // Optimistisch: Das Backend rechnet die ``order``-Werte ohnehin neu und
    // schickt sie zurück — bis dahin soll die Zeile aber sofort dort stehen,
    // wo sie hingezogen wurde, statt kurz zurückzuspringen.
    const config = structuredClone(previous);
    const profile = activeProfile(config, get().activeDeck);
    const page = profile?.pages[pageId];
    if (!page) return false;
    const before = { parentId: page.parent_id, index: pagePosition(profile, pageId) };

    const siblings = Object.values(profile.pages)
      .filter((p) => p.parent_id === parentId && p.id !== pageId)
      .sort((a, b) => (a.order ?? 0) - (b.order ?? 0));
    page.parent_id = parentId;
    siblings.splice(Math.max(0, Math.min(index, siblings.length)), 0, page);
    siblings.forEach((sibling, position) => {
      sibling.order = position;
    });
    geaendert();
    set({ config });

    try {
      const { pages } = await api.movePage(pageId, parentId, index);
      const fresh = get().config;
      if (fresh) {
        const profileNow = activeProfile(fresh, deck);
        // Nur die Lage übernehmen. Ganze Seiten zu ersetzen, verwürfe
        // Kachel-Änderungen, die noch auf dem Weg ins Backend sind.
        if (profileNow) {
          for (const [id, neu] of Object.entries(pages)) {
            const seite = profileNow.pages[id];
            if (seite) {
              seite.parent_id = neu.parent_id;
              seite.order = neu.order;
            }
          }
        }
        geaendert();
        set({ config: { ...fresh }, previewVersion: get().previewVersion + 1 });
      }
    } catch (error) {
      get().pushError(toError(error, "pages"));
      get().ladeBald();
      return false;
    }
    if (recorded) {
      record("pageMoved", {
        undo: () => get().movePage(pageId, before.parentId, before.index, false),
        redo: () => get().movePage(pageId, parentId, index, false),
      });
    }
    return true;
  },

  deletePage: async (pageId, recorded = true) => {
    const stand = get().config;
    const vorher = stand && structuredClone(activeProfile(stand, get().activeDeck));
    let deleted: string[];
    try {
      ({ deleted } = await api.deletePage(pageId));
    } catch (error) {
      get().pushError(toError(error, "pages"));
      return false;
    }
    if (recorded && vorher) {
      const branch = deletedPages(vorher, pageId, deleted);
      record("pageDeleted", {
        undo: () => restorePages(branch),
        redo: () => get().deletePage(pageId, false),
      });
    }
    const config = get().config;
    if (config) {
      const profile = activeProfile(config, get().activeDeck);
      for (const id of deleted) delete profile?.pages[id];
      geaendert();
      set({ config: { ...config } });
    }
    if (deleted.includes(get().currentPageId) && config) {
      const root = activeProfile(config, get().activeDeck)?.root_page_id;
      if (root) await get().navigate(root);
    }
    return true;
  },

  patchConfig: async (mutate) => {
    const config = get().config;
    if (!config) return;
    const next = mutate(structuredClone(config));
    geaendert();
    set({ config: next, previewVersion: get().previewVersion + 1 });
    try {
      await api.putConfig(next);
    } catch (error) {
      get().pushError(toError(error, "config"));
      get().ladeBald();
    }
  },

  patchAppSettings: async (patch) => {
    const config = get().config;
    if (!config) return;
    const optimistic = structuredClone(config);
    Object.assign(optimistic.app, patch);
    geaendert();
    set({ config: optimistic, previewVersion: get().previewVersion + 1 });
    try {
      await api.patchAppSettings(patch);
    } catch (error) {
      get().pushError(toError(error, "config"));
      get().ladeBald();
    }
  },

  patchTouchWallpaper: async (pageId, patch, recorded = true) => {
    const config = get().config;
    if (!config) return false;
    const profile = activeProfile(config, get().activeDeck);
    const page = profile?.pages[pageId];
    if (!page) return false;

    const before = page.touch_wallpaper;
    const next = { ...before, ...patch };
    if (recorded) {
      const show = async (paper: TouchWallpaper) =>
        (await get().goTo(profile.id, pageId, null)) &&
        (await get().patchTouchWallpaper(pageId, paper, false));
      record(
        "wallpaper",
        { undo: () => show(before), redo: () => show(next) },
        `wallpaper|${pageId}|${Object.keys(patch).join()}`,
      );
    }
    const optimistic = structuredClone(config);
    const deck = get().activeDeck;
    const target = activeProfile(optimistic, deck)?.pages[pageId];
    if (target) target.touch_wallpaper = next;
    geaendert();
    set({ config: optimistic, previewVersion: get().previewVersion + 1 });

    const echo = seitenEcho(pageId);
    try {
      await schreibe(echo, async () => {
        echoErwarten(echo);
        try {
          await api.updatePage(pageId, { touch_wallpaper: next }, deck);
        } catch (error) {
          echoVergessen(echo);
          throw error;
        }
      });
      return true;
    } catch (error) {
      get().pushError(toError(error, "pages"));
      return false;
    }
  },

  setPluginConfig: async (pluginId, pluginConfig) => {
    await api.putPluginConfig(pluginId, pluginConfig);
    set((s) => ({
      plugins: s.plugins.map((p) =>
        p.id === pluginId ? { ...p, config: pluginConfig } : p,
      ),
      previewVersion: s.previewVersion + 1,
    }));
  },

  setPluginEnabled: async (pluginId, enabled) => {
    try {
      await api.setPluginEnabled(pluginId, enabled);
      await get().load();
    } catch (error) {
      get().pushError(toError(error, "plugins"));
    }
  },

  reloadPlugins: async () => {
    const ergebnis = await api.reloadPlugins();
    await get().load();
    return ergebnis;
  },

  storeKonto: null,

  refreshUpdate: async () => {
    try {
      set({ update: await api.update() });
    } catch {
      // Während der Installation startet das Backend neu und antwortet kurz
      // nicht. Der letzte Stand bleibt stehen, bis es wieder da ist.
    }
  },

  refreshStoreKonto: async () => {
    try {
      set({ storeKonto: await api.storeAccount() });
    } catch {
      // Der Store kann aus sein oder nicht erreichbar — beides ist kein
      // Grund, in der Oberfläche einen Fehler zu zeigen. Die eigenen
      // Plugins stehen auch ohne ihn.
      set({ storeKonto: null });
    }
  },

  installRequests: [],

  loadInstallRequests: async () => {
    try {
      set({ installRequests: await api.installRequests() });
    } catch {
      /* Backend kurz weg */
    }
  },

  addInstallRequest: (request) =>
    set((s) =>
      s.installRequests.some((r) => r.id === request.id)
        ? s
        : { installRequests: [...s.installRequests, request] },
    ),

  confirmInstallRequest: async (requestId) => {
    try {
      await api.confirmInstallRequest(requestId);
      await get().load();
    } catch (error) {
      get().pushError(toError(error, "install"));
    }
    set((s) => ({ installRequests: s.installRequests.filter((r) => r.id !== requestId) }));
  },

  dismissInstallRequest: async (requestId) => {
    await api.dismissInstallRequest(requestId).catch(() => undefined);
    set((s) => ({ installRequests: s.installRequests.filter((r) => r.id !== requestId) }));
  },

  uninstallPlugin: async (pluginId) => {
    try {
      await api.uninstallPlugin(pluginId);
      await get().load();
    } catch (error) {
      get().pushError(toError(error, "uninstall"));
    }
  },

  setPluginOrder: async (order) => {
    // Optimistisch umsortieren, damit das Ziehen sofort sichtbar wird.
    const position = new Map(order.map((id, i) => [id, i]));
    set((s) => ({
      plugins: [...s.plugins].sort(
        (a, b) => (position.get(a.id) ?? 999) - (position.get(b.id) ?? 999),
      ),
    }));
    try {
      await api.setPluginOrder(order);
    } catch (error) {
      get().pushError(toError(error, "plugin_order"));
      await get().refreshPlugins();
    }
  },

  /** Nur die Plugin-Liste neu holen — für Statuswechsel, ohne alles zu laden. */
  refreshPlugins: async () => {
    try {
      set({ plugins: await api.plugins() });
    } catch {
      /* Backend kurz weg — der nächste Versuch holt es nach */
    }
  },

  clearErrors: async () => {
    try {
      await api.clearErrors();
      set({ errors: [] });
    } catch (error) {
      get().pushError(toError(error, "errors"));
    }
  },

  pushError: (error) =>
    set((s) => {
      // Wiederholt sich derselbe Fehler, schickt das Backend denselben
      // Eintrag mit erhöhtem Zähler — dann ersetzen statt anhängen, sonst
      // stapeln sich identische Zeilen mit 1×, 2×, 3× …
      const index = s.errors.findIndex(
        (e) => e.plugin_id === error.plugin_id && e.message === error.message,
      );
      if (index >= 0) {
        const errors = [...s.errors];
        errors[index] = error;
        return { errors };
      }
      return { errors: [...s.errors, error].slice(-50) };
    }),
}));

// --------------------------------------------------------------------------
// Verlauf
// --------------------------------------------------------------------------

type Way = Pick<HistoryEntry, "undo" | "redo">;

/**
 * Nimmt eine Änderung am bearbeiteten Deck in den Verlauf auf.
 *
 * Setzt sie die vorige fort (gleicher ``mergeKey``, kurz danach), bleibt es
 * bei einem Schritt: Zurück führt er an den ersten Stand, vor an den letzten.
 */
function record(label: HistoryLabel, way: Way, mergeKey?: string): HistoryEntry | null {
  const { config, activeDeck, undoStack, redoStack } = useStore.getState();
  const profile = config && activeProfile(config, activeDeck);
  if (!profile) return null;
  const last = undoStack.at(-1);
  const time = Date.now();
  if (
    last &&
    mergeKey &&
    last.mergeKey === mergeKey &&
    last.profileId === profile.id &&
    redoStack.length === 0 &&
    time - last.time < MERGE_MS
  ) {
    const merged = { ...last, time, redo: way.redo };
    useStore.setState({ undoStack: [...undoStack.slice(0, -1), merged] });
    return null;
  }
  const entry = { label, deck: activeDeck, profileId: profile.id, mergeKey, time, ...way };
  useStore.setState({ undoStack: [...undoStack, entry].slice(-HISTORY_LENGTH), redoStack: [] });
  return entry;
}

/** Ändert Belegungen einer Seite als einen Schritt. */
async function changeSlots(
  label: HistoryLabel,
  pageId: string,
  changes: SlotChange[],
  mergeable = false,
): Promise<boolean> {
  const { config, activeDeck } = useStore.getState();
  const profile = config && activeProfile(config, activeDeck);
  if (!profile) return false;

  const write = async (side: "before" | "after") => {
    const deck = useStore.getState().activeDeck;
    const done = await Promise.all(
      changes.map((c) => writeSlot(deck, pageId, c.inputType, c.index, c[side])),
    );
    return done.every(Boolean);
  };
  // Beim Verschieben steht das Ziel vorn und die Herkunft hinten.
  const show = async (side: "before" | "after") => {
    const { inputType, index } = side === "after" ? changes[0] : changes[changes.length - 1];
    return (
      (await useStore.getState().goTo(profile.id, pageId, { inputType, index }, activeDeck)) &&
      (await write(side))
    );
  };

  const { inputType, index } = changes[0];
  const entry = record(
    label,
    { undo: () => show("before"), redo: () => show("after") },
    mergeable ? `slot|${pageId}|${inputType}|${index}` : undefined,
  );
  if (await write("after")) return true;
  // Was das Backend abgelehnt hat, gibt es nicht zurückzunehmen.
  if (entry) {
    useStore.setState((s) => ({ undoStack: s.undoStack.filter((e) => e !== entry) }));
  }
  return false;
}

/** Schreibt eine Belegung, ohne sie im Verlauf festzuhalten. */
async function writeSlot(
  deck: string,
  pageId: string,
  inputType: InputType,
  index: number,
  slot: Slot | null,
): Promise<boolean> {
  const { config, bumpTile, pushError } = useStore.getState();
  const page = config && activeProfile(config, deck)?.pages[pageId];
  if (!page) return false;

  const mapping = belegungen(page, inputType, true);
  if (slot) mapping[String(index)] = slot;
  else delete mapping[String(index)];
  geaendert();
  useStore.setState({ config: { ...config } });

  // Deck und Seite stehen fest, bevor geschickt wird: Bis die Spur dran
  // ist, kann der Editor schon woanders stehen.
  const echo = slotEcho(deck, pageId, inputType, index);
  try {
    await schreibe(echo, async () => {
      echoErwarten(echo);
      try {
        await api.putSlot(pageId, inputType, index, slot, deck);
      } catch (error) {
        echoVergessen(echo);
        throw error;
      }
      // Erst jetzt neu zeichnen lassen: Vorher lieferte das Backend
      // noch das alte Bild.
      bumpTile(pageId, inputType, index);
    });
    return true;
  } catch (error) {
    pushError(toError(error, "slot"));
    return false;
  }
}

/** Holt einen gelöschten Zweig zurück, samt den Tasten, die dorthin führten. */
async function restorePages(branch: DeletedPages): Promise<boolean> {
  const { activeDeck, pushError, goTo } = useStore.getState();
  let pages: Record<string, Page>;
  try {
    ({ pages } = await api.restorePages(branch.pageId, branch.pages));
  } catch (error) {
    pushError(toError(error, "pages"));
    return false;
  }
  const { config } = useStore.getState();
  const profile = config && activeProfile(config, activeDeck);
  if (!profile) return false;
  for (const [id, page] of Object.entries(pages)) {
    const known = profile.pages[id];
    // Wie beim Verschieben: Von den übrigen Seiten zählt nur die Lage.
    if (known) Object.assign(known, { parent_id: page.parent_id, order: page.order });
    else profile.pages[id] = page;
  }
  geaendert();
  useStore.setState({ config: { ...config } });
  await Promise.all(
    branch.references.map((r) =>
      writeSlot(activeDeck, r.pageId, r.inputType, r.index, structuredClone(r.slot)),
    ),
  );
  return goTo(profile.id, branch.pageId, null, activeDeck);
}

/** Schritte laufen nacheinander, auch wenn die Tasten schneller kommen. */
let historyQueue: Promise<void> = Promise.resolve();

function stepHistory(way: "undo" | "redo"): Promise<void> {
  historyQueue = historyQueue.then(() => runStep(way)).catch(() => undefined);
  return historyQueue;
}

async function runStep(way: "undo" | "redo"): Promise<void> {
  const [from, to] =
    way === "undo" ? (["undoStack", "redoStack"] as const) : (["redoStack", "undoStack"] as const);
  const state = useStore.getState();
  const entry = state[from].at(-1);
  if (!entry) return;
  useStore.setState((s) => ({ ...s, [from]: s[from].filter((e) => e !== entry) }));

  // Seitenbefehle wirken auf das bearbeitete Deck, also muss es das Profil
  // der Änderung zeigen. Ihre Startseite gibt es in jedem Fall.
  const profile = state.config?.profiles[entry.profileId];
  const shown = state.deckFor(entry.profileId, entry.deck);
  const here = shown && !shown.switches && shown.deck === state.activeDeck;
  if (!here && !(await state.goTo(entry.profileId, profile?.root_page_id ?? "", null, entry.deck))) {
    return;
  }
  if (!(await entry[way]())) return;
  // Ohne Zeitstempel, damit die nächste Eingabe einen eigenen Schritt anfängt.
  useStore.setState((s) => ({ ...s, [to]: [...s[to], { ...entry, time: 0 }] }));
}

export function toError(error: unknown, source: string): BackendError {
  return {
    plugin_id: "",
    message: error instanceof Error ? error.message : String(error),
    level: "error",
    source,
    time: Date.now() / 1000,
  };
}
