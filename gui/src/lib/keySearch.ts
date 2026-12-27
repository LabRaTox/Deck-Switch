import { localized } from "../i18n";
import type { Config, InputType, PluginInfo, Profile, Slot } from "../types";
import { slotsOf } from "./history";

/** Mehr Treffer liest niemand, dann hilft nur ein genaueres Wort. */
export const MAX_HITS = 60;

/** An welcher Stelle einer Belegung eine Aktion hängt. */
export type PartKind =
  | "main"
  | "longPress"
  | "doublePress"
  | "turnLeft"
  | "turnRight"
  | "stack"
  | "step";

export interface KeyHit {
  key: string;
  profile: Profile;
  pageId: string;
  /** Namen der Seiten von der Wurzel bis hierher. */
  path: string[];
  inputType: InputType;
  index: number;
  slot: Slot;
  /** Beschriftung der Taste, sonst der Name der Aktion. */
  title: string;
  action: string;
  icon: string | null;
  /** Was außer Beschriftung und Aktion gepasst hat. */
  match: { part: PartKind; text: string } | null;
}

interface Part {
  kind: PartKind;
  /** Plugin und Aktion in der Sprache der Oberfläche. */
  name: string;
  settings: string[];
}

/**
 * Sucht in allen Belegungen aller Profile.
 *
 * Jedes Wort muss irgendwo vorkommen. Zuerst stehen Treffer in der
 * Beschriftung, dann in der Aktion, dann in Zusatzaktionen und Einstellungen,
 * zuletzt solche, bei denen nur die Seite oder das Profil passt.
 */
export function searchKeys(
  config: Config | null,
  plugins: PluginInfo[],
  query: string,
  language: string,
): KeyHit[] {
  const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  if (!config || words.length === 0) return [];
  const byId = new Map(plugins.map((plugin) => [plugin.id, plugin]));
  const matches = (...texts: string[]) => {
    const all = texts.join("\n").toLowerCase();
    return words.every((word) => all.includes(word));
  };

  const found: { rank: number; hit: KeyHit }[] = [];
  for (const profile of Object.values(config.profiles)) {
    for (const page of Object.values(profile.pages)) {
      const path = pathNames(profile, page.id);
      for (const { inputType, index, slot } of slotsOf(page)) {
        const parts = partsOf(slot, profile, byId, language);
        const [main, ...others] = parts;
        const action = byId
          .get(slot.plugin_id)
          ?.manifest.actions.find((a) => a.id === slot.action_id);
        const label = slot.appearance.label_text.replace(/\s+/g, " ").trim();
        const title = label || localized(action?.name, language) || main.name;

        const details = [
          ...others.map((part) => ({ part: part.kind, text: part.name })),
          ...parts.flatMap((part) => part.settings.map((text) => ({ part: part.kind, text }))),
        ];
        const everything = [title, main.name, ...details.map((d) => d.text)];
        const rank = matches(title)
          ? 0
          : matches(title, main.name)
            ? 1
            : matches(...everything)
              ? 2
              : matches(...everything, ...path, profile.name)
                ? 3
                : -1;
        if (rank < 0) continue;
        const partly = (text: string) => words.some((word) => text.toLowerCase().includes(word));
        found.push({
          rank,
          hit: {
            key: `${profile.id}|${page.id}|${inputType}|${index}`,
            profile,
            pageId: page.id,
            path,
            inputType,
            index,
            slot,
            title,
            action: main.name,
            icon: action?.default_icon ?? null,
            match: rank >= 2 ? (details.find((d) => partly(d.text)) ?? null) : null,
          },
        });
      }
    }
  }
  return found
    .sort((a, b) => a.rank - b.rank || a.hit.title.localeCompare(b.hit.title, language))
    .map(({ hit }) => hit);
}

/** Alles, was an einer Belegung hängt. Die Hauptaktion steht vorn. */
function partsOf(
  slot: Slot,
  profile: Profile,
  plugins: Map<string, PluginInfo>,
  language: string,
): Part[] {
  const part = (
    kind: PartKind,
    { plugin_id, action_id, settings }: Pick<Slot, "plugin_id" | "action_id" | "settings">,
  ): Part => {
    const manifest = plugins.get(plugin_id)?.manifest;
    const action = manifest?.actions.find((a) => a.id === action_id);
    return {
      kind,
      name: manifest
        ? [localized(manifest.name, language), localized(action?.name, language)]
            .filter(Boolean)
            .join(" · ")
        : plugin_id,
      settings: (action?.settings_schema ?? []).flatMap((field) => {
        const value = settings[field.key];
        // Kennwörter gehören in keine Trefferliste. Zahlen und Schalter
        // sagen ohne ihr Feld nichts.
        if (field.type === "password" || typeof value !== "string" || !value) return [];
        const option = field.options?.find((o) => o.value === value);
        // Eine Ordner-Taste kennt ihre Seite nur als Kennung.
        const text = option ? localized(option.label, language) : profile.pages[value]?.name;
        return [`${localized(field.label, language) || field.key}: ${text || value}`];
      }),
    };
  };

  const extra: [PartKind, Slot | null | undefined][] = [
    ["longPress", slot.long_press],
    ["doublePress", slot.double_press],
    ["turnLeft", slot.turn_left],
    ["turnRight", slot.turn_right],
  ];
  return [
    part("main", slot),
    ...extra.flatMap(([kind, inner]) => (inner ? [part(kind, inner)] : [])),
    ...[...(slot.steps ?? []), ...(slot.steps_off ?? [])]
      .filter((step) => step.kind === "action")
      .map((step) => part("step", step)),
    // Ein Eintrag im Stapel ist eine ganze Belegung mit eigener Beschriftung.
    ...(slot.stack ?? []).flatMap((inner) => {
      const [first, ...rest] = partsOf(inner, profile, plugins, language);
      const label = inner.appearance.label_text.trim();
      return [
        { ...first, kind: "stack" as const, name: label ? `${label} (${first.name})` : first.name },
        ...rest,
      ];
    }),
  ];
}

function pathNames(profile: Profile, pageId: string): string[] {
  const names: string[] = [];
  const seen = new Set<string>();
  let page = profile.pages[pageId];
  while (page && !seen.has(page.id)) {
    seen.add(page.id);
    names.unshift(page.name);
    page = profile.pages[page.parent_id ?? ""];
  }
  return names;
}
