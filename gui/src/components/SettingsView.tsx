import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { api, type FehlendesPlugin, type Snapshot } from "../api/client";
import { SUPPORTED_LANGUAGES } from "../i18n";
import { useStore } from "../store";
import { FehlendePlugins } from "./FehlendePlugins";
import { KiCard } from "./KiCard";
import { ScreensaverCard } from "./ScreensaverCard";
import { SettingsNav } from "./SettingsNav";
import type { AutostartStatus, SessionCapabilities } from "../types";
import { UpdateCard } from "./UpdateBanner";
import { NumberField } from "./NumberField";

/** App- und Geräteeinstellungen sowie Export/Import der Belegung. */
export function SettingsView() {
  const { t, i18n } = useTranslation();
  const config = useStore((s) => s.config);
  const patchApp = useStore((s) => s.patchAppSettings);
  const patchDeck = useStore((s) => s.patchDeckSettings);
  const device = useStore((s) => s.deckSettings());
  const decks = useStore((s) => s.decks);
  const activeDeck = useStore((s) => s.activeDeck);
  const load = useStore((s) => s.load);

  const [importMerge, setImportMerge] = useState(false);
  const [message, setMessage] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const paketInput = useRef<HTMLInputElement>(null);
  const cards = useRef<HTMLDivElement>(null);
  const [staende, setStaende] = useState<Snapshot[]>([]);
  const [laeuft, setLaeuft] = useState(false);
  const [fehlend, setFehlend] = useState<FehlendesPlugin[]>([]);

  const staendeLaden = () => {
    api.snapshots().then(setStaende).catch(() => setStaende([]));
  };
  useEffect(staendeLaden, []);

  /** Zeitpunkt eines Standes, so wie ihn der Benutzer schreiben würde. */
  const alsZeit = (sekunden: number) =>
    new Date(sekunden * 1000).toLocaleString(i18n.language, {
      dateStyle: "medium",
      timeStyle: "short",
    });

  const melde = (fehler: unknown) =>
    setMessage({
      kind: "error",
      text: fehler instanceof Error ? fehler.message : String(fehler),
    });

  const paketEinspielen = async (file: File) => {
    if (!window.confirm(t("settings.paketConfirm"))) return;
    setLaeuft(true);
    try {
      const { fehlend: offen } = await api.restoreBackup(file);
      await load();
      setFehlend(offen);
      staendeLaden();
      setMessage({ kind: "ok", text: t("settings.paketDone") });
    } catch (error) {
      melde(error);
    } finally {
      setLaeuft(false);
    }
  };

  const standZurueck = async (stand: Snapshot) => {
    const zeit = alsZeit(stand.saved_at);
    if (!window.confirm(t("settings.standConfirm", { zeit }))) return;
    setLaeuft(true);
    try {
      await api.restoreSnapshot(stand.name);
      await load();
      staendeLaden();
      setMessage({ kind: "ok", text: t("settings.standDone", { zeit }) });
    } catch (error) {
      melde(error);
    } finally {
      setLaeuft(false);
    }
  };

  if (!config || !device) return null;

  const importFile = async (file: File) => {
    try {
      const payload = JSON.parse(await file.text());
      if (!importMerge && !window.confirm(t("settings.importConfirm"))) return;
      await api.importConfig(payload, importMerge);
      await load();
      setMessage({ kind: "ok", text: t("settings.importDone") });
    } catch (error) {
      setMessage({
        kind: "error",
        text: t("settings.importFailed", {
          error: error instanceof Error ? error.message : String(error),
        }),
      });
    }
  };

  return (
    <div className="page-view">
      <div className="settings-layout">
        <div className="settings-side">
          <h2>{t("settings.title")}</h2>
          <SettingsNav content={cards} />
        </div>
        <div className="settings-cards" ref={cards}>
          <section className="settings-card">
            <h3>{t("settings.general")}</h3>

            <div className="field">
              <label htmlFor="language">{t("settings.language")}</label>
              <select
                id="language"
                value={config.app.language}
                onChange={(event) =>
                  void patchApp({ language: event.target.value as "de" | "en" })
                }
              >
                {SUPPORTED_LANGUAGES.map((language) => (
                  <option key={language} value={language}>
                    {t(`settings.languages.${language}`)}
                  </option>
                ))}
              </select>
            </div>

            <AutostartField />
          </section>

          <UpdateCard />

          <DecksCard />

          <section className="settings-card">
            <h3>
              {t("settings.device")}
              {decks.length > 1 && (
                <small className="card-subtitle">
                  {decks.find((deck) => deck.id === activeDeck)?.name ?? ""}
                </small>
              )}
            </h3>
            {decks.length > 1 && <p className="hint">{t("settings.perDeckHint")}</p>}

            {/* Ein Overlay hat kein Licht zu regeln. */}
            {decks.find((deck) => deck.id === activeDeck)?.kind !== "virtual" && (
              <NumberField
                label={`${t("settings.brightness")} (%)`}
                value={device.brightness}
                min={5}
                max={100}
                onChange={(value) => void patchDeck((draft) => ({ ...draft, brightness: value }))}
              />
            )}

            <NumberField
              label={`${t("settings.idleDim")} (${t("settings.seconds")})`}
              help={t("settings.idleDimHint")}
              value={device.idle_dim_after_s}
              min={0}
              max={7200}
              onChange={(value) =>
                void patchDeck((draft) => ({ ...draft, idle_dim_after_s: value }))
              }
            />

            <NumberField
              label={`${t("settings.idleBrightness")} (%)`}
              value={device.idle_brightness}
              min={0}
              max={100}
              onChange={(value) =>
                void patchDeck((draft) => ({ ...draft, idle_brightness: value }))
              }
            />

            <NumberField
              label={`${t("settings.longPressMs")} (${t("settings.milliseconds")})`}
              value={device.long_press_ms}
              min={150}
              max={3000}
              step={50}
              onChange={(value) =>
                void patchDeck((draft) => ({ ...draft, long_press_ms: value }))
              }
            />

            <NumberField
              label={`${t("settings.doublePressMs")} (${t("settings.milliseconds")})`}
              help={t("settings.doublePressHint")}
              value={device.double_press_ms}
              min={120}
              max={1000}
              step={20}
              onChange={(value) =>
                void patchDeck((draft) => ({ ...draft, double_press_ms: value }))
              }
            />

            <label className="checkbox">
              <input
                type="checkbox"
                checked={device.animations}
                onChange={(event) =>
                  void patchDeck((draft) => ({
                    ...draft,
                    animations: event.target.checked,
                  }))
                }
              />
              <span>{t("settings.animations")}</span>
            </label>
            <small className="help">{t("settings.animationsHint")}</small>

            {device.animations && (
              <NumberField
                label={t("settings.animationFps")}
                value={device.animation_fps}
                min={1}
                max={30}
                onChange={(value) =>
                  void patchDeck((draft) => ({ ...draft, animation_fps: value }))
                }
              />
            )}

            <NumberField
              label={`${t("settings.tickInterval")} (${t("settings.seconds")})`}
              value={device.tick_interval_s}
              min={0.2}
              max={10}
              step={0.1}
              onChange={(value) =>
                void patchDeck((draft) => ({ ...draft, tick_interval_s: value }))
              }
            />
          </section>

          <ScreensaverCard />

          <section className="settings-card">
            <h3>{t("settings.touchstrip")}</h3>

            <label className="checkbox">
              <input
                type="checkbox"
                checked={device.swipe_switches_page}
                onChange={(event) =>
                  void patchDeck((draft) => ({
                    ...draft,
                    swipe_switches_page: event.target.checked,
                  }))
                }
              />
              <span>{t("settings.swipeSwitchesPage")}</span>
            </label>
            <small className="help">{t("settings.swipeHint")}</small>

            {device.swipe_switches_page && (
              <>
                <NumberField
                  label={`${t("settings.swipeDistance")} (${t("settings.pixels")})`}
                  value={device.swipe_min_distance}
                  min={20}
                  max={400}
                  step={10}
                  onChange={(value) =>
                    void patchDeck((draft) => ({ ...draft, swipe_min_distance: value }))
                  }
                />

                <label className="checkbox">
                  <input
                    type="checkbox"
                    checked={device.swipe_wraps}
                    onChange={(event) =>
                      void patchDeck((draft) => ({
                        ...draft,
                        swipe_wraps: event.target.checked,
                      }))
                    }
                  />
                  <span>{t("settings.swipeWraps")}</span>
                </label>
              </>
            )}
          </section>

          <section className="settings-card">
            <h3>{t("settings.backup")}</h3>

            <div className="row">
              <a className="btn" href={api.exportUrl()} download="streamdeck-config.json">
                {t("settings.export")}
              </a>
              <button type="button" className="btn" onClick={() => fileInput.current?.click()}>
                {t("settings.import")}
              </button>
              <input
                ref={fileInput}
                type="file"
                accept="application/json,.json"
                hidden
                onChange={(event) => {
                  const file = event.target.files?.[0];
                  if (file) void importFile(file);
                  event.target.value = "";
                }}
              />
            </div>
            <small className="help">{t("settings.exportHint")}</small>

            <label className="checkbox">
              <input
                type="checkbox"
                checked={importMerge}
                onChange={(event) => setImportMerge(event.target.checked)}
              />
              <span>{t("settings.importMerge")}</span>
            </label>

            <h4>{t("settings.paket")}</h4>
            <div className="row">
              <a className="btn" href={api.backupUrl()}>
                {t("settings.paketLaden")}
              </a>
              <button
                type="button"
                className="btn"
                disabled={laeuft}
                onClick={() => paketInput.current?.click()}
              >
                {t("settings.paketEinspielen")}
              </button>
              <input
                ref={paketInput}
                type="file"
                accept="application/zip,.zip"
                hidden
                onChange={(event) => {
                  const file = event.target.files?.[0];
                  if (file) void paketEinspielen(file);
                  event.target.value = "";
                }}
              />
            </div>
            <small className="help">{t("settings.paketHint")}</small>

            {/* Zugeklappt, weil die Liste sonst die halbe Seite einnimmt und
                man sie an den meisten Tagen gar nicht braucht. */}
            <details className="staende">
              <summary>
                {t("settings.staende")}
                <span className="hint"> ({staende.length})</span>
              </summary>
              <small className="help">{t("settings.staendeHint")}</small>
              {staende.length === 0 ? (
                <p className="hint">{t("settings.staendeKeine")}</p>
              ) : (
                <ul className="standliste">
                  {staende.map((stand) => (
                    <li key={stand.name}>
                      <span>{alsZeit(stand.saved_at)}</span>
                      <span className="hint">{Math.round(stand.size / 1024)} kB</span>
                      <button
                        type="button"
                        className="btn small"
                        disabled={laeuft}
                        onClick={() => void standZurueck(stand)}
                      >
                        {t("settings.standZurueck")}
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </details>

            {message && (
              <p className={message.kind === "ok" ? "saved-hint" : "error-text"}>
                {message.text}
              </p>
            )}
          </section>

          <SessionCard />

          <KiCard />
        </div>
      </div>

      {fehlend.length > 0 && (
        <FehlendePlugins liste={fehlend} onClose={() => setFehlend([])} />
      )}
    </div>
  );
}

/**
 * Was diese Sitzung hergibt — und was nicht.
 *
 * Ohne diese Karte wäre die Aktionsbibliothek ein Rätsel: Aktionen, die es
 * auf einem anderen Rechner gibt, fehlen hier einfach. Hier steht, woran
 * das liegt, und zwar mit dem Grund, den das Backend beim Abtasten
 * festgestellt hat — nicht mit einer Vermutung.
 */
function SessionCard() {
  const { t, i18n } = useTranslation();
  const [daten, setDaten] = useState<SessionCapabilities | null>(null);
  const [laeuft, setLaeuft] = useState(false);

  useEffect(() => {
    api.session().then(setDaten).catch(() => undefined);
  }, []);

  // Nach einer Nachinstallation noch einmal nachsehen: Ohne das bliebe die
  // Aktion bis zum nächsten Backend-Start verschwunden, obwohl sie längst
  // funktionieren würde.
  const erneutPruefen = async () => {
    setLaeuft(true);
    try {
      setDaten(await api.refreshSession());
      // Die Aktionsbibliothek hängt an denselben Angaben.
      await useStore.getState().load();
    } catch {
      /* Beim nächsten Versuch wieder */
    } finally {
      setLaeuft(false);
    }
  };

  if (!daten) return null;

  const fehlend = daten.capabilities.filter((c) => !c.available);

  return (
    <section className="settings-card">
      <h3>{t("session.title")}</h3>
      <p className="help">
        {t("session.intro", {
          desktop: daten.session.desktop || t("session.unknown"),
          server: daten.session.display_server || t("session.unknown"),
        })}
      </p>

      <ul className="session-list">
        {daten.capabilities.map((cap) => (
          <li key={cap.id} className={cap.available ? "is-available" : "is-missing"}>
            <span className="session-name">
              {i18n.exists(`session.caps.${cap.id}`) ? t(`session.caps.${cap.id}`) : cap.id}
            </span>
            <span className="session-detail">
              {cap.available ? cap.provider : cap.reason}
            </span>
          </li>
        ))}
      </ul>

      {fehlend.length > 0 && (
        <p className="help">{t("session.missingHint", { count: fehlend.length })}</p>
      )}

      <button
        type="button"
        className="btn small session-recheck"
        onClick={() => void erneutPruefen()}
        disabled={laeuft}
      >
        {laeuft ? t("session.checking") : t("session.recheck")}
      </button>
    </section>
  );
}

/**
 * Die angeschlossenen (und die früher einmal angeschlossenen) Decks.
 *
 * Sichtbar nur, wenn es mehr als eines gibt oder eines fehlt — bei genau
 * einem Gerät wäre die Liste eine Zeile mit dem, was oben rechts ohnehin
 * steht.
 */
function DecksCard() {
  /** Warum es hier kein Overlay geben kann. Leer, wenn es geht oder noch nichts bekannt ist. */
  const [overlaySperre, setOverlaySperre] = useState("");
  useEffect(() => {
    api
      .session()
      .then((daten) => {
        const overlay = daten.capabilities.find((c) => c.id === "overlay");
        setOverlaySperre(overlay && !overlay.available ? overlay.reason : "");
      })
      .catch(() => undefined);
  }, []);

  const { t } = useTranslation();
  const decks = useStore((s) => s.decks);
  const activeDeck = useStore((s) => s.activeDeck);
  const selectDeck = useStore((s) => s.selectDeck);
  const renameDeck = useStore((s) => s.renameDeck);
  const forgetDeck = useStore((s) => s.forgetDeck);
  const createVirtual = useStore((s) => s.createVirtualDeck);
  const createNetwork = useStore((s) => s.createNetworkDeck);
  const netzPort = useStore((s) => s.config?.app.network_port);

  return (
    <section className="settings-card">
      <h3>{t("decks.title")}</h3>
      <p className="hint">{t("decks.hint")}</p>

      <ul className="deck-list">
        {decks.map((deck) => {
          const virtuell = deck.kind === "virtual";
          const imNetz = deck.kind === "network";
          const ohneGeraet = virtuell || imNetz;
          return (
            <li key={deck.id} className={deck.id === activeDeck ? "active" : ""}>
              <span className={deck.connected ? "dot ok" : "dot bad"} />
              <input
                type="text"
                value={deck.name}
                aria-label={t("decks.name")}
                onChange={(event) => void renameDeck(deck.id, event.target.value)}
              />
              <small>
                {virtuell
                  ? t("decks.virtual")
                  : imNetz
                    ? t("decks.network")
                    : deck.deck_type || "---"}
                {!ohneGeraet && deck.serial ? ` · ${deck.serial}` : ""}
                {ohneGeraet || deck.connected ? "" : ` · ${t("decks.notConnected")}`}
                {/* Ohne Passwort steht das Deck still — das gehört in die
                    Liste, nicht nur in die Detailansicht. */}
                {imNetz && !deck.has_password ? ` · ${t("decks.networkNoPasswordShort")}` : ""}
                {imNetz && deck.network_running ? ` · ${t("decks.networkLive")}` : ""}
              </small>

              <div className="row">
                <button
                  type="button"
                  className="btn small"
                  disabled={deck.id === activeDeck}
                  onClick={() => void selectDeck(deck.id)}
                >
                  {t("decks.edit")}
                </button>

                {(ohneGeraet || !deck.connected) && decks.length > 1 && (
                  <button
                    type="button"
                    className="btn small danger"
                    onClick={() => {
                      if (window.confirm(t("decks.forgetConfirm", { name: deck.name })))
                        void forgetDeck(deck.id);
                    }}
                  >
                    {t("decks.forget")}
                  </button>
                )}
              </div>

            </li>
          );
        })}
      </ul>

      <div className="row">
        {/* Grau statt versteckt: So sieht man, dass es das gäbe und warum nicht. */}
        <button
          type="button"
          className="btn"
          disabled={Boolean(overlaySperre)}
          title={overlaySperre}
          onClick={() =>
            void createVirtual({
              name: t("decks.newVirtualName"),
              columns: 4,
              rows: 2,
              dials: 0,
            })
          }
        >
          + {t("decks.addVirtual")}
        </button>

        <button
          type="button"
          className="btn"
          onClick={() =>
            void createNetwork({
              name: t("decks.newNetworkName"),
              columns: 4,
              rows: 2,
              dials: 0,
            })
          }
        >
          + {t("decks.addNetwork")}
        </button>
      </div>
      <small className="help">{overlaySperre || t("decks.addVirtualHint")}</small>
      <small className="help">{t("decks.addNetworkHint")}</small>

      {netzPort !== undefined && <NetworkPortField key={netzPort} port={netzPort} />}
    </section>
  );
}

/** Port der Netz-Decks. Gilt erst mit dem Knopf, sonst wechselte er bei jeder Ziffer. */
function NetworkPortField({ port }: { port: number }) {
  const { t } = useTranslation();
  const [text, setText] = useState(String(port));
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const apply = async () => {
    const value = Number(text);
    if (!Number.isInteger(value) || value < 1024 || value > 65535) {
      setError(t("decks.networkPortRange"));
      return;
    }
    setBusy(true);
    setError("");
    try {
      // Den neuen Stand meldet das Backend mit der Konfiguration zurück.
      await api.setNetworkPort(value);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form
      className="field"
      onSubmit={(event) => {
        event.preventDefault();
        void apply();
      }}
    >
      <label htmlFor="network-port">{t("decks.networkPort")}</label>
      <div className="field-row field-row-action">
        <input
          id="network-port"
          type="text"
          inputMode="numeric"
          value={text}
          onChange={(event) => {
            setText(event.target.value.trim());
            setError("");
          }}
        />
        <button type="submit" className="btn" disabled={busy || text === String(port)}>
          {t("decks.networkPortApply")}
        </button>
      </div>
      {error ? (
        <small className="help error-text">{error}</small>
      ) : (
        <small className="help">{t("decks.networkPortHint")}</small>
      )}
    </form>
  );
}

/**
 * Schalter für den systemd-User-Dienst.
 *
 * Der Zustand kommt vom Backend, nicht aus der Config — maßgeblich ist, was
 * ``systemctl --user is-enabled`` sagt. Sonst würde die GUI „an“ anzeigen,
 * während der Dienst längst per Kommandozeile abgeschaltet wurde.
 */
function AutostartField() {
  const { t } = useTranslation();
  const [status, setStatus] = useState<AutostartStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.autostart().then(setStatus).catch(() => undefined);
  }, []);

  // Solange der Zustand unbekannt ist, gar nichts zeigen — ein Schalter, der
  // kurz auf „aus“ steht und dann springt, sieht nach einem Fehler aus.
  if (!status) return null;

  const toggle = async (enabled: boolean) => {
    setBusy(true);
    setError(null);
    try {
      setStatus(await api.setAutostart(enabled));
    } catch (cause) {
      setError(
        t("settings.autostartFailed", {
          error: cause instanceof Error ? cause.message : String(cause),
        }),
      );
      // Zurück auf den tatsächlichen Zustand — der Wunsch ist nicht die Lage.
      await api.autostart().then(setStatus).catch(() => undefined);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <label className="checkbox">
        <input
          type="checkbox"
          checked={status.enabled}
          disabled={!status.supported || busy}
          onChange={(event) => void toggle(event.target.checked)}
        />
        <span>{t("settings.autostart")}</span>
      </label>
      <small className="help">
        {status.supported
          ? t("settings.autostartHint")
          : t("settings.autostartUnavailable", { reason: status.reason })}
      </small>
      {error && <p className="error-text">{error}</p>}
    </>
  );
}
