import { useState, type CSSProperties } from "react";
import { useTranslation } from "react-i18next";

import { api } from "../api/client";
import { localized } from "../i18n";
import { toError, useStore, vorschauStand } from "../store";
import type { ActionDescriptor, InputType, PluginInfo, Slot } from "../types";
import { DRAG_MIME, type ActionDragPayload } from "./ActionLibrary";
import { ContextMenu, type MenuItem } from "./ContextMenu";

const SLOT_MIME = "application/x-streamdeck-slot";

/**
 * Erzeugt eine frische Belegung aus einer Aktion.
 *
 * Icons bleiben absichtlich leer: das Backend greift dann auf `default_icon`
 * aus dem Manifest zurück. Erst wenn der User bewusst ein Icon wählt, wird
 * das hier hart eingetragen.
 */
export function makeSlot(
  plugin: PluginInfo,
  action: ActionDescriptor,
  language: string,
): Slot {
  const settings: Record<string, unknown> = {};
  for (const field of action.settings_schema) {
    if (field.default !== null && field.default !== undefined) {
      settings[field.key] = field.default;
    }
  }

  return {
    plugin_id: plugin.id,
    action_id: action.id,
    settings,
    appearance: {
      icon_by_state: {},
      icon_size: 55,
      label_text: localized(action.default_label, language),
      label_size: 16,
      label_color: "#ffffff",
      label_position: "bottom",
      show_label: true,
      label_font: "",
      label_bold: false,
      label_italic: false,
      label_underline: false,
      label_align: "center",
      background: {
        kind: "solid",
        color: "#000000",
        color2: "#1a1a1a",
        direction: "vertical",
        intensity: 12,
        accent: null,
        upload: null,
        fit: "cover",
        opacity: 100,
      },
    },
    long_press: null,
    double_press: null,
    turn_left: null,
    turn_right: null,
    turn_every: 2,
    steps: [],
    steps_off: [],
    repeat: false,
    toggled: false,
    stack: [],
  };
}

/**
 * Die Deck-Ansicht: 4×2 Tasten oben, darunter der durchgehende Touchstrip
 * mit den vier Dial-Segmenten — im selben Seitenverhältnis wie das Gerät.
 */
export function DeckGrid() {
  const { t } = useTranslation();
  const device = useStore((s) => s.device);

  // Ohne verbundenes Gerät die Geometrie des Stream Deck+ annehmen — damit
  // sich Belegungen auch vorbereiten lassen, wenn das Deck gerade absteckt.
  const keyCount = device?.key_count || 8;
  const columns = device?.key_columns || 4;
  const dialCount = device?.dial_count ?? 4;

  // Obergrenze für eine Kachel, gestaffelt nach Spaltenzahl. Größer wird
  // eine Taste nie — das Raster füllt die Editor-Spalte nicht aus, wenn das
  // Deck klein ist. Kleiner dagegen schon: Reicht der Platz nicht, teilen
  // sich die Spalten die vorhandene Breite (siehe .key-grid im CSS). Ein XL
  // braucht bei 76 px rund 726 px, die Editor-Spalte bietet in einem 1440
  // breiten Fenster aber nur 564 — ohne das Schrumpfen fehlten zwei Spalten.
  const tileSize = columns >= 8 ? 76 : columns >= 5 ? 96 : 118;

  // Untergrenze, damit das Schrumpfen nicht in Unbrauchbarkeit kippt: ohne
  // sie blieben von einer Taste in einem schmalen Fenster 50 px übrig, beim
  // XL keine 20. 72 px sind für jedes Modell gleich — eine Taste ist eine
  // Taste, egal wie viele davon nebeneinander liegen. Reicht der Platz
  // dafür nicht, scrollt der Bereich (siehe .deck-section.keys im CSS).
  const tileMin = Math.min(tileSize, 72);

  return (
    <div
      className="deck"
      style={
        {
          "--spalten": columns,
          "--dials": Math.max(1, dialCount),
          "--kachel": `${tileSize}px`,
          "--kachel-min": `${tileMin}px`,
        } as CSSProperties
      }
    >
      <section className="deck-section keys">
        <h3>{t("grid.keys")}</h3>
        <div className="key-grid">
          {Array.from({ length: keyCount }, (_, index) => (
            <SlotTile key={index} inputType="key" index={index} />
          ))}
        </div>
      </section>

      {/* Die Infoleiste des Neo sitzt unter den Tasten, links und rechts
          davon die Touch-Tasten zum Blättern. Belegen lässt sich nur die
          Leiste selbst. */}
      {device?.has_infobar && (
        <section className="deck-section infobar">
          <h3>{t("grid.infobar")}</h3>
          <div className="infobar-row">
            <span className="touch-key" aria-hidden="true">‹</span>
            <SlotTile inputType="infobar" index={0} />
            <span className="touch-key" aria-hidden="true">›</span>
          </div>
          <p className="hint">{t("grid.infobarHint")}</p>
        </section>
      )}

      {/* Dials gibt es beim Plus, beim + XL und beim Studio. Bei allen
          anderen Modellen entfällt der ganze Abschnitt, statt leer
          dazustehen. */}
      {dialCount > 0 && (
        <section className="deck-section dials">
          <h3>{t("grid.dials")}</h3>
          <div className="dial-strip">
            {Array.from({ length: dialCount }, (_, index) => (
              <SlotTile key={index} inputType="dial" index={index} />
            ))}
          </div>
          <div className="dial-knobs">
            {Array.from({ length: dialCount }, (_, index) => (
              <span key={index} className="knob" aria-hidden="true" />
            ))}
          </div>
        </section>
      )}
    </div>
  );
}

