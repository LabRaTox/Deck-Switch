import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { api } from "../api/client";
import { localized } from "../i18n";
import { KATEGORIEN, TYPEN, type PluginTyp } from "../lib/pluginSchubladen";
import { useStore } from "../store";
import type { PluginCategory, PluginInfo, StorePlugin,
  StoreUpdate } from "../types";
import { DiscoverView } from "./DiscoverView";
import { Modal } from "./Modal";
import { PfadText } from "./PfadText";
import { PluginDetail } from "./PluginDetail";
import { PluginInstaller } from "./PluginInstaller";
import { SettingsForm } from "./SettingsForm";
import { StoreDetail } from "./StoreDetail";
import { TwitchVerbinden } from "./TwitchVerbinden";
import { YouTubeVerbinden } from "./YouTubeVerbinden";
import { UiIcon } from "./UiIcon";
import { StoreEinreichen } from "./StoreEinreichen";
import { StoreAnmeldung, StoreKarte, StoreHinweis } from "./StoreView";
import { storeKurz, storeName } from "./storeTexte";

/**
 * Ein Eintrag der Liste: entweder etwas Installiertes oder etwas aus dem
 * Store. Zwei Herkünfte, eine Anzeige.
 */
type Eintrag =
  | { art: "installiert"; plugin: PluginInfo }
  | { art: "store"; plugin: StorePlugin };

const SORTIERUNGEN = ["nameAsc", "nameDesc", "newest", "rating"] as const;
type Sortierung = (typeof SORTIERUNGEN)[number];

function nameVon(e: Eintrag, sprache: string): string {
  return e.art === "installiert"
    ? localized(e.plugin.manifest.name, sprache)
    : storeName(e.plugin, sprache);
}

/** Worin die Suche nachsieht: das, was auf der Karte steht. */
function suchtextVon(e: Eintrag, sprache: string): string {
  const teile =
    e.art === "installiert"
      ? [
          e.plugin.id,
          localized(e.plugin.manifest.summary, sprache) ||
            localized(e.plugin.manifest.description, sprache),
          e.plugin.manifest.author,
        ]
      : [e.plugin.slug, storeKurz(e.plugin, sprache), e.plugin.author];
  return [nameVon(e, sprache), ...teile].join(" ").toLowerCase();
}

/**
 * Die Reihenfolge der Liste.
 *
 * Datum und Bewertung kennt nur der Store. Ein installiertes Plugin wird
 * deshalb dort nachgeschlagen, und was er nicht kennt (die eingebauten, lokal
 * installierte), steht hinten. Bei Gleichstand entscheidet der Name.
 */
function vergleicheEintraege(
  sortierung: Sortierung,
  katalog: StorePlugin[] | null,
  sprache: string,
) {
  const nachSlug = new Map((katalog ?? []).map((s) => [s.slug, s]));
  const imKatalog = (e: Eintrag) =>
    nachSlug.get(e.art === "installiert" ? e.plugin.id : e.plugin.slug);
  const erschienen = (e: Eintrag) => {
    const datum = imKatalog(e)?.latest.released_at;
    return datum ? Date.parse(datum) : -Infinity;
  };
  const punkte = (e: Eintrag) => {
    const wertung = imKatalog(e)?.rating;
    return wertung ? wertung.up - wertung.down : -Infinity;
  };
  return (a: Eintrag, b: Eintrag): number => {
    const namen = nameVon(a, sprache).localeCompare(nameVon(b, sprache), sprache);
    // Zwei gleiche Unendlichkeiten ergäben abgezogen NaN, darum erst der Vergleich.
    const reihe = (x: number, y: number) => (x === y ? namen : y > x ? 1 : -1);
    if (sortierung === "nameDesc") return -namen;
    if (sortierung === "newest") return reihe(erschienen(a), erschienen(b));
    if (sortierung === "rating") return reihe(punkte(a), punkte(b));
    return namen;
  };
}

/**
 * Plugin-Übersicht — installiert und Store in einer Liste.
 *
 * Die eingebauten Plugins stehen hier ganz normal mit drin: Sie sind
 * technisch keine Sonderfälle, nur von Anfang an dabei.
 */
