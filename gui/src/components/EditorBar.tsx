import { useCallback, useState } from "react";
import { useTranslation } from "react-i18next";

import { useEditorShortcuts } from "../lib/shortcuts";
import { useStore } from "../store";
import { KeySearch } from "./KeySearch";
import { PageCrumbs } from "./PageTree";
import { UiIcon } from "./UiIcon";

/** Die Zeile über dem Deck: wo man ist, der Verlauf und die Tastensuche. */
export function EditorBar() {
  const { t } = useTranslation();
  const [searching, setSearching] = useState(false);
  const openSearch = useCallback(() => setSearching(true), []);
  useEditorShortcuts(openSearch);

  return (
    <div className="editor-bar">
      <PageCrumbs />
      <div className="editor-tools">
        {(["undo", "redo"] as const).map((way) => (
          <HistoryButton key={way} way={way} />
        ))}
        <button
          type="button"
          className="icon-btn"
          title={`${t("keySearch.title")} (${t("shortcuts.search")})`}
          aria-label={t("keySearch.title")}
          onClick={openSearch}
        >
          <UiIcon name="search" size={17} />
        </button>
      </div>
      {searching && <KeySearch onClose={() => setSearching(false)} />}
    </div>
  );
}

function HistoryButton({ way }: { way: "undo" | "redo" }) {
  const { t } = useTranslation();
  const next = useStore((s) => (way === "undo" ? s.undoStack : s.redoStack).at(-1)?.label);
  const run = useStore((s) => s[way]);
  const name = t(`history.${way}`);

  return (
    <button
      type="button"
      className="icon-btn"
      disabled={!next}
      aria-label={name}
      title={
        next
          ? `${name}: ${t(`history.labels.${next}`)} (${t(`shortcuts.${way}`)})`
          : t(`history.${way}Empty`)
      }
      onClick={() => void run()}
    >
      <UiIcon name={way} size={17} />
    </button>
  );
}