function SlotTile({
  inputType,
  index,
}: {
  inputType: InputType;
  index: number;
}) {
  const { t, i18n } = useTranslation();
  const [dropActive, setDropActive] = useState(false);
  const [menuAt, setMenuAt] = useState<{ x: number; y: number } | null>(null);

  // Die Seite, die auch ``slotAt`` zeigt: Steht die gemerkte ID nicht im
  // Profil, fällt beides auf die Startseite zurück, statt auseinanderzulaufen.
  const pageId = useStore((s) => s.currentPage()?.id ?? s.currentPageId);
  const previewVersion = useStore((s) => vorschauStand(s, pageId, inputType, index));
  // Schmale Abfragen: Jede Kachel zeichnet sich nur neu, wenn sich für sie
  // etwas ändert, nicht bei jeder Auswahl einer anderen Kachel.
  const selected = useStore(
    (s) => s.selection?.inputType === inputType && s.selection.index === index,
  );
  const select = useStore((s) => s.select);
  const setSlot = useStore((s) => s.setSlot);
  const moveSlot = useStore((s) => s.moveSlot);
  const copySlot = useStore((s) => s.copySlot);
  const cutSlot = useStore((s) => s.cutSlot);
  const pasteSlot = useStore((s) => s.pasteSlot);
  const canPasteInto = useStore((s) => s.canPasteInto);
  const clipboard = useStore((s) => s.clipboard !== null);
  const slot = useStore((s) =>
    s.slotAt({ inputType, index }),
  );
  const plugin = useStore((s) => s.plugins.find((p) => p.id === slot?.plugin_id));
  const action = plugin?.manifest.actions.find((a) => a.id === slot?.action_id);

  const handleDrop = async (event: React.DragEvent) => {
    event.preventDefault();
    setDropActive(false);

    const slotPayload = event.dataTransfer.getData(SLOT_MIME);
    if (slotPayload) {
      const from = JSON.parse(slotPayload) as { inputType: InputType; index: number };
      await moveSlot(from, { inputType, index });
      return;
    }

    const actionPayload = event.dataTransfer.getData(DRAG_MIME);
    if (!actionPayload) return;
    const { plugin_id, action_id } = JSON.parse(actionPayload) as ActionDragPayload;

    const targetPlugin = useStore.getState().plugins.find((p) => p.id === plugin_id);
    const targetAction = targetPlugin?.manifest.actions.find((a) => a.id === action_id);
    if (!targetPlugin || !targetAction) return;
    // Aktionen, die diese Eingabeart nicht können, gar nicht erst ablegen.
    if (!targetAction.inputs.includes(inputType)) return;

    await setSlot(inputType, index, makeSlot(targetPlugin, targetAction, i18n.language));
    select({ inputType, index });
  };

  const accepts = (event: React.DragEvent) => {
    const types = Array.from(event.dataTransfer.types);
    return types.includes(DRAG_MIME) || types.includes(SLOT_MIME);
  };

  const here = { inputType, index };
  const pasteFits = canPasteInto(inputType);

  const menuItems: MenuItem[] = [
    {
      key: "copy",
      label: t("grid.copy"),
      shortcut: t("shortcuts.copy"),
      disabled: !slot,
      onSelect: () => copySlot(here),
    },
    {
      key: "cut",
      label: t("grid.cut"),
      shortcut: t("shortcuts.cut"),
      disabled: !slot,
      onSelect: () => void cutSlot(here),
    },
    {
      key: "paste",
      label: t("grid.paste"),
      shortcut: t("shortcuts.paste"),
      disabled: !clipboard || !pasteFits,
      // Gesperrt heißt hier zweierlei — leere Ablage oder unpassende
      // Eingabeart. Ohne Begründung rätselt man, welches davon zutrifft.
      hint: !clipboard
        ? t("grid.pasteEmpty")
        : t("grid.pasteWrongInput", {
            input: t(
              inputType === "key" ? "grid.aKey" : inputType === "dial" ? "grid.aDial" : "grid.anInfobar",
            ),
          }),
      onSelect: () => void pasteSlot(here),
    },
    {
      key: "delete",
      label: t("grid.delete"),
      shortcut: t("shortcuts.delete"),
      disabled: !slot,
      danger: true,
      separated: true,
      onSelect: () => void setSlot(inputType, index, null),
    },
  ];

  return (
    <div
      className={[
        "tile",
        inputType,
        selected ? "selected" : "",
        dropActive ? "drop" : "",
        slot ? "filled" : "empty",
      ]
        .filter(Boolean)
        .join(" ")}
      onClick={() => select({ inputType, index })}
      onContextMenu={(event) => {
        event.preventDefault();
        // Auswählen wie beim Linksklick — das Menü wirkt auf *diese* Kachel,
        // und der Inspektor soll dazu passen.
        select({ inputType, index });
        setMenuAt({ x: event.clientX, y: event.clientY });
      }}
      onDragOver={(event) => {
        if (!accepts(event)) return;
        event.preventDefault();
        event.dataTransfer.dropEffect = event.dataTransfer.types.includes(SLOT_MIME)
          ? "move"
          : "copy";
        setDropActive(true);
      }}
      onDragLeave={() => setDropActive(false)}
      onDrop={(event) => void handleDrop(event)}
      draggable={Boolean(slot)}
      onDragStart={(event) => {
        if (!slot) return;
        event.dataTransfer.setData(SLOT_MIME, JSON.stringify({ inputType, index }));
        event.dataTransfer.effectAllowed = "move";
      }}
      title={
        slot && action
          ? `${localized(plugin?.manifest.name, i18n.language)} · ${localized(action.name, i18n.language)}`
          : t("grid.empty")
      }
    >
      {slot ? (
        <img
          className="tile-preview"
          src={api.previewUrl(pageId, inputType, index, previewVersion)}
          alt=""
          draggable={false}
        />
      ) : (
        <span className="tile-placeholder">{dropActive ? t("grid.dropHere") : "+"}</span>
      )}

      {slot && (
        <div className="tile-actions">
          {inputType !== "infobar" && (
          <button
            type="button"
            title={t("grid.test")}
            onClick={(event) => {
              event.stopPropagation();
              void api
                .triggerSlot(pageId, inputType, index)
                .catch((fehler) => useStore.getState().pushError(toError(fehler, "trigger")));
            }}
          >
            ▶
          </button>
          )}
          <button
            type="button"
            title={t("grid.clear")}
            onClick={(event) => {
              event.stopPropagation();
              void setSlot(inputType, index, null);
            }}
          >
            ✕
          </button>
        </div>
      )}

      {inputType !== "infobar" && <span className="tile-index">{index + 1}</span>}

      {menuAt && (
        <ContextMenu
          x={menuAt.x}
          y={menuAt.y}
          items={menuItems}
          onClose={() => setMenuAt(null)}
        />
      )}
    </div>
  );
}
