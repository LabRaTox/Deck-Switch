import { useEffect } from "react";

import { useStore } from "../store";

/** Felder, in denen Strg+Z den getippten Text zurücknimmt und nicht das Deck. */
const TEXT_FIELDS =
  'input:not([type="checkbox"], [type="radio"], [type="range"], [type="color"], [type="button"]), textarea, [contenteditable="true"]';

/** Bedienelemente, in denen Strg+C und Entf nicht die Taste meinen. */
const FIELDS = "input, textarea, select, [contenteditable='true']";

/** Tastenkürzel des Editors. Sie gelten nur, solange er zu sehen ist. */
export function useEditorShortcuts(openSearch: () => void): void {
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.altKey || event.metaKey) return;
      // Liegt ein Dialog über dem Editor, gelten die Tasten ihm.
      if (document.querySelector(".modal-backdrop")) return;
      const target = event.target instanceof Element ? event.target : null;
      const action = actionFor(event, target, openSearch);
      if (!action) return;
      event.preventDefault();
      action();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [openSearch]);
}

function actionFor(
  event: KeyboardEvent,
  target: Element | null,
  openSearch: () => void,
): (() => void) | null {
  const store = useStore.getState();
  const { selection } = store;
  const key = event.key.toLowerCase();

  if (event.ctrlKey && key === "f" && !event.shiftKey) return openSearch;
  if (event.ctrlKey && !target?.closest(TEXT_FIELDS)) {
    if (key === "z" && !event.shiftKey) return () => void store.undo();
    if (key === "y" || (key === "z" && event.shiftKey)) return () => void store.redo();
  }

  if (!selection || event.shiftKey || target?.closest(FIELDS)) return null;
  const slot = store.slotAt(selection);
  if (!event.ctrlKey) {
    return key === "delete" && slot
      ? () => void store.setSlot(selection.inputType, selection.index, null)
      : null;
  }
  // Wer Text markiert hat, will den Text.
  if (key === "c" && slot && !window.getSelection()?.toString()) {
    return () => store.copySlot(selection);
  }
  if (key === "x" && slot) return () => void store.cutSlot(selection);
  if (key === "v" && store.canPasteInto(selection.inputType)) {
    return () => void store.pasteSlot(selection);
  }
  return null;
}
