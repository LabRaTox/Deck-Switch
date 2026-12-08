import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { api, type McpInfo } from "../api/client";

/**
 * Wie ein KI-Assistent ans Deck kommt, und was er dort darf.
 *
 * Die Freigabe selbst geschieht je Taste im Inspector. Hier steht, wie man
 * einen Assistenten anbindet, und welche Tasten er gerade sehen würde.
 */
export function KiCard() {
  const { t } = useTranslation();
  const [info, setInfo] = useState<McpInfo | null>(null);

  useEffect(() => {
    let aktiv = true;
    api
      .mcpInfo()
      .then((daten) => aktiv && setInfo(daten))
      .catch(() => aktiv && setInfo(null));
    return () => {
      aktiv = false;
    };
  }, []);

  if (!info) return null;

  return (
    <section className="settings-card">
      <h3>{t("ki.title")}</h3>
      <p className="help">{t("ki.intro")}</p>

      <div className="field">
        <span className="field-label">{t("ki.http")}</span>
        <code className="ki-befehl">{`claude mcp add --transport http deckswitch ${info.url}`}</code>
      </div>
      <div className="field">
        <span className="field-label">{t("ki.stdio")}</span>
        <code className="ki-befehl">{info.stdio}</code>
      </div>

      <h4 className="section-title">{t("ki.released", { count: info.actions.length })}</h4>
      {info.actions.length === 0 ? (
        <p className="hint">{t("ki.none")}</p>
      ) : (
        <ul className="ki-liste">
          {info.actions.map((aktion) => (
            <li key={aktion.id}>
              <strong>{aktion.name}</strong>
              <span className="hint">
                {aktion.description || t("ki.noDescription")} · {aktion.profile} / {aktion.page}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
