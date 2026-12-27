import { useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { api, SYSTEM_ICONSET } from "../api/client";
import { MAX_HITS, searchKeys, type KeyHit } from "../lib/keySearch";
import { useStore } from "../store";
import { IconGlyph } from "./IconGlyph";
import { Modal } from "./Modal";

/** Findet eine Taste auf allen Seiten und in allen Profilen und springt hin. */
export function KeySearch({ onClose }: { onClose: () => void }) {
  const { t, i18n } = useTranslation();
  const config = useStore((s) => s.config);
  const plugins = useStore((s) => s.plugins);
  const goTo = useStore((s) => s.goTo);
  const [query, setQuery] = useState("");
  const [marked, setMarked] = useState(0);
  const list = useRef<HTMLUListElement>(null);

  const hits = useMemo(
    () => searchKeys(config, plugins, query, i18n.language),
    [config, plugins, query, i18n.language],
  );
  const shown = hits.slice(0, MAX_HITS);
  const current = Math.min(marked, shown.length - 1);

  useEffect(() => {
    list.current?.children[current]?.scrollIntoView({ block: "nearest" });
  }, [current]);

  const open = (hit: KeyHit) => {
    onClose();
    void goTo(hit.profile.id, hit.pageId, { inputType: hit.inputType, index: hit.index });
  };

  return (
    <Modal title={t("keySearch.title")} width={640} height={560} onClose={onClose}>
      <input
        autoFocus
        className="key-search"
        type="search"
        value={query}
        placeholder={t("keySearch.placeholder")}
        aria-label={t("keySearch.title")}
        onChange={(event) => {
          setQuery(event.target.value);
          setMarked(0);
        }}
        onKeyDown={(event) => {
          const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
          if (step) {
            event.preventDefault();
            setMarked(Math.max(0, Math.min(current + step, shown.length - 1)));
          } else if (event.key === "Enter" && shown[current]) {
            event.preventDefault();
            open(shown[current]);
          }
        }}
      />
      {!query.trim() ? (
        <p className="hint">{t("keySearch.hint")}</p>
      ) : shown.length === 0 ? (
        <p className="empty-note">{t("keySearch.none")}</p>
      ) : (
        <ul className="key-hits" ref={list}>
          {shown.map((hit, position) => (
            <li key={hit.key}>
              <Hit
                hit={hit}
                marked={position === current}
                onOpen={() => open(hit)}
                onMark={() => setMarked(position)}
              />
            </li>
          ))}
        </ul>
      )}
      {hits.length > MAX_HITS && (
        <p className="hint">{t("keySearch.more", { shown: MAX_HITS, count: hits.length })}</p>
      )}
    </Modal>
  );
}

function Hit({
  hit,
  marked,
  onOpen,
  onMark,
}: {
  hit: KeyHit;
  marked: boolean;
  onOpen: () => void;
  onMark: () => void;
}) {
  const { t } = useTranslation();
  const manyProfiles = useStore((s) => Object.keys(s.config?.profiles ?? {}).length > 1);
  // Zeigt kein Deck das Profil, wechselt beim Öffnen eines dorthin. Das
  // sieht man am Gerät, also steht es dabei.
  const switching = useStore((s) => {
    const target = s.deckFor(hit.profile.id);
    if (!target?.switches) return "";
    const deck = s.decks.find((d) => d.id === target.deck);
    return deck?.name || deck?.deck_type || "";
  });

  return (
    <button
      type="button"
      className={marked ? "key-hit marked" : "key-hit"}
      onClick={onOpen}
      onMouseMove={marked ? undefined : onMark}
    >
      <span className="action-icon">
        {hit.icon ? (
          <IconGlyph src={api.iconUrl(SYSTEM_ICONSET, hit.icon)} size={20} />
        ) : (
          <span className="action-icon-fallback" />
        )}
      </span>
      <span className="key-hit-text">
        <strong>{hit.title}</strong>
        <small>{hit.action}</small>
        {hit.match && (
          <small className="key-hit-match">
            {hit.match.part !== "main" && `${t(`keySearch.parts.${hit.match.part}`)}: `}
            {hit.match.text}
          </small>
        )}
      </span>
      <span className="key-hit-place">
        <span>
          {[...(manyProfiles ? [hit.profile.name] : []), ...hit.path].join(" › ")}
        </span>
        <small>{t(`keySearch.place.${hit.inputType}`, { number: hit.index + 1 })}</small>
        {switching && <small>{t("keySearch.switches", { deck: switching })}</small>}
      </span>
    </button>
  );
}
