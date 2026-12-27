import { useCallback, useEffect, useRef, useState, type RefObject } from "react";
import { useTranslation } from "react-i18next";

const CARDS = ":scope > .settings-card";

/** Titel einer Karte ohne den Untertitel mit dem Decknamen. */
const titleOf = (card: Element) =>
  card.querySelector("h3")?.firstChild?.textContent?.trim() ?? "";

/**
 * Das Menü links neben den Einstellungen. Ein Klick scrollt zur Karte.
 *
 * Die Einträge kommen aus den Karten selbst: Manche erscheinen erst, wenn
 * das Backend geantwortet hat, und eine zweite Liste liefe irgendwann
 * auseinander.
 */
export function SettingsNav({ content }: { content: RefObject<HTMLDivElement | null> }) {
  const { t } = useTranslation();
  const [titles, setTitles] = useState<string[]>([]);
  const [active, setActive] = useState(0);
  /** Nach einem Klick gilt dessen Karte, bis der Nutzer selbst scrollt. */
  const pinned = useRef(false);

  const cards = useCallback(
    () => [...(content.current?.querySelectorAll<HTMLElement>(CARDS) ?? [])],
    [content],
  );

  useEffect(() => {
    const root = content.current;
    const scroller = root?.closest<HTMLElement>(".page-view");
    if (!root || !scroller) return;

    // Die Messlinie wandert beim Scrollen von oben nach unten durch das
    // Bild. So kommen auch die letzten Karten an die Reihe, die nie bis
    // an den oberen Rand gelangen.
    const follow = () => {
      if (pinned.current) return;
      const range = scroller.scrollHeight - scroller.clientHeight;
      const share = range > 0 ? scroller.scrollTop / range : 0;
      const line = scroller.getBoundingClientRect().top + share * scroller.clientHeight;
      const index = cards().findIndex((card) => card.getBoundingClientRect().bottom > line);
      setActive(index < 0 ? Math.max(0, cards().length - 1) : index);
    };
    const release = () => {
      pinned.current = false;
    };
    const read = () => {
      const next = cards().map(titleOf);
      setTitles((old) => (old.join("\n") === next.join("\n") ? old : next));
      follow();
    };

    read();
    const observer = new MutationObserver(read);
    observer.observe(root, { childList: true, subtree: true, characterData: true });
    scroller.addEventListener("scroll", follow, { passive: true });
    const gestures = ["wheel", "touchmove", "pointerdown", "keydown"] as const;
    for (const name of gestures) scroller.addEventListener(name, release, { passive: true });
    return () => {
      observer.disconnect();
      scroller.removeEventListener("scroll", follow);
      for (const name of gestures) scroller.removeEventListener(name, release);
    };
  }, [cards, content]);

  const jump = (index: number) => {
    pinned.current = true;
    setActive(index);
    const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    cards()[index]?.scrollIntoView({ behavior: calm ? "auto" : "smooth", block: "start" });
  };

  return (
    <nav className="settings-nav" aria-label={t("settings.title")}>
      {titles.map((title, index) => (
        <button
          key={title}
          type="button"
          className={index === active ? "kategorie aktiv" : "kategorie"}
          aria-current={index === active ? "true" : undefined}
          onClick={() => jump(index)}
        >
          {title}
        </button>
      ))}
    </nav>
  );
}
