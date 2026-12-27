import { invoke, isTauri } from "@tauri-apps/api/core";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { api } from "../api/client";
import { vergleicheVersionen } from "../lib/versionen";
import { useStore } from "../store";
import type { UpdateStatus } from "../types";
import { Modal } from "./Modal";

/** Fassung dieser Oberfläche, beim Bauen aus package.json eingesetzt. */
declare const __APP_VERSION__: string;

/** Die Version, für die das Fenster schon einmal von selbst neu gestartet ist. */
const RESTARTED_KEY = "deckswitch.update-restarted";

const POLL_MS = 2000;

/** Im Browser genügt es, die Seite neu zu laden. */
async function restartWindow(): Promise<void> {
  if (isTauri()) await invoke("restart_window");
  else window.location.reload();
}

/** Fett und Code innerhalb einer Zeile, sonst nichts. */
function inline(text: string): ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`)/).map((part, index) => {
    if (part.startsWith("**") && part.length > 4) {
      return <strong key={index}>{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith("`") && part.length > 2) return <code key={index}>{part.slice(1, -1)}</code>;
    return part;
  });
}

/**
 * Die Notizen eines Releases: Überschriften, Listen und Absätze.
 *
 * Gebaut werden React-Elemente und kein HTML, damit aus dem Text eines
 * Releases nie etwas Ausführbares im Fenster wird.
 */
function ReleaseNotes({ notes }: { notes: string }) {
  const blocks: ReactNode[] = [];
  let items: string[] = [];
  let paragraph: string[] = [];
  const flush = () => {
    if (paragraph.length > 0) blocks.push(<p key={blocks.length}>{inline(paragraph.join(" "))}</p>);
    if (items.length > 0) {
      blocks.push(
        <ul key={blocks.length}>
          {items.map((item, index) => (
            <li key={index}>{inline(item)}</li>
          ))}
        </ul>,
      );
    }
    paragraph = [];
    items = [];
  };
  for (const line of notes.split(/\r?\n/)) {
    const heading = /^#{1,6}\s+(.*)/.exec(line);
    const item = /^[-*]\s+(.*)/.exec(line);
    if (heading) {
      flush();
      blocks.push(<h4 key={blocks.length}>{inline(heading[1])}</h4>);
    } else if (item) {
      if (paragraph.length > 0) flush();
      items.push(item[1]);
    } else if (!line.trim()) {
      flush();
    } else if (items.length > 0) {
      // Eingerückte Fortsetzung des letzten Punkts.
      items[items.length - 1] += ` ${line.trim()}`;
    } else {
      paragraph.push(line.trim());
    }
  }
  flush();
  return <div className="update-notes">{blocks}</div>;
}

const openDialog = () => useStore.setState({ updateDialog: true });

/** Der Knopf in der Kopfzeile. Zu sehen nur, wenn es eine neue Fassung gibt. */
export function UpdateButton() {
  const { t } = useTranslation();
  const update = useStore((s) => s.update);
  if (!update?.available || update.job?.phase === "running") return null;
  return (
    <button
      type="button"
      className="update-button"
      title={t("update.available", { version: update.available.version })}
      onClick={openDialog}
    >
      {t("update.button")}
    </button>
  );
}

/** Zeigt, was neu ist, und startet auf Wunsch die Installation. */
export function UpdateDialog() {
  const open = useStore((s) => s.updateDialog);
  const update = useStore((s) => s.update);
  if (!open || !update?.available) return null;
  return <UpdateDialogContent update={update} offered={update.available} />;
}

function UpdateDialogContent({
  update,
  offered,
}: {
  update: UpdateStatus;
  offered: NonNullable<UpdateStatus["available"]>;
}) {
  const { t } = useTranslation();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const close = useCallback(() => {
    // Solange die Installation anläuft, bleibt der Dialog stehen. Scheitert
    // sie dabei, stünde der Grund sonst nirgends.
    if (!busy) useStore.setState({ updateDialog: false });
  }, [busy]);

  const install = async () => {
    setBusy(true);
    setError("");
    try {
      // Ab hier berichtet das Banner.
      useStore.setState({
        update: await api.installUpdate(offered.version),
        updateDialog: false,
      });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
      setBusy(false);
    }
  };

  return (
    <Modal
      title={t("update.available", { version: offered.version })}
      onClose={close}
      width={720}
      footer={
        <>
          {error && <span className="error-text update-error">{error}</span>}
          <button type="button" className="btn" disabled={busy} onClick={close}>
            {t("update.later")}
          </button>
          {update.installable ? (
            <button
              type="button"
              className="btn primary"
              disabled={busy}
              onClick={() => void install()}
            >
              {busy ? t("update.preparing") : t("update.install")}
            </button>
          ) : (
            <a
              className="btn primary"
              href={offered.url}
              target="_blank"
              rel="noreferrer noopener"
            >
              {t("update.onGithub")}
            </a>
          )}
        </>
      }
    >
      <p className="hint">
        {t("update.installed", { version: update.current })}{" "}
        {t(
          update.installable
            ? "update.installHint"
            : update.kind === "checkout"
              ? "update.checkout"
              : "update.other",
        )}
      </p>
      {offered.notes && <ReleaseNotes notes={offered.notes} />}
    </Modal>
  );
}

