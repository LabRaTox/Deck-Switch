/**
 * Der Weg, sich bei YouTube anzumelden.
 *
 * Derselbe Gerätecode wie bei Twitch: Das Plugin holt einen Code, hier
 * steht er, eingetippt wird er bei Google. Danach fragt diese Ansicht so
 * lange nach, bis das Plugin sagt, dass es geklappt hat.
 *
 * Das Nachfragen läuft im Takt, den Google vorgibt — schneller zu fragen
 * beantwortet es mit „slow_down" statt mit einem Token.
 */

import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { api } from "../api/client";
import { useStore } from "../store";

interface Stand {
  angemeldet?: boolean;
  konto?: string;
  fehler?: string;
}

interface Code {
  code: string;
  url: string;
  interval: number;
  saved?: boolean;
}

export function YouTubeVerbinden({
  werte,
  onGespeichert,
}: {
  /** Was gerade im Formular steht. */
  werte: Record<string, unknown>;
  /** Das Plugin hat die mitgeschickten Werte gespeichert. */
  onGespeichert: () => void;
}) {
  const { t } = useTranslation();
  // Nach dem An- und Abmelden ändert sich, was die Plugin-Karte über ihren
  // Zustand sagt. Ohne dieses Auffrischen stünde dort weiter „nicht mit
  // Twitch verbunden", bis jemand die Seite neu lädt.
  const ladePluginListe = useStore((s) => s.refreshPlugins);
  const [stand, setStand] = useState<Stand>({});
  const [code, setCode] = useState<Code | null>(null);
  const [laeuft, setLaeuft] = useState(false);
  const [fehler, setFehler] = useState("");
  const uhr = useRef<number | null>(null);
  // Zählt jede Anmelderunde. Eine Nachfrage, die noch unterwegs war, als
  // abgebrochen wurde, erkennt daran, dass sie nicht mehr gemeint ist, und
  // stellt sich nicht neu.
  const runde = useRef(0);

  useEffect(() => {
    api
      .pluginCommand("youtube", "status")
      .then((ergebnis) => setStand(ergebnis as unknown as Stand))
      .catch(() => undefined);
    // Ohne dieses Aufräumen liefe die Nachfrage weiter, wenn das Fenster
    // zugeht — und schriebe in eine Ansicht, die es nicht mehr gibt.
    return () => {
      runde.current += 1;
      if (uhr.current) window.clearTimeout(uhr.current);
    };
  }, []);

  function beende() {
    runde.current += 1;
    if (uhr.current) window.clearTimeout(uhr.current);
    uhr.current = null;
  }

  async function verbinden() {
    beende();
    const diese = runde.current;
    setFehler("");
    setLaeuft(true);
    try {
      // Was im Formular steht, geht mit. Gespeichert wird es vom Plugin.
      const gestartet = (await api.pluginCommand("youtube", "verbinden", {
        config: werte,
      })) as unknown as Code;
      if (gestartet.saved) onGespeichert();
      if (diese !== runde.current) return;
      setCode(gestartet);
      frage(Math.max(3, gestartet.interval || 5), diese);
    } catch (exc: unknown) {
      if (diese !== runde.current) return;
      setFehler(exc instanceof Error ? exc.message : String(exc));
      setLaeuft(false);
    }
  }

  function frage(sekunden: number, diese: number) {
    uhr.current = window.setTimeout(async () => {
      try {
        const antwort = (await api.pluginCommand("youtube", "nachfragen")) as unknown as Stand & {
          wartet?: boolean;
        };
        if (diese !== runde.current) return;
        if (antwort.angemeldet) {
          beende();
          setCode(null);
          setLaeuft(false);
          setStand(antwort);
          void ladePluginListe();
          return;
        }
        frage(sekunden, diese);
      } catch (exc: unknown) {
        if (diese !== runde.current) return;
        beende();
        setLaeuft(false);
        setCode(null);
        setFehler(exc instanceof Error ? exc.message : String(exc));
      }
    }, sekunden * 1000);
  }

  async function abmelden() {
    beende();
    setCode(null);
    setLaeuft(false);
    try {
      await api.pluginCommand("youtube", "abmelden");
      setStand({ angemeldet: false });
      void ladePluginListe();
    } catch (exc: unknown) {
      setFehler(exc instanceof Error ? exc.message : String(exc));
    }
  }

  if (stand.angemeldet) {
    return (
      <div className="youtube-verbinden">
        <span className="saved-hint">{t("plugins.youtubeConnected", { user: stand.konto })}</span>
        <button type="button" className="btn small" onClick={() => void abmelden()}>
          {t("plugins.youtubeForget")}
        </button>
      </div>
    );
  }

  return (
    <div className="youtube-verbinden">
      {!code && (
        <button
          type="button"
          className="btn primary"
          disabled={laeuft}
          onClick={() => void verbinden()}
        >
          {laeuft ? t("plugins.youtubeConnecting") : t("plugins.youtubeConnect")}
        </button>
      )}

      {code && (
        <div className="youtube-code">
          <p>{t("plugins.youtubeEnterCode")}</p>
          <strong>{code.code}</strong>
          {/* Fremde Adresse: eigenes Fenster, ohne Zugriff auf dieses. */}
          <a href={code.url} target="_blank" rel="noreferrer noopener">
            {t("plugins.youtubeOpenPage")}
          </a>
          <span className="hint">{t("plugins.youtubeWaiting")}</span>
          <button
            type="button"
            className="btn small"
            onClick={() => {
              beende();
              setCode(null);
              setLaeuft(false);
            }}
          >
            {t("common.cancel")}
          </button>
        </div>
      )}

      {(fehler || stand.fehler) && <span className="error-text">{fehler || stand.fehler}</span>}
    </div>
  );
}
