/**
 * Zugriff auf das lokale Backend.
 *
 * Absolute Basis-URL statt Vite-Proxy: derselbe Code läuft damit im
 * Browser (Dev-Server auf 5173), im Tauri-Fenster und im gebauten Build,
 * ohne Sonderfälle.
 */

import type {
  AppSettings,
  InstallRequest,
  AutostartStatus,
  BackendError,
  BackendState,
  Config,
  DeckInfo,
  DeviceSettings,
  InputStatus,
  Page,
  PluginInfo,
  ProfileInfo,
  ProgramInfo,
  ScreensaverEntry,
  SessionCapabilities,
  Slot,
  StoreAccount,
  StoreBewertung,
  StoreLoginStart,
  StoreUpdate,
  StoreMinePlugin,
  StorePlugin,
  StoreUser,
  StoreUploadResult,
  StoreWarnung,
  TouchWallpaper,
  UpdateStatus,
  WallpaperEntry,
} from "../types";
import i18n from "../i18n";

const DEFAULT_BASE = "http://127.0.0.1:8770";

/** Ports, unter denen *nicht* das Backend, sondern der Vite-Dev-Server läuft. */
const DEV_SERVER_PORTS = new Set(["5173", "5174", "4173"]);

function resolveBase(): string {
  const configured = import.meta.env.VITE_BACKEND_URL as string | undefined;
  if (configured) return configured;

  // Wird die GUI vom Backend selbst ausgeliefert, ist dessen Origin per
  // Definition die richtige Adresse — auch wenn der Port abweicht.
  if (typeof window !== "undefined" && window.location.protocol.startsWith("http")) {
    const { port, origin } = window.location;
    if (!DEV_SERVER_PORTS.has(port)) return origin;
  }
  return DEFAULT_BASE;
}

export const API_BASE: string = resolveBase();

/**
 * Set der fest eingebauten Symbole — Ordner, Zurück, Menü und was die
 * Anwendung sonst von sich aus zeichnet.
 *
 * Bewusst keine Einstellung: Diese Symbole gehören zum Programm, nicht zur
 * Belegung. Hochgeladene Iconsets sind für die Kacheln da und werden je
 * Belegung in der Icon-Auswahl gewählt. Das Backend hält denselben Wert in
 * `services.icons.SYSTEM_ICONSET`.
 */
export const SYSTEM_ICONSET = "iconset-tabler";

/**
 * Das Deck, das die GUI gerade bearbeitet.
 *
 * Seiten, Belegungen und Vorschauen gibt es je Gerät — jedes Deck hat sein
 * eigenes Profil. Statt diese Kennung durch jeden einzelnen Aufruf zu
 * reichen, steht sie hier: Die Oberfläche bearbeitet immer genau ein Deck,
 * und der Store setzt sie beim Umschalten.
 */
let activeDeck = "";

export function setActiveDeck(key: string): void {
  activeDeck = key ?? "";
}

export function getActiveDeck(): string {
  return activeDeck;
}

/**
 * Hängt ein Deck an eine Adresse — als erster oder weiterer Parameter.
 *
 * Ohne Angabe das aktive. Wer erst später schickt, gibt das Deck mit: Bis
 * dahin kann der Editor schon auf ein anderes umgeschaltet haben.
 */
function withDeck(path: string, deck: string = activeDeck): string {
  if (!deck) return path;
  const separator = path.includes("?") ? "&" : "?";
  return `${path}${separator}deck=${encodeURIComponent(deck)}`;
}

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  // Bei einem Formular *keinen* Content-Type setzen: Den bestimmt der Browser
  // selbst und hängt die Grenze der Mehrteil-Nachricht an. Wer ihn von Hand
  // auf application/json setzt, schickt eine Nachricht, die auf der anderen
  // Seite niemand zerlegen kann — und der Server sieht ein leeres Formular.
  const istFormular = init?.body instanceof FormData;

  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      headers: istFormular
        ? { ...(init?.headers ?? {}) }
        : { "Content-Type": "application/json", ...(init?.headers ?? {}) },
      ...init,
    });
  } catch {
    throw new ApiError(i18n.t("errors.backendUnreachable", { url: API_BASE }), 0);
  }

  if (!response.ok) {
    let detail = response.statusText;
    try {
      detail = detailText(await response.json()) || detail;
    } catch {
      /* Antwort war kein JSON — Statustext genügt */
    }
    throw new ApiError(String(detail), response.status);
  }

  if (response.status === 204) return undefined as T;
  const text = await response.text();
  return (text ? JSON.parse(text) : undefined) as T;
}