/** Begleitet eine laufende Installation und meldet ihr Ergebnis. */
export function UpdateBanner() {
  const { t } = useTranslation();
  const update = useStore((s) => s.update);
  const version = useStore((s) => s.version);
  const refresh = useStore((s) => s.refreshUpdate);
  const [restartError, setRestartError] = useState("");

  const job = update?.job ?? null;
  const running = job?.phase === "running";
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => void refresh(), POLL_MS);
    return () => window.clearInterval(timer);
  }, [running, refresh]);

  // Das Fenster trägt seine Oberfläche in sich. Nach einem Update läuft noch
  // die alte, deshalb startet es neu, sobald die Installation durch ist.
  const outdated =
    update !== null &&
    !running &&
    job?.phase !== "failed" &&
    !job?.restart_needed &&
    version !== "" &&
    vergleicheVersionen(__APP_VERSION__, version) < 0;
  useEffect(() => {
    // Nur einmal je Version: Wurde die Programmdatei nicht mit erneuert, wäre
    // das Fenster danach genauso alt und startete endlos neu.
    if (!outdated || localStorage.getItem(RESTARTED_KEY) === version) return;
    localStorage.setItem(RESTARTED_KEY, version);
    restartWindow().catch((cause) => setRestartError(String(cause)));
  }, [outdated, version]);

  if (!update) return null;

  const dismiss = async () => {
    await api.dismissUpdate().then((next) => useStore.setState({ update: next })).catch(() => undefined);
  };

  if (running) {
    return (
      <div className="update-banner" role="status">
        <div className="update-text">
          <strong>{t("update.running", { version: job.to })}</strong>
          <small>{t("update.runningHint")}</small>
        </div>
      </div>
    );
  }

  if (job?.phase === "failed") {
    return (
      <div className="update-banner failed" role="alert">
        <div className="update-text">
          <strong>{t("update.failed", { version: job.to })}</strong>
          <span>{job.error}</span>
          <small>{t("update.log", { path: job.log })}</small>
        </div>
        <button type="button" className="btn small" onClick={() => void dismiss()}>
          {t("update.dismiss")}
        </button>
        {update.available && update.installable && (
          <button type="button" className="btn small primary" onClick={openDialog}>
            {t("update.retry")}
          </button>
        )}
      </div>
    );
  }

  if (job?.restart_needed) {
    return (
      <div className="update-banner" role="status">
        <div className="update-text">
          <strong>{t("update.restartBackend", { version: job.to })}</strong>
          <small>{t("update.restartBackendHint")}</small>
        </div>
      </div>
    );
  }

  // Zu sehen nur, wenn der eigene Neustart nichts geändert hat.
  if (outdated) {
    return (
      <div className="update-banner" role="status">
        <div className="update-text">
          <strong>{t("update.restartWindow")}</strong>
          <small>{t("update.restartWindowHint", { version })}</small>
          {restartError && <span className="error-text">{restartError}</span>}
        </div>
        <button
          type="button"
          className="btn small primary"
          onClick={() => void restartWindow().catch((cause) => setRestartError(String(cause)))}
        >
          {t("update.restart")}
        </button>
      </div>
    );
  }

  if (job?.phase === "done") {
    return (
      <div className="update-banner" role="status">
        <div className="update-text">
          <strong>{t("update.done", { version: job.to })}</strong>
        </div>
        <button type="button" className="btn small" onClick={() => void dismiss()}>
          {t("update.dismiss")}
        </button>
      </div>
    );
  }

  return null;
}

/** Karte in den Einstellungen: Schalter und Suche von Hand. */
export function UpdateCard() {
  const { t } = useTranslation();
  const update = useStore((s) => s.update);
  const enabled = useStore((s) => s.config?.app.update_check ?? true);
  const patchApp = useStore((s) => s.patchAppSettings);
  const [checking, setChecking] = useState(false);
  const [failure, setFailure] = useState("");

  if (!update) return null;
  const offered = update.available;

  const check = async () => {
    setChecking(true);
    setFailure("");
    try {
      useStore.setState({ update: await api.checkUpdate() });
    } catch (cause) {
      setFailure(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setChecking(false);
    }
  };

  return (
    <section className="settings-card">
      <h3>{t("update.title")}</h3>
      <label className="checkbox">
        <input
          type="checkbox"
          checked={enabled}
          onChange={(event) => void patchApp({ update_check: event.target.checked })}
        />
        <span>{t("update.auto")}</span>
      </label>
      <small className="help">{t("update.autoHint")}</small>

      <p>
        {offered
          ? t("update.available", { version: offered.version })
          : update.checked_at
            ? t("update.upToDate", { version: update.current })
            : t("update.installed", { version: update.current })}
      </p>
      {failure && <p className="error-text">{failure}</p>}

      <div className="row">
        <button type="button" className="btn small" disabled={checking} onClick={() => void check()}>
          {checking ? t("update.checking") : t("update.check")}
        </button>
        {offered && (
          <button type="button" className="btn small primary" onClick={openDialog}>
            {t("update.whatsNew")}
          </button>
        )}
      </div>
    </section>
  );
}
