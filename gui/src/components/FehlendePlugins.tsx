import { useState } from "react";
import { useTranslation } from "react-i18next";

import { api, type FehlendesPlugin } from "../api/client";
import { useStore } from "../store";
import { Modal } from "./Modal";

type Zustand = "offen" | "laeuft" | "fertig";

/**
 * Was ein eben eingespieltes Profil braucht und hier nicht vorfindet.
 *
 * Ohne diesen Dialog stünden die betroffenen Tasten einfach als Fehlerkachel
 * da. Hier steht je Plugin, was fehlt, und wo der Store es passend hat, lässt
 * es sich gleich installieren. Ein abgeschaltetes lässt sich einschalten.
 */
export function FehlendePlugins({
  liste,
  onClose,
}: {
  liste: FehlendesPlugin[];
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const reloadPlugins = useStore((s) => s.reloadPlugins);
  const setPluginEnabled = useStore((s) => s.setPluginEnabled);
  const [zustand, setZustand] = useState<Record<string, Zustand>>({});
  const [fehler, setFehler] = useState("");
  const [laedt, setLaedt] = useState(false);

  const installierbar = liste.filter((p) => p.store && zustand[p.id] !== "fertig");
  // Auch das Neuladen danach zählt: Liefe währenddessen eine weitere
  // Installation an, lüden zwei Durchgänge die Plugins übereinander.
  const beschaeftigt = laedt || Object.values(zustand).includes("laeuft");

  const setze = (id: string, wert: Zustand) =>
    setZustand((vorher) => ({ ...vorher, [id]: wert }));

  async function installiere(eintrag: FehlendesPlugin): Promise<boolean> {
    setze(eintrag.id, "laeuft");
    try {
      await api.storeInstall(eintrag.id, eintrag.store?.version ?? "");
      setze(eintrag.id, "fertig");
      return true;
    } catch (exc) {
      setze(eintrag.id, "offen");
      setFehler(exc instanceof Error ? exc.message : String(exc));
      return false;
    }
  }

  /** Installiert und lädt danach einmal neu, auch wenn etwas scheitert. */
  async function durchgang(eintraege: FehlendesPlugin[]) {
    setFehler("");
    setLaedt(true);
    try {
      let geschafft = 0;
      for (const eintrag of eintraege) {
        if (!(await installiere(eintrag))) break;
        geschafft += 1;
      }
      if (geschafft) await reloadPlugins();
    } catch (exc) {
      setFehler(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setLaedt(false);
    }
  }

  const einzeln = (eintrag: FehlendesPlugin) => durchgang([eintrag]);

  /** Nacheinander, weil jede Installation die Plugins neu lädt. */
  const alle = () => durchgang(installierbar);

  async function einschalten(eintrag: FehlendesPlugin) {
    setFehler("");
    setze(eintrag.id, "laeuft");
    try {
      await setPluginEnabled(eintrag.id, true);
      setze(eintrag.id, "fertig");
    } catch (exc) {
      setze(eintrag.id, "offen");
      setFehler(exc instanceof Error ? exc.message : String(exc));
    }
  }

  function lage(eintrag: FehlendesPlugin): string {
    if (eintrag.status === "disabled") return t("fehlend.abgeschaltet");
    if (eintrag.status === "outdated") {
      return t("fehlend.zuAlt", {
        installiert: eintrag.installed_version,
        noetig: eintrag.needed_version,
      });
    }
    return eintrag.needed_version
      ? t("fehlend.fehltVersion", { version: eintrag.needed_version })
      : t("fehlend.fehlt");
  }

  function aktion(eintrag: FehlendesPlugin) {
    const stand = zustand[eintrag.id] ?? "offen";
    if (stand === "fertig") {
      return <span className="fehlend-ok">{t("fehlend.erledigt")}</span>;
    }
    if (eintrag.status === "disabled") {
      return (
        <button
          type="button"
          className="btn small"
          disabled={beschaeftigt}
          onClick={() => void einschalten(eintrag)}
        >
          {stand === "laeuft" ? t("fehlend.laeuft") : t("fehlend.einschalten")}
        </button>
      );
    }
    if (eintrag.store) {
      return (
        <button
          type="button"
          className="btn small primary"
          disabled={beschaeftigt}
          onClick={() => void einzeln(eintrag)}
        >
          {stand === "laeuft"
            ? t("fehlend.laeuft")
            : t(eintrag.status === "outdated" ? "fehlend.aktualisieren" : "fehlend.installieren", {
                version: eintrag.store.version,
              })}
        </button>
      );
    }
    return null;
  }

  function grund(eintrag: FehlendesPlugin): string {
    if (eintrag.status === "disabled" || eintrag.store) return "";
    if (eintrag.builtin) return t("fehlend.eingebaut");
    return eintrag.store_error ?? t("fehlend.nichtImStore");
  }

  return (
    <Modal
      title={t("fehlend.titel")}
      width={620}
      onClose={onClose}
      footer={
        installierbar.length > 1 ? (
          <button
            type="button"
            className="btn primary"
            disabled={beschaeftigt}
            onClick={() => void alle()}
          >
            {t("fehlend.alle", { count: installierbar.length })}
          </button>
        ) : undefined
      }
    >
      <p className="hint">{t("fehlend.einleitung")}</p>
      {fehler && <p className="error-text">{fehler}</p>}
      <ul className="fehlend-liste">
        {liste.map((eintrag) => (
          <li key={eintrag.id}>
            <div className="fehlend-text">
              <strong>{eintrag.name}</strong>
              <span className="hint">{lage(eintrag)}</span>
              {grund(eintrag) && <span className="fehlend-grund">{grund(eintrag)}</span>}
            </div>
            {aktion(eintrag)}
          </li>
        ))}
      </ul>
    </Modal>
  );
}