export const api = {
  state: (mitPlugins = true) =>
    request<BackendState>(mitPlugins ? "/api/state" : "/api/state?plugins=false"),

  /** Ganze Config ersetzen — nur für den Import gedacht. */
  putConfig: (config: Config) =>
    request<Config>("/api/config", { method: "PUT", body: JSON.stringify(config) }),

  /**
   * App-Einstellungen gezielt ändern.
   *
   * Statt die ganze Config zurückzuschicken: Deren Stand ist womöglich
   * älter als das, was inzwischen am Gerät oder von einem anderen Fenster
   * aus passiert ist — das würde sonst stillschweigend überschrieben.
   */
  patchAppSettings: (patch: { language?: string; update_check?: boolean }) =>
    request<AppSettings>("/api/config/app", {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),

  setBrightness: (value: number) =>
    request<{ brightness: number }>(withDeck("/api/device/brightness"), {
      method: "POST",
      body: JSON.stringify({ value }),
    }),

  reconnect: () =>
    request<{ ok: boolean }>(withDeck("/api/device/reconnect"), { method: "POST" }),

  // -- Decks --------------------------------------------------------------

  decks: () => request<DeckInfo[]>("/api/decks"),

  updateDeck: (
    key: string,
    patch: {
      name?: string;
      order?: number;
      profile_id?: string;
      device?: DeviceSettings;
      columns?: number;
      rows?: number;
      dials?: number;
      tile_size?: number;
      overlay_transparent?: boolean;
      hide_empty?: boolean;
      overlay_close_on_click?: boolean;
    },
  ) =>
    request<DeckInfo>(`/api/decks/${encodeURIComponent(key)}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),

  // -- Profile ---------------------------------------------------------
  //
  // Ein Profil ist ein eigener Satz Seiten. Welches ein Deck zeigt, steht
  // an der Deck-Bindung; gewechselt wird deshalb über ``updateDeck``.

  profiles: () =>
    request<{ profiles: ProfileInfo[] }>("/api/profiles").then((a) => a.profiles),

  /** Installierte Programme, aus den Menüeinträgen des Systems. */
  programs: () =>
    request<{ programs: ProgramInfo[] }>("/api/programs").then((a) => a.programs),

  createProfile: (name: string, copyFrom = "") =>
    request<{ profile: { id: string; name: string } }>("/api/profiles", {
      method: "POST",
      body: JSON.stringify({ name, copy_from: copyFrom }),
    }),

  renameProfile: (id: string, name: string) =>
    request<{ ok: boolean }>(`/api/profiles/${encodeURIComponent(id)}`, {
      method: "PATCH",
      body: JSON.stringify({ name }),
    }),

  /** Bei welchen Programmen dieses Profil von selbst nach vorn kommt. */
  setProfileApps: (id: string, apps: string[]) =>
    request<{ ok: boolean }>(`/api/profiles/${encodeURIComponent(id)}`, {
      method: "PATCH",
      body: JSON.stringify({ auto_apps: apps }),
    }),

  /** Läuft die Automatik, und welches Fenster hat sie zuletzt gesehen? */
  smartProfileStatus: () =>
    request<{ available: boolean; reason: string; window: { app: string; title: string } }>(
      "/api/profiles/automatik",
    ),

  deleteProfile: (id: string) =>
    request<{ ok: boolean; moved: string[] }>(
      `/api/profiles/${encodeURIComponent(id)}`,
      { method: "DELETE" },
    ),

  /** Legt ein virtuelles Deck an — ein Overlay statt Hardware. */
  createVirtualDeck: (payload: {
    name: string;
    columns: number;
    rows: number;
    dials: number;
  }) =>
    request<DeckInfo>("/api/decks/virtual", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  /** Legt ein Netz-Deck an — bedient wird es im Browser eines anderen Rechners. */
  createNetworkDeck: (payload: {
    name: string;
    columns: number;
    rows: number;
    dials: number;
  }) =>
    request<DeckInfo>("/api/decks/network", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  /** Passwort eines Netz-Decks setzen. Leer entfernt es und sperrt das Deck. */
  setDeckPassword: (key: string, password: string) =>
    request<{ has_password: boolean; urls: string[] }>(
      `/api/decks/${encodeURIComponent(key)}/password`,
      { method: "POST", body: JSON.stringify({ password }) },
    ),

  /** Overlay zeigen, verstecken oder umschalten (`visible: null`). */
  setOverlay: (key: string, visible: boolean | null, atCursor = true) =>
    request<{ visible: boolean }>(`/api/decks/${encodeURIComponent(key)}/overlay`, {
      method: "POST",
      body: JSON.stringify({ visible, at_cursor: atCursor }),
    }),

  /** Bindung eines nicht mehr vorhandenen Decks entfernen. */
  forgetDeck: (key: string) =>
    request<{ forgotten: string }>(`/api/decks/${encodeURIComponent(key)}`, {
      method: "DELETE",
    }),

  // -- Schriften und Eingabe ----------------------------------------------

  fonts: () => request<string[]>("/api/fonts"),

  inputStatus: () => request<InputStatus>("/api/input/status"),

  // -- Bildschirmschoner --------------------------------------------------

  screensavers: () => request<ScreensaverEntry[]>("/api/screensavers"),

  /** Zeigt, wie der Schoner nach dem Zerschneiden auf dem Deck ankommt. */
  screensaverPreviewUrl: (source: string) =>
    API_BASE +
    withDeck(`/api/screensavers/preview?source=${encodeURIComponent(source)}`),

  testScreensaver: () =>
    request<{ ok: boolean }>(withDeck("/api/screensavers/test"), { method: "POST" }),

  // -- Touchstrip-Hintergrundbild -----------------------------------------

  wallpapers: () => request<WallpaperEntry[]>("/api/wallpapers"),

  /**
   * Vorschau des Streifens. Einpassung und Deckkraft stehen in der URL —
   * damit lädt der Browser bei jeder Änderung ein neues Bild statt das
   * gecachte zu zeigen, und die Vorschau rechnet beides schon mit ein.
   */
  wallpaperPreviewUrl: (source: string, fit: string, opacity: number) =>
    API_BASE +
    withDeck(
      `/api/wallpapers/preview?source=${encodeURIComponent(source)}` +
        `&fit=${encodeURIComponent(fit)}&opacity=${opacity}`,
    ),

  // -- Autostart ----------------------------------------------------------

  update: () => request<UpdateStatus>("/api/update"),

  checkUpdate: () => request<UpdateStatus>("/api/update/check", { method: "POST" }),

  /** Kehrt zurück, sobald die Installation läuft. Danach startet das Backend neu. */
  installUpdate: (version: string) =>
    request<UpdateStatus>("/api/update/install", {
      method: "POST",
      body: JSON.stringify({ version }),
    }),

  dismissUpdate: () => request<UpdateStatus>("/api/update/dismiss", { method: "POST" }),

  autostart: () => request<AutostartStatus>("/api/autostart"),

  /** Wirkt erst beim nächsten Login — der laufende Dienst bleibt unberührt. */
  setAutostart: (enabled: boolean) =>
    request<AutostartStatus>("/api/autostart", {
      method: "POST",
      body: JSON.stringify({ enabled }),
    }),

  // -- Seiten -------------------------------------------------------------

  pages: () =>
    request<{
      deck: string;
      profile_id: string;
      root_page_id: string;
      current_page_id: string;
      pages: Record<string, Page>;
    }>(withDeck("/api/pages")),

  createPage: (name: string, parentId: string | null) =>
    request<Page>(withDeck("/api/pages"), {
      method: "POST",
      body: JSON.stringify({ name, parent_id: parentId }),
    }),

  updatePage: (
    pageId: string,
    patch: { name?: string; parent_id?: string; touch_wallpaper?: TouchWallpaper },
    deck?: string,
  ) =>
    request<Page>(withDeck(`/api/pages/${pageId}`, deck), {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),

  /** Neue Position: Elternteil + Index unter den Geschwistern (beides immer). */
  movePage: (pageId: string, parentId: string | null, index: number) =>
    request<{ pages: Record<string, Page> }>(withDeck(`/api/pages/${pageId}/move`), {
      method: "POST",
      body: JSON.stringify({ parent_id: parentId, index }),
    }),

  deletePage: (pageId: string) =>
    request<{ deleted: string[] }>(withDeck(`/api/pages/${pageId}`), {
      method: "DELETE",
    }),

  /** Holt gelöschte Seiten mit ihren alten Kennungen zurück. */
  restorePages: (pageId: string, pages: Page[]) =>
    request<{ pages: Record<string, Page> }>(withDeck("/api/pages/restore"), {
      method: "POST",
      body: JSON.stringify({ page_id: pageId, pages }),
    }),

  navigate: (pageId: string) =>
    request<{ current_page_id: string }>(withDeck(`/api/navigate/${pageId}`), {
      method: "POST",
    }),

  // -- Belegungen ---------------------------------------------------------

  putSlot: (
    pageId: string,
    inputType: string,
    index: number,
    slot: Slot | null,
    deck?: string,
  ) =>
    request<{ ok: boolean }>(
      withDeck(`/api/pages/${pageId}/slots/${inputType}/${index}`, deck),
      {
        method: "PUT",
        body: JSON.stringify({ slot }),
      },
    ),

  triggerSlot: (pageId: string, inputType: string, index: number) =>
    request<{ ok: boolean }>(
      withDeck(`/api/pages/${pageId}/slots/${inputType}/${index}/trigger`),
      { method: "POST" },
    ),

  /** Dial-Stack weiterschalten — dasselbe wie langes Drücken am Gerät. */
  cycleStack: (pageId: string, index: number) =>
    request<{ stack_index: number }>(
      withDeck(`/api/pages/${pageId}/slots/dial/${index}/cycle`),
      { method: "POST" },
    ),

  // -- Plugins ------------------------------------------------------------

  plugins: () => request<PluginInfo[]>("/api/plugins"),

  /** Symbol eines Plugins — nur aufrufen, wenn `has_icon` gesetzt ist. */
  /*
   * ``version`` steht nur in der Adresse, das Backend liest sie gar nicht.
   * Sie hängt dort, damit eine neue Fassung auch eine neue Adresse bekommt:
   * Ein Bild, das der Browser schon geladen hat, tauscht er von sich aus
   * nicht mehr aus — auch nicht bei ``no-cache``, solange die Seite steht.
   * Genau so blieb nach dem Wechsel auf das echte OBS-Logo tagelang das
   * alte, selbst gezeichnete Symbol im Fenster stehen.
   */
  pluginIconUrl: (pluginId: string, version = "") =>
    `${API_BASE}/api/plugins/${pluginId}/icon?v=${encodeURIComponent(version)}`,

  /** Bild aus der Detailansicht — angesprochen über die Position. */
  pluginScreenshotUrl: (pluginId: string, index: number, version: string, language: string) =>
    `${API_BASE}/api/plugins/${pluginId}/screenshot/${index}?v=${encodeURIComponent(
      version,
    )}&language=${encodeURIComponent(language)}`,

  /**
   * Symbol eines Plugins, das nur im Store liegt.
   *
   * Über das eigene Backend und nicht direkt zum Store: Dort steht, welche
   * Adressen der Katalog genannt hat, und die Oberfläche lädt nichts aus
   * fremder Herkunft.
   */
  storeIconUrl: (slug: string, version: string) =>
    `${API_BASE}/api/store/plugins/${encodeURIComponent(slug)}/${encodeURIComponent(version)}/icon`,

  /** Bild aus der Store-Detailansicht — angesprochen über die Position. */
  storeScreenshotUrl: (slug: string, version: string, index: number, language: string) =>
    `${API_BASE}/api/store/plugins/${encodeURIComponent(slug)}/${encodeURIComponent(
      version,
    )}/screenshot/${index}?language=${encodeURIComponent(language)}`,

  /**
   * Auswahlliste eines Feldes. ``context`` sind die übrigen Einstellungen
   * derselben Belegung — damit kann ein Plugin abhängige Listen liefern
   * (die Filter *dieser* Quelle, die Quellen *dieser* Szene).
   */
  pluginOptions: (
    pluginId: string,
    source: string,
    context: Record<string, unknown> = {},
  ) =>
    request<{ value: unknown; label: string }[]>(
      withDeck(`/api/plugins/${pluginId}/options/${source}`),
      { method: "POST", body: JSON.stringify(context) },
    ),

  putPluginConfig: (pluginId: string, config: Record<string, unknown>) =>
    request<Record<string, unknown>>(`/api/plugins/${pluginId}/config`, {
      method: "PUT",
      body: JSON.stringify(config),
    }),

  pluginCommand: (pluginId: string, command: string, payload: unknown = {}) =>
    request<Record<string, unknown>>(
      `/api/plugins/${pluginId}/command/${command}`,
      { method: "POST", body: JSON.stringify(payload) },
    ),

  setPluginEnabled: (pluginId: string, enabled: boolean) =>
    request<{ enabled: boolean }>(`/api/plugins/${pluginId}/enabled`, {
      method: "POST",
      body: JSON.stringify({ enabled }),
    }),

  installFromUrl: (url: string) =>
    request<{ installed: string; version: string }>("/api/plugins/install-url", {
      method: "POST",
      body: JSON.stringify({ url }),
    }),

  installRequests: () => request<InstallRequest[]>("/api/plugins/install-requests"),

  confirmInstallRequest: (requestId: string) =>
    request<{ installed: string; version: string }>(
      `/api/plugins/install-requests/${requestId}`,
      { method: "POST" },
    ),

  dismissInstallRequest: (requestId: string) =>
    request<{ dismissed: string }>(`/api/plugins/install-requests/${requestId}`, {
      method: "DELETE",
    }),

  installPlugin: async (file: File) => {
    const form = new FormData();
    form.append("file", file);
    const response = await fetch(`${API_BASE}/api/plugins/install`, {
      method: "POST",
      body: form,
    });
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      throw new ApiError(detailText(body) || i18n.t("errors.installFailed"), response.status);
    }
    return (await response.json()) as { installed: string; version: string };
  },

  uninstallPlugin: (pluginId: string) =>
    request<{ uninstalled: string; slots_removed: number }>(
      `/api/plugins/${pluginId}`,
      { method: "DELETE" },
    ),

  setPluginOrder: (order: string[]) =>
    request<{ order: string[] }>("/api/plugins/order", {
      method: "PUT",
      body: JSON.stringify({ order }),
    }),

  /** Nachsehen, was auf der Platte neu, anders oder weg ist — je Kennung. */
  reloadPlugins: () =>
    request<{ neu: string[]; weg: string[]; geaendert: string[] }>("/api/plugins/reload", {
      method: "POST",
    }),

  // -- Plugin-Store ---------------------------------------------------------

  /**
   * Der Katalog. Das Backend hält eine kurze Zwischenspeicherung — Blättern
   * in der Oberfläche greift also nicht bei jedem Klick ins Netz.
   */
  storeCatalog: (kind = "", q = "") =>
    request<{ count: number; plugins: StorePlugin[] }>(
      `/api/store/catalog?kind=${encodeURIComponent(kind)}&q=${encodeURIComponent(q)}`,
    ),

  /** Was in den letzten Wochen am meisten geladen wurde. */
  storePopular: () =>
    request<{ days: number; plugins: { slug: string; recent: number }[] }>("/api/store/popular"),

  storePlugin: (slug: string) =>
    request<StorePlugin>(`/api/store/plugins/${encodeURIComponent(slug)}`),

  /** Installiert aus dem Store — nur bei stimmender Prüfsumme. */
  storeInstall: (slug: string, version = "") =>
    request<{ plugin_id: string; version: string; sha256: string; warnings: StoreWarnung[] }>(
      "/api/store/install",
      { method: "POST", body: JSON.stringify({ slug, version }) },
    ),

  storeAccount: () => request<StoreAccount>("/api/store/account"),

  /** Was von den installierten Plugins im Store neuer vorliegt. */
  storeUpdates: () =>
    request<{ count: number; updates: StoreUpdate[] }>("/api/store/updates"),

  /** Wie ein Plugin ankommt — samt eigener Stimme, wenn man angemeldet ist. */
  storeBewertung: (slug: string) =>
    request<StoreBewertung>(`/api/store/plugins/${encodeURIComponent(slug)}/rating`),

  /** Daumen hoch (`1`) oder runter (`-1`), auf Wunsch mit einem Satz dazu. */
  storeBewerten: (slug: string, value: 1 | -1, comment = "") =>
    request<StoreBewertung>(`/api/store/plugins/${encodeURIComponent(slug)}/rating`, {
      method: "PUT",
      body: JSON.stringify({ value, comment }),
    }),

  /** Die eigene Stimme zurückziehen. */
  storeBewertungLoeschen: (slug: string) =>
    request<StoreBewertung>(`/api/store/plugins/${encodeURIComponent(slug)}/rating`, {
      method: "DELETE",
    }),

  storeLogin: () => request<StoreLoginStart>("/api/store/login", { method: "POST" }),

  storeLoginPoll: (deviceCode: string) =>
    request<{ status: string; user?: StoreUser; backoff?: number }>("/api/store/login/poll", {
      method: "POST",
      body: JSON.stringify({ device_code: deviceCode }),
    }),

  storeLogout: () => request<{ status: string }>("/api/store/logout", { method: "POST" }),

  storeMine: () =>
    request<{ count: number; plugins: StoreMinePlugin[] }>("/api/store/mine"),

  /**
   * Eine eigene Einreichung zurücknehmen.
   *
   * Was daraus wird, steht in `aktion`: `geloescht` heißt weg, samt Archiv —
   * `zurueckgezogen` heißt raus aus dem Katalog, aber weiter herunterladbar
   * für alle, die die Fassung schon haben.
   */
  storeWithdraw: (slug: string, version: string) =>
    request<{ slug: string; version: string; aktion: string; pluginWeg: boolean }>(
      `/api/store/mine/${encodeURIComponent(slug)}/${encodeURIComponent(version)}`,
      { method: "DELETE" },
    ),

  /** Ob eine Kennung im Store noch zu haben ist. */
  storeSlug: (slug: string) =>
    request<{ slug: string; frei: boolean; grund: string; aehnlich: string[] }>(
      `/api/store/slugs/${encodeURIComponent(slug)}`,
    ),

  /** Ein installiertes Plugin beim Store einreichen — gepackt wird im Backend. */
  storeUpload: (pluginId: string) =>
    request<StoreUploadResult>("/api/store/upload", {
      method: "POST",
      body: JSON.stringify({ plugin_id: pluginId }),
    }),

  /**
   * Ein fertiges Archiv einreichen.
   *
   * Ohne `Content-Type`: Den setzt der Browser selbst und hängt die Grenze
   * der Mehrteil-Nachricht an. Wer ihn von Hand setzt, schickt eine Nachricht,
   * die niemand zerlegen kann.
   */
  storeUploadArchive: (datei: File) => {
    const formular = new FormData();
    formular.append("file", datei);
    return request<StoreUploadResult>("/api/store/upload-archive", {
      method: "POST",
      body: formular,
    });
  },

  // -- Sitzung --------------------------------------------------------------

  session: () => request<SessionCapabilities>("/api/session"),

  refreshSession: () =>
    request<SessionCapabilities>("/api/session/refresh", { method: "POST" }),

  // -- Icons und Uploads --------------------------------------------------

  iconSets: () =>
    request<{ id: string; name: string; license: string; count: number }[]>(
      "/api/icons/sets",
    ),

  icons: (setId: string, query = "", limit = 400) =>
    request<{ set_id: string; total: number; icons: string[] }>(
      `/api/icons/sets/${setId}?query=${encodeURIComponent(query)}&limit=${limit}`,
    ),

  iconUrl: (setId: string, name: string) =>
    `${API_BASE}/api/icons/svg/${setId}/${encodeURIComponent(name)}`,

  uploadUrl: (filename: string) => `${API_BASE}/api/uploads/${filename}`,

  uploads: () =>
    request<{ filename: string; url: string; size: number }[]>("/api/uploads"),

  // `kind` bestimmt die Ablage: Touchstrip-Streifen liegen getrennt von den
  // Kachelbildern, damit sie nicht in der Icon-Auswahl auftauchen.
  upload: async (file: File, kind: "icon" | "wallpaper" = "icon") => {
    const form = new FormData();
    form.append("file", file);
    const response = await fetch(`${API_BASE}/api/uploads?kind=${kind}`, {
      method: "POST",
      body: form,
    });
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      throw new ApiError(detailText(body) || i18n.t("errors.uploadFailed"), response.status);
    }
    return (await response.json()) as { filename: string; url: string };
  },

  // -- Vorschau -----------------------------------------------------------

  /** Vom Backend gerendert — die Vorschau kann gar nicht abweichen. */
  previewUrl: (
    pageId: string,
    inputType: string,
    index: number,
    version: number | string = 0,
    /** Bei einem Dial-Stack: welcher Eintrag gezeigt werden soll. */
    entry?: number,
  ) =>
    API_BASE +
    withDeck(
      `/api/preview/${pageId}/${inputType}/${index}.png?v=${version}` +
        (entry ? `&entry=${entry}` : ""),
    ),

  // -- Fehler, Export, Import ---------------------------------------------

  errors: () => request<BackendError[]>("/api/errors"),

  clearErrors: () => request<{ ok: boolean }>("/api/errors", { method: "DELETE" }),

  exportUrl: () => `${API_BASE}/api/export`,

  importConfig: (payload: unknown, mergeProfiles: boolean) =>
    request<Config>(`/api/import?merge_profiles=${mergeProfiles}`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  // -- Sicherung ----------------------------------------------------------
  //
  // Der Export oben ist die Konfiguration als JSON. Ein Sicherungspaket
  // nimmt zusätzlich die hochgeladenen Bilder mit — ohne sie käme eine
  // Taste, die auf ein eigenes Symbol zeigt, leer zurück.

  backupUrl: () => `${API_BASE}/api/backup`,

  restoreBackup: async (
    file: File,
  ): Promise<{ config: Config; fehlend: FehlendesPlugin[] }> => {
    const body = new FormData();
    body.append("file", file);
    const response = await fetch(`${API_BASE}/api/backup/restore`, {
      method: "POST",
      body,
    });
    if (!response.ok) throw new Error(await fehlertext(response));
    const { missing_plugins: fehlend = [], ...config } = (await response.json()) as Config & {
      missing_plugins?: FehlendesPlugin[];
    };
    return { config: config as Config, fehlend };
  },

  snapshots: () =>
    request<{ snapshots: Snapshot[] }>("/api/backup/snapshots").then(
      (antwort) => antwort.snapshots,
    ),

  restoreSnapshot: (name: string) =>
    request<Config>(`/api/backup/snapshots/${encodeURIComponent(name)}/restore`, {
      method: "POST",
    }),

  /** Adresse für KI-Assistenten und was sie gerade auslösen dürfen. */
  mcpInfo: () => request<McpInfo>("/api/mcp"),

  profileExportUrl: (profileId: string) =>
    `${API_BASE}/api/profiles/${profileId}/export`,

  importProfile: async (
    file: File,
  ): Promise<{ profil: { id: string; name: string }; fehlend: FehlendesPlugin[] }> => {
    const body = new FormData();
    body.append("file", file);
    const response = await fetch(`${API_BASE}/api/profiles/import`, {
      method: "POST",
      body,
    });
    if (!response.ok) throw new Error(await fehlertext(response));
    const daten = (await response.json()) as {
      profile: { id: string; name: string };
      missing_plugins?: FehlendesPlugin[];
    };
    return { profil: daten.profile, fehlend: daten.missing_plugins ?? [] };
  },
};

/** Eine Belegung, die für KI-Assistenten freigegeben ist. */
export interface McpAktion {
  id: string;
  name: string;
  description: string;
  deck: string;
  profile: string;
  page: string;
  input: "key" | "dial";
  on_current_page: boolean;
}

export interface McpInfo {
  url: string;
  /** Befehl für Clients, die einen Prozess starten. */
  stdio: string;
  actions: McpAktion[];
}

/**
 * Ein Plugin, das ein eingespieltes Profil benutzt, das hier aber fehlt,
 * zu alt oder abgeschaltet ist.
 */
export interface FehlendesPlugin {
  id: string;
  name: string;
  /** Leer, wenn das Paket keine Mindestversion nennt. */
  needed_version: string;
  installed_version: string;
  status: "missing" | "outdated" | "disabled";
  /** Was der Store passend anbietet, sonst null. */
  store: { version: string; name: string } | null;
  /** Warum der Store nichts Passendes liefert, sofern er etwas dazu sagt. */
  store_error: string | null;
  builtin?: boolean;
}

/** Ein automatisch abgelegter Stand der Konfiguration. */
export interface Snapshot {
  name: string;
  /** Unix-Zeit in Sekunden. */
  saved_at: number;
  size: number;
}

/**
 * Die Begründung aus einer Fehlerantwort als Text, leer wenn keine da ist.
 * Eine abgelehnte Eingabe meldet FastAPI als Liste von Einwänden.
 */
function detailText(body: unknown): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (Array.isArray(detail)) {
    return detail
      .map((einwand: { msg?: unknown }) => String(einwand?.msg ?? ""))
      .filter(Boolean)
      .join("; ");
  }
  return detail == null ? "" : String(detail);
}

/** Holt die Begründung aus einer Fehlerantwort — sonst bleibt nur "500". */
async function fehlertext(response: Response): Promise<string> {
  try {
    const text = detailText(await response.json());
    if (text) return text;
  } catch {
    // Keine JSON-Antwort — dann muss der Status genügen.
  }
  return `HTTP ${response.status}`;
}

// --------------------------------------------------------------------------
// WebSocket
// --------------------------------------------------------------------------

export interface BackendEvent {
  type: string;
  data: Record<string, unknown>;
}

/**
 * Hält die WebSocket-Verbindung offen und baut sie mit wachsendem Abstand
 * wieder auf — das Backend darf neu starten, ohne dass man F5 drücken muss.
 */
export function connectEvents(
  onEvent: (event: BackendEvent) => void,
  onStatus?: (online: boolean) => void,
): () => void {
  let socket: WebSocket | null = null;
  let timer: number | undefined;
  let delay = 1000;
  let closed = false;

  const open = () => {
    if (closed) return;
    const url = API_BASE.replace(/^http/, "ws") + "/ws";
    socket = new WebSocket(url);

    socket.onopen = () => {
      delay = 1000;
      onStatus?.(true);
    };
    socket.onmessage = (message) => {
      try {
        onEvent(JSON.parse(message.data));
      } catch {
        /* fehlerhafte Nachricht ignorieren */
      }
    };
    socket.onclose = () => {
      // Nach dem Abmelden meldet die alte Verbindung nichts mehr: Sonst
      // stünde „offline" da, obwohl längst eine neue offen ist.
      if (closed) return;
      onStatus?.(false);
      timer = window.setTimeout(open, delay);
      delay = Math.min(delay * 2, 15000);
    };
    socket.onerror = () => socket?.close();
  };

  open();
  return () => {
    closed = true;
    window.clearTimeout(timer);
    socket?.close();
  };
}