export function PluginsView() {
  const { t, i18n } = useTranslation();
  const plugins = useStore((s) => s.plugins);
  const reloadPlugins = useStore((s) => s.reloadPlugins);
  const [installOpen, setInstallOpen] = useState(false);
  const [einreichenOpen, setEinreichenOpen] = useState(false);
  /** Der gewählte Reiter. Am Anfang steht die Startseite des Stores. */
  const [typ, setTyp] = useState<PluginTyp | "discover">("discover");
  /**
   * Der Katalog des Stores. `null`, solange er nicht da ist — der Store kann
   * aus sein oder nicht erreichbar, und die eigenen Plugins stehen trotzdem.
   */
  const [katalog, setKatalog] = useState<StorePlugin[] | null>(null);
  const [storeFehler, setStoreFehler] = useState("");
  const [laeuft, setLaeuft] = useState("");
  const [meldung, setMeldung] = useState("");
  /**
   * Welches Plugin gerade im Ganzen zu sehen ist — ``null`` = die Liste.
   *
   * Mit Herkunft, weil dieselbe Kennung an zwei Orten stehen kann: Ein
   * installiertes Plugin zeigt sein Manifest von der Platte, eines aus dem
   * Store seinen Katalogeintrag.
   */
  const [detail, setDetail] = useState<{ art: Eintrag["art"]; id: string } | null>(null);
  /**
   * Die Schublade im Menü links.
   *
   * „installiert" ist keine Kategorie, sondern eine Eigenschaft — steht aber
   * an derselben Stelle, weil es dieselbe Frage beantwortet: Was will ich
   * gerade sehen? Wer ein Plugin einstellen oder entfernen will, sucht genau
   * diese Liste und nicht sein Thema.
   */
  const [filter, setFilter] = useState<"alle" | "installiert" | PluginCategory>("alle");
  const [suche, setSuche] = useState("");
  /** Nur die Plugins dieses Autors, nach einem Klick auf der Detailseite. */
  const [autor, setAutor] = useState("");
  const [sortierung, setSortierung] = useState<Sortierung>("nameAsc");
  const [updates, setUpdates] = useState<StoreUpdate[]>([]);
  const [alleLaufen, setAlleLaufen] = useState(false);

  useEffect(() => {
    void (async () => {
      await ladeKatalog();
      await ladeUpdates();
    })();
  }, []);

  /** Der Katalog des Stores. Zurück kommt er auch, für den Vergleich danach. */
  async function ladeKatalog(): Promise<StorePlugin[]> {
    try {
      const antwort = await api.storeCatalog("", "");
      setKatalog(antwort.plugins);
      setStoreFehler("");
      return antwort.plugins;
    } catch (exc) {
      setKatalog([]);
      setStoreFehler(exc instanceof Error ? exc.message : String(exc));
      return [];
    }
  }

  /**
   * Was im Store neuer vorliegt, rechnet das Backend aus.
   *
   * Nicht hier: „Ist 1.10 neuer als 1.9?" ist eine Frage mit einer
   * richtigen Antwort, und die soll an einer Stelle stehen und geprüft
   * sein. Die Oberfläche stellt nur dar, was dabei herauskommt.
   */
  async function ladeUpdates(): Promise<StoreUpdate[]> {
    try {
      const antwort = await api.storeUpdates();
      setUpdates(antwort.updates);
      return antwort.updates;
    } catch {
      setUpdates([]);
      return [];
    }
  }

  /**
   * „Nach neuen Plugins sehen“: die Platte, der Katalog und die Updates.
   *
   * Bis zum 2026-10-11 sah der Knopf nur auf der Platte nach. Das Backend
   * leerte dabei zwar den Katalog-Zwischenspeicher, die Oberfläche holte
   * den Katalog aber nie neu — ein frisch freigegebenes Plugin oder Update
   * erschien erst, wenn man die Ansicht verließ. Und weil der Knopf nichts
   * meldete, sah ein Klick aus wie keiner.
   */
  async function seheNach() {
    setLaeuft("__nachsehen");
    setMeldung("");
    const vorher = new Set((katalog ?? []).map((p) => p.slug));
    const teile: string[] = [];
    try {
      const platte = await reloadPlugins();
      if (platte.neu.length) teile.push(t("plugins.checkNew", { names: platte.neu.join(", ") }));
      if (platte.geaendert.length) {
        teile.push(t("plugins.checkChanged", { names: platte.geaendert.join(", ") }));
      }
      if (platte.weg.length) teile.push(t("plugins.checkGone", { names: platte.weg.join(", ") }));
    } catch (exc) {
      setStoreFehler(exc instanceof Error ? exc.message : String(exc));
    }
    const nachher = await ladeKatalog();
    const neuImStore = nachher.filter((p) => !vorher.has(p.slug));
    // Beim allerersten Laden war der Katalog leer — dann ist nicht alles „neu“.
    if (katalog !== null && neuImStore.length) {
      teile.push(t("plugins.checkStore", { names: neuImStore.map((p) => p.name).join(", ") }));
    }
    const offen = await ladeUpdates();
    if (offen.length) teile.push(t("plugins.checkUpdates", { count: offen.length }));
    setMeldung(teile.length ? teile.join(" · ") : t("plugins.checkNothing"));
    setLaeuft("");
  }

  async function installiere(eintrag: StorePlugin) {
    setLaeuft(eintrag.slug);
    setStoreFehler("");
    setMeldung("");
    try {
      const ergebnis = await api.storeInstall(eintrag.slug);
      await reloadPlugins();
      setMeldung(t("store.installed", { name: storeName(eintrag), version: ergebnis.version }));
      // Aus der Store-Detailansicht heraus zurück in die Liste: Das Plugin
      // liegt jetzt auf dem Rechner, die Seite zeigte aber weiter den
      // Katalogeintrag samt Knopf „Installieren" — als wäre nichts geschehen.
      setDetail((jetzt) =>
        jetzt?.art === "store" && jetzt.id === eintrag.slug ? null : jetzt,
      );
    } catch (exc) {
      setStoreFehler(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setLaeuft("");
      await ladeUpdates();
    }
  }

  /**
   * Alles auf einmal — nacheinander, nicht gleichzeitig.
   *
   * Jede Installation packt Dateien aus und lädt danach alle Plugins neu.
   * Vier davon parallel wären vier Neuladungen übereinander; nacheinander
   * dauert es ein paar Sekunden länger und geht dafür sicher.
   */
  async function aktualisiereAlle() {
    setAlleLaufen(true);
    setStoreFehler("");
    let fertig = 0;
    for (const update of updates.filter((u) => u.usable)) {
      try {
        await api.storeInstall(update.slug);
        fertig += 1;
      } catch (exc) {
        setStoreFehler(exc instanceof Error ? exc.message : String(exc));
        break;
      }
    }
    await reloadPlugins();
    await ladeUpdates();
    setAlleLaufen(false);
    if (fertig) setMeldung(t("store.updatedAll", { count: fertig }));
  }

  /**
   * Eine Liste, zwei Herkünfte.
   *
   * Was installiert ist, steht mit seiner gewohnten Karte da — Schalter,
   * Einstellungen, Deinstallieren. Was nur im Store liegt, steht daneben mit
   * einem Knopf zum Holen. Bewusst *nicht* getrennt: Wer ein Plugin sucht,
   * sucht ein Plugin. Ob es schon auf dem Rechner liegt, ist eine Eigenschaft
   * und kein eigener Ort.
   */
  const eintraege: Eintrag[] = [
    ...plugins.map((p) => ({ art: "installiert" as const, plugin: p })),
    // Was schon installiert ist, kommt nicht doppelt: Die eigene Karte weiß
    // mehr — sie kennt den Zustand, die Einstellungen und die Fehler.
    ...(katalog ?? [])
      .filter((s) => !plugins.some((p) => p.id === s.slug))
      .map((s) => ({ art: "store" as const, plugin: s })),
  ];

  const artVon = (e: Eintrag) =>
    e.art === "installiert" ? e.plugin.manifest.type : e.plugin.kind;
  const kategorieVon = (e: Eintrag): PluginCategory =>
    e.art === "installiert"
      ? (e.plugin.manifest.category ?? "other")
      : (e.plugin.category as PluginCategory);
  const kennungVon = (e: Eintrag) =>
    e.art === "installiert" ? e.plugin.id : e.plugin.slug;

  // Reiter und Menü zählen, was die Suche übrig lässt: So sieht man, wo die
  // Treffer liegen, auch wenn sie unter einem anderen Reiter stehen.
  const nadel = suche.trim().toLowerCase();
  const autorVon = (e: Eintrag) =>
    e.art === "installiert"
      ? e.plugin.builtin ? "" : (e.plugin.manifest.author ?? "")
      : e.plugin.author;
  const treffer = eintraege.filter(
    (e) =>
      (!autor || autorVon(e) === autor) &&
      (!nadel || suchtextVon(e, i18n.language).includes(nadel)),
  );
  const zeigeAutor = (name: string) => {
    setAutor(name);
    setFilter("alle");
    setDetail(null);
  };

  /** Alles vom gewählten Typ — die Grundlage für Menü und Liste. */
  const vomTyp = treffer
    .filter((e) => artVon(e) === typ)
    .sort(vergleicheEintraege(sortierung, katalog, i18n.language));

  /** Wie viele Plugins je Kategorie, damit das Menü Zahlen zeigen kann. */
  const anzahl = new Map<PluginCategory, number>();
  for (const eintrag of vomTyp) {
    const k = kategorieVon(eintrag);
    anzahl.set(k, (anzahl.get(k) ?? 0) + 1);
  }

  const installierte = vomTyp.filter((e) => e.art === "installiert").length;

  const sichtbar =
    filter === "alle"
      ? vomTyp
      : filter === "installiert"
        ? vomTyp.filter((e) => e.art === "installiert")
        : vomTyp.filter((e) => kategorieVon(e) === filter);

  const gezeigt =
    detail?.art === "installiert" ? plugins.find((p) => p.id === detail.id) : null;
  const einzeln = gezeigt ? (
    <PluginDetail
      plugin={gezeigt}
      storeEintrag={katalog?.find((s) => s.slug === gezeigt.id) ?? null}
      onBack={() => setDetail(null)}
      onAutor={zeigeAutor}
    />
  ) : detail?.art === "store" ? (
    <StoreDetail
      slug={detail.id}
      bekannt={katalog?.find((s) => s.slug === detail.id) ?? null}
      laeuft={laeuft === detail.id}
      onInstallieren={(eintrag) => void installiere(eintrag)}
      onBack={() => setDetail(null)}
      onAutor={zeigeAutor}
    />
  ) : null;

  const werkzeuge = (
    <div className="plugin-werkzeuge">
      <input
        type="search"
        value={suche}
        placeholder={t("plugins.search")}
        aria-label={t("plugins.search")}
        onChange={(event) => setSuche(event.target.value)}
      />
      {autor && (
        <button
          type="button"
          className="autor-chip"
          title={t("plugins.authorFilterClear")}
          onClick={() => setAutor("")}
        >
          {t("plugins.authorOnly", { author: autor })}
          <span aria-hidden="true"> ✕</span>
        </button>
      )}
      {(typ !== "discover" || nadel || autor) && (
        <select
          value={sortierung}
          aria-label={t("plugins.sortBy")}
          onChange={(event) => setSortierung(event.target.value as Sortierung)}
        >
          {SORTIERUNGEN.map((s) => (
            <option key={s} value={s}>
              {t(`plugins.sort.${s}`)}
            </option>
          ))}
        </select>
      )}
    </div>
  );

  const listeVon = (liste: Eintrag[]) =>
    liste.length === 0 ? (
      <p className="empty-note">
        {t(nadel || autor ? "plugins.noMatch" : "plugins.emptyCategory")}
      </p>
    ) : (
      <div className="plugin-list">
        {liste.map((eintrag) =>
          eintrag.art === "installiert" ? (
            <PluginCard
              key={kennungVon(eintrag)}
              plugin={eintrag.plugin}
              // Steht dieselbe Kennung auch im Store, und zwar mit einer
              // anderen Fassung, gehört das an die Karte: Sonst erfährt
              // niemand von einer neuen Fassung, der nicht sucht.
              imStore={katalog?.find((s) => s.slug === eintrag.plugin.id) ?? null}
              update={updates.find((u) => u.slug === eintrag.plugin.id) ?? null}
              laeuft={laeuft === eintrag.plugin.id}
              onAktualisieren={(s) => void installiere(s)}
              onOeffnen={() => setDetail({ art: "installiert", id: eintrag.plugin.id })}
            />
          ) : (
            <StoreKarte
              key={kennungVon(eintrag)}
              plugin={eintrag.plugin}
              laeuft={laeuft === eintrag.plugin.slug}
              onInstallieren={() => void installiere(eintrag.plugin)}
              onOeffnen={() => setDetail({ art: "store", id: eintrag.plugin.slug })}
            />
          ),
        )}
      </div>
    );

  return (
    <>
      {einzeln && <div className="page-view">{einzeln}</div>}
      {/* Die Liste bleibt unter der Detailseite stehen, nur unsichtbar. So
          führt „Zurück“ an dieselbe Stelle, auch in den Reihen der
          Startseite. */}
      <div className="page-view" hidden={einzeln !== null}>
        <div className="page-head">
          <h2>{t("plugins.title")}</h2>
          <div className="row">
            <StoreAnmeldung />
            <button type="button" className="btn" onClick={() => setEinreichenOpen(true)}>
              {t("store.submitTitle")}
            </button>
            {/* Ohne Rückfrage: Der Knopf sieht nur nach, was sich auf der
                Platte getan hat, und fasst nur Geändertes an. Laufende
                Plugins behalten ihre Verbindungen. Früher riss er alles ab —
                dafür brauchte es die Warnung, und niemand wollte ihn mehr
                anfassen. */}
            <button
              type="button"
              className="btn"
              title={t("plugins.reloadHint")}
              disabled={laeuft === "__nachsehen"}
              onClick={() => void seheNach()}
            >
              {laeuft === "__nachsehen" ? t("plugins.checking") : t("plugins.reload")}
            </button>
            <button
              type="button"
              className="btn primary"
              onClick={() => setInstallOpen(true)}
            >
              {t("plugins.install")}
            </button>
          </div>
        </div>

        {updates.length > 0 && (
          <div className="update-balken">
            <span>
              {t("store.updatesAvailable")}
              {": "}
              {updates
                .map((u) => `${localized(u.name_i18n, i18n.language) || u.name} ${u.installed} → ${u.available}`).join(", ")}
            </span>
            {updates.some((u) => !u.usable) && (
              <span className="hint">{t("store.updateNeedsNewerApp")}</span>
            )}
            <button
              type="button"
              className="btn primary small"
              disabled={alleLaufen || !updates.some((u) => u.usable)}
              onClick={() => void aktualisiereAlle()}
            >
              {alleLaufen ? t("store.installing") : t("store.updateAll")}
            </button>
          </div>
        )}

        <StoreHinweis />
        {storeFehler && <p className="error-note">{storeFehler}</p>}
        {meldung && <p className="hint">{meldung}</p>}

        {/* Oben die Art, links das Thema — wie im Elgato-Marketplace, nur
            ohne Aufklappmenü: Bei zwei Dutzend Kategorien sieht man so auf
            einen Blick, was es überhaupt gibt. */}
        <div className="plugin-tabs" role="tablist">
          <button
            type="button"
            role="tab"
            aria-selected={typ === "discover"}
            className={typ === "discover" ? "plugin-tab aktiv" : "plugin-tab"}
            onClick={() => setTyp("discover")}
          >
            {t("discover.tab")}
          </button>
          {TYPEN.map((eintrag) => {
            const zahl = treffer.filter((e) => artVon(e) === eintrag).length;
            return (
              <button
                key={eintrag}
                type="button"
                role="tab"
                aria-selected={typ === eintrag}
                className={typ === eintrag ? "plugin-tab aktiv" : "plugin-tab"}
                onClick={() => {
                  setTyp(eintrag);
                  // Beim Wechsel der Art alle Themen zeigen: Die vorher
                  // gewählte Kategorie ist hier womöglich gar nicht belegt,
                  // und eine leere Liste ohne erkennbaren Grund verwirrt.
                  setFilter("alle");
                }}
              >
                {t(`plugins.types.${eintrag}`)}
                <span className="plugin-tab-zahl">{zahl}</span>
              </button>
            );
          })}
        </div>

        {typ === "discover" ? (
          <>
            {werkzeuge}
            {/* Gesucht wird hier über alle Arten hinweg. */}
            {nadel || autor ? (
              listeVon([...treffer].sort(vergleicheEintraege(sortierung, katalog, i18n.language)))
            ) : (
              <DiscoverView
                catalog={katalog}
                installed={new Set(plugins.map((p) => p.id))}
                updates={new Set(updates.map((u) => u.slug))}
                categories={KATEGORIEN.filter((k) =>
                  eintraege.some((e) => artVon(e) === "action" && kategorieVon(e) === k),
                )}
                busy={laeuft}
                onCategory={(k) => {
                  setTyp("action");
                  setFilter(k as PluginCategory);
                }}
                onInstall={(plugin) => void installiere(plugin)}
                onOpen={(slug) =>
                  setDetail({
                    art: plugins.some((p) => p.id === slug) ? "installiert" : "store",
                    id: slug,
                  })
                }
              />
            )}
          </>
        ) : (
          <div className="plugin-layout">
            <nav className="plugin-kategorien" aria-label={t("plugins.title")}>
              <button
                type="button"
                className={filter === "alle" ? "kategorie aktiv" : "kategorie"}
                onClick={() => setFilter("alle")}
              >
                {t("plugins.categories.all")}
                <span className="kategorie-zahl">{vomTyp.length}</span>
              </button>
              <button
                type="button"
                disabled={installierte === 0}
                className={
                  filter === "installiert"
                    ? "kategorie aktiv"
                    : installierte === 0
                      ? "kategorie leer"
                      : "kategorie"
                }
                onClick={() => setFilter("installiert")}
              >
                {t("plugins.categories.installed")}
                <span className="kategorie-zahl">{installierte}</span>
              </button>
              {/* Bewusst *alle* Kategorien, auch die leeren: Die Liste ist
                  dieselbe wie im Elgato-Marketplace, und wer dort sucht, soll
                  hier dieselben Schubladen finden. Leere sind gedämpft und
                  nicht anklickbar — sie zeigen, was es geben *kann*, führen
                  aber nicht auf eine leere Seite. */}
              {KATEGORIEN.map((k) => {
                const zahl = anzahl.get(k) ?? 0;
                return (
                  <button
                    key={k}
                    type="button"
                    disabled={zahl === 0}
                    className={
                      filter === k
                        ? "kategorie aktiv"
                        : zahl === 0
                          ? "kategorie leer"
                          : "kategorie"
                    }
                    onClick={() => setFilter(k)}
                  >
                    {t(`plugins.categories.${k}`)}
                    <span className="kategorie-zahl">{zahl}</span>
                  </button>
                );
              })}
            </nav>

            <div className="plugin-inhalt">
              {/* Ohne die Existenzprüfung stünde bei einem neuen Typ der rohe
                  Schlüssel in der Oberfläche — genau das ist beim Einbau der
                  Reiter passiert („plugins.iconsetsHint"). */}
              {typ !== "action" && i18n.exists(`plugins.${typ}sHint`) && (
                <p className="hint">
                  <PfadText text={t(`plugins.${typ}sHint`)} />
                </p>
              )}

              {werkzeuge}

              {listeVon(sichtbar)}
            </div>
          </div>
        )}

        {einreichenOpen && <StoreEinreichen onClose={() => setEinreichenOpen(false)} />}

        {installOpen && (
          <Modal
            title={t("plugins.install")}
            width={560}
            onClose={() => setInstallOpen(false)}
          >
            <PluginInstaller onInstalled={() => setInstallOpen(false)} />
          </Modal>
        )}
      </div>
    </>
  );
}

/** Plugins, deren Einrichtung an einem Knopf hängt und nicht an Feldern. */
const EIGENER_EINRICHTUNGSWEG = new Set(["discord", "twitch", "youtube"]);


function PluginIcon({ plugin }: { plugin: PluginInfo }) {
  const { i18n } = useTranslation();
  const name = localized(plugin.manifest.name, i18n.language);

  if (plugin.has_icon) {
    return <img className="plugin-icon" src={api.pluginIconUrl(plugin.id, plugin.manifest.version)} alt="" />;
  }
  return (
    <span
      className="plugin-icon placeholder"
      style={{ background: plugin.manifest.accent }}
      aria-hidden="true"
    >
      {name.slice(0, 1).toUpperCase()}
    </span>
  );
}

/**
 * Verbindungsanzeige eines Plugins: grün wenn verbunden, grau wenn nicht.
 *
 * Plugins ohne externe Verbindung (Audio, System, Streamdeck) liefern keinen
 * Status — dort bleibt der Platz leer, statt eine Bedeutung vorzutäuschen.
 * Die Farbe des Plugins steckt stattdessen im Streifen an der Kartenkante.
 */
function ConnectionDot({ status }: { status: PluginInfo["status"] }) {
  const { t } = useTranslation();
  if (!status) return <span className="dot-placeholder" />;

  return (
    <span
      className={status.connected ? "status-dot online" : "status-dot offline"}
      title={`${status.connected ? t("plugins.connected") : t("plugins.disconnected")}${
        status.detail ? ` · ${status.detail}` : ""
      }`}
    />
  );
}

function PluginCard({
  plugin,
  imStore,
  update,
  laeuft,
  onAktualisieren,
  onOeffnen,
}: {
  plugin: PluginInfo;
  /** Dasselbe Plugin im Store, falls es dort steht — sonst `null`. */
  imStore: StorePlugin | null;
  /** Liegt im Store etwas Neueres? Vom Backend ausgerechnet. */
  update: StoreUpdate | null;
  laeuft: boolean;
  onAktualisieren: (plugin: StorePlugin) => void;
  onOeffnen: () => void;
}) {
  const { t, i18n } = useTranslation();
  const setPluginConfig = useStore((s) => s.setPluginConfig);
  const setPluginEnabled = useStore((s) => s.setPluginEnabled);
  const uninstall = useStore((s) => s.uninstallPlugin);
  const refreshPlugins = useStore((s) => s.refreshPlugins);

  const [draft, setDraft] = useState<Record<string, unknown>>(plugin.config);
  const [saved, setSaved] = useState(false);

  /**
   * Was im Formular steht in die Konfiguration übernehmen.
   */
  async function uebernimm() {
    await setPluginConfig(plugin.id, draft);
    setDirty(false);
    setSaved(true);
    setSpeicherFehler("");
  }

  /** Das Plugin hat die Formularwerte selbst gespeichert. */
  function vomPluginGespeichert() {
    setDirty(false);
    setSaved(true);
    setSpeicherFehler("");
    void refreshPlugins();
  }

  /** Speichern mit Meldung im Dialog. ``false``, wenn es nicht geklappt hat. */
  async function speichere(): Promise<boolean> {
    try {
      await uebernimm();
      return true;
    } catch (error) {
      setSaved(false);
      setSpeicherFehler(error instanceof Error ? error.message : String(error));
      return false;
    }
  }
  const [dirty, setDirty] = useState(false);
  const [open, setOpen] = useState(false);
  const [speicherFehler, setSpeicherFehler] = useState("");
  // Für den Effekt darunter: Er soll nur zurücksetzen, solange nichts
  // Ungespeichertes im Formular steht.
  const dirtyRef = useRef(dirty);
  dirtyRef.current = dirty;

  // Vorgabewerte aus dem Schema mit übernehmen: im Formular stehen sie
  // ohnehin sichtbar drin, also sollen sie auch so gespeichert werden — sonst
  // hängt das Verhalten an Fallbacks tief im Plugin.
  // Die Plugin-Liste kommt bei jedem Statuswechsel neu, ``plugin.config``
  // ist dann ein neues Objekt. Was gerade eingetippt wird, bleibt stehen.
  useEffect(() => {
    if (dirtyRef.current) return;
    const withDefaults: Record<string, unknown> = {};
    for (const field of plugin.manifest.config_schema) {
      if (field.default !== null && field.default !== undefined) {
        withDefaults[field.key] = field.default;
      }
    }
    setDraft({ ...withDefaults, ...plugin.config });
    setDirty(false);
  }, [plugin.config, plugin.manifest.config_schema]);

  // Manche Plugins brauchen keine Felder, aber trotzdem das Fenster: Ihr
  // einziger Einrichtungsschritt ist ein Knopf, der sich in kein Formular
  // fassen lässt — Discords Zustimmungsdialog, Twitchs Gerätecode. Ohne
  // diese Zeile verschwände mit dem letzten Feld auch der Weg zum Anmelden.
  const hasConfig =
    plugin.manifest.config_schema.length > 0 || EIGENER_EINRICHTUNGSWEG.has(plugin.id);

  return (
    <div
      className={plugin.enabled ? "plugin-card" : "plugin-card disabled"}
      style={{ borderLeftColor: plugin.manifest.accent }}
    >
      <div className="plugin-head">
        <PluginIcon plugin={plugin} />
        <ConnectionDot status={plugin.status} />
        <div className="plugin-title">
          {/* Nur der Name öffnet die Detailansicht, nicht die ganze Karte:
              Darin stecken Schalter, Knöpfe und ein Formular — ein Klick
              darauf soll nicht die Ansicht wechseln. */}
          <button type="button" className="plugin-name" onClick={onOeffnen}>
            {localized(plugin.manifest.name, i18n.language)}
          </button>
          <small>
            v{plugin.manifest.version}
            {/* Die Aktionszahl nur dort, wo sie etwas aussagt — bei einem
                Schoner stünde dauerhaft "0 Aktionen". */}
            {plugin.manifest.type === "action" &&
              ` · ${t("plugins.actions", { count: plugin.manifest.actions.length })}`}
            {/* Iconsets haben keine Aktionen, dafür eine Lizenz — die stand
                bisher nur im eigenen Abschnitt und ginge sonst verloren. */}
            {plugin.manifest.license ? ` · ${plugin.manifest.license}` : ""}
            {plugin.status && ` · ${plugin.status.detail}`}
          </small>
        </div>

        {/* Nur wenn im Store wirklich etwas *Neueres* liegt. Vorher stand
            hier ein Vergleich auf ungleich — der bot auch dann an zu
            „aktualisieren", wenn die eigene Fassung die neuere war. */}
        {update && <span className="zeilenumbruch" aria-hidden="true" />}
        {update && (
          <button
            type="button"
            className="btn small update"
            disabled={laeuft || !update.usable}
            title={
              update.usable
                ? t("store.newVersion", { version: update.available })
                : t("store.updateNeedsApp", { version: update.min_app_version })
            }
            onClick={() => imStore && onAktualisieren(imStore)}
          >
            <UiIcon name="arrow-up" size={14} />
            {laeuft
              ? t("store.installing")
              : t("store.update", { version: update.available })}
          </button>
        )}

        {plugin.builtin ? (
          <span className="badge">{t("plugins.builtin")}</span>
        ) : (
          <button
            type="button"
            className="btn small danger"
            title={t("plugins.uninstall")}
            onClick={() => {
              const name = localized(plugin.manifest.name, i18n.language);
              if (window.confirm(t("plugins.uninstallConfirm", { name }))) {
                void uninstall(plugin.id);
              }
            }}
          >
            {t("plugins.uninstall")}
          </button>
        )}

        <label className="switch" title={t("plugins.enabled")}>
          <input
            type="checkbox"
            checked={plugin.enabled}
            onChange={(event) => void setPluginEnabled(plugin.id, event.target.checked)}
          />
          <span />
        </label>
      </div>

      {/* Die Übersicht bekommt nur den Kurzsatz. Die volle Beschreibung
          steht in der Detailansicht; ohne Kurzsatz kürzt das CSS sie auf
          zwei Zeilen. */}
      {plugin.manifest.summary ? (
        <p className="plugin-description">
          <PfadText text={localized(plugin.manifest.summary, i18n.language)} />
        </p>
      ) : (
        <p className="plugin-description gekuerzt">
          <PfadText text={localized(plugin.manifest.description, i18n.language)} />
        </p>
      )}

      {plugin.error && <p className="error-text">{plugin.error}</p>}

      {plugin.enabled && hasConfig && (
        <button type="button" className="btn small" onClick={() => setOpen(true)}>
          {t("plugins.config")}
        </button>
      )}

      {open && (
        <Modal
          title={`${localized(plugin.manifest.name, i18n.language)} · ${t("plugins.config")}`}
          width={560}
          onClose={async () => {
            // Ungespeichertes still wegzuwerfen wäre unhöflich. Gefragt wird
            // aber nach dem, was man meistens will: „Übernehmen?" — nicht
            // „Verwerfen?", wo ein Wegklicken die Arbeit vernichtet.
            if (dirty) {
              if (window.confirm(t("plugins.saveOnClose"))) {
                // Scheitert das Speichern, bleibt der Dialog offen und sagt
                // warum. Sonst wäre die Eingabe still verloren.
                if (!(await speichere())) return;
              } else {
                setDraft(plugin.config);
              }
            }
            setDirty(false);
            setSpeicherFehler("");
            setOpen(false);
          }}
          footer={
            // Ohne Felder gibt es nichts zu speichern — ein Knopf, der nie
            // etwas tut, ist schlimmer als kein Knopf.
            plugin.manifest.config_schema.length > 0 ? (
              <>
                {saved && <span className="saved-hint">{t("plugins.saved")}</span>}
                {speicherFehler && <span className="error-text">{speicherFehler}</span>}
                {/* Nicht ausgegraut, wenn nichts „geändert" ist. Ob eine
                    Eingabe als Änderung durchkommt, hängt daran, ob das Feld
                    ein Ereignis geschickt hat — beim Einfügen aus einem
                    Passwortspeicher oder per Autofill passiert das nicht
                    immer. Dann steht der Wert im Feld, der Knopf ist tot,
                    und es sieht aus, als nähme das Formular nichts an.
                    Nochmal zu speichern, was schon gilt, schadet nichts. */}
                <button
                  type="button"
                  className="btn primary"
                  onClick={() => void speichere()}
                >
                  {t("plugins.save")}
                </button>
              </>
            ) : null
          }
        >
          <SettingsForm
            pluginId={plugin.id}
            schema={plugin.manifest.config_schema}
            values={draft}
            onChange={(key, value) => {
              setDraft((current) => ({ ...current, [key]: value }));
              setDirty(true);
              setSaved(false);
            }}
          />

          {/* „Verbinden" schickt mit, was im Formular steht. Speichern ist
              Sache des Plugins, es meldet zurück, ob es das getan hat. */}
          {plugin.id === "discord" && <DiscordConnect werte={draft} onGespeichert={vomPluginGespeichert} />}
          {plugin.id === "twitch" && <TwitchVerbinden />}
          {plugin.id === "youtube" && <YouTubeVerbinden werte={draft} onGespeichert={vomPluginGespeichert} />}
        </Modal>
      )}
    </div>
  );
}

/**
 * Discord braucht einen Schritt, der in kein Eingabefeld passt: Der
 * Discord-Client fragt beim ersten Verbinden per Dialog um Erlaubnis.
 */
function DiscordConnect({
  werte,
  onGespeichert,
}: {
  werte: Record<string, unknown>;
  onGespeichert: () => void;
}) {
  const { t } = useTranslation();
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<{ connected?: boolean; user?: unknown; error?: string }>(
    {},
  );

  useEffect(() => {
    api
      .pluginCommand("discord", "status")
      .then((result) => setStatus(result as typeof status))
      .catch(() => undefined);
  }, []);

  const userName = (status.user as { username?: string } | undefined)?.username;

  return (
    <div className="discord-connect">
      <button
        type="button"
        className="btn primary"
        disabled={busy}
        onClick={async () => {
          setBusy(true);
          setStatus({});
          try {
            const result = await api.pluginCommand("discord", "connect", { config: werte });
            if (result.saved) onGespeichert();
            setStatus(result as typeof status);
          } catch (error) {
            setStatus({
              error: error instanceof Error ? error.message : String(error),
            });
          } finally {
            setBusy(false);
          }
        }}
      >
        {busy ? t("plugins.discordConnecting") : t("plugins.discordConnect")}
      </button>

      {status.connected && (
        <span className="saved-hint">
          {t("plugins.discordConnected", { user: userName ?? "?" })}
        </span>
      )}
      {status.error && <span className="error-text">{status.error}</span>}

      <button
        type="button"
        className="btn small"
        onClick={() =>
          void api
            .pluginCommand("discord", "forget")
            .then(() => setStatus({}))
            .catch((error) =>
              setStatus({ error: error instanceof Error ? error.message : String(error) }),
            )
        }
      >
        {t("plugins.discordForget")}
      </button>
    </div>
  );
}
