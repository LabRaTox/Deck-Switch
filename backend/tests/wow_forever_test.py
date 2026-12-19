"""Prüft das Plugin für WoW: Forever: Manifest, Tasten, Beschriftung, Symbole.

Gesendet wird nichts: Die virtuelle Tastatur ist eine Attrappe, die sich jede
Kombination merkt.

Aufruf:

    cd backend
    d=$(mktemp -d); env XDG_CONFIG_HOME=$d XDG_DATA_HOME=$d \\
        ../.venv/bin/python tests/wow_forever_test.py
"""
import _wache  # bricht ab, statt in die echte Config zu schreiben
_wache.sichere_umgebung()

import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

PLUGIN_DIR = pathlib.Path(__file__).resolve().parents[2] / "plugin-sources" / "wow-forever"
import _pluginlader  # noqa: E402
_pluginlader.ueberspringe_ohne(PLUGIN_DIR)

from deckswitch import texte  # noqa: E402
from deckswitch.config import Appearance, IconRef, Slot, default_config  # noqa: E402
from deckswitch.plugins.base import Manifest, Services, SlotContext  # noqa: E402
from deckswitch.services import input as input_dienst  # noqa: E402
from deckswitch.services.icons import IconService  # noqa: E402
from deckswitch.services.render import RenderService  # noqa: E402

from _pluginlader import lade  # noqa: E402

modul = lade(PLUGIN_DIR)
FAILS = []


def check(name, bedingung, detail=""):
    print(("  ✔ " if bedingung else "  ✘ ") + name + (f"  ({detail})" if detail else ""))
    if not bedingung:
        FAILS.append(name)


class FakeRuntime:
    def __init__(self):
        self.meldungen = []

    def request_redraw(self, ctx=None):
        pass

    def notify(self, level, message, **extra):
        self.meldungen.append((level, str(message)))

    def publish_plugin_status(self, plugin_id):
        pass


class FakeInput:
    def __init__(self):
        self.gesendet = []

    def send_combo(self, combo):
        self.gesendet.append(combo)


def mache_plugin(einstellungen=None):
    manifest = Manifest.model_validate(json.loads((PLUGIN_DIR / "manifest.json").read_text()))
    config = default_config()
    if einstellungen:
        config.plugin_settings["wow-forever"] = einstellungen
    icons = IconService()
    dienste = Services(audio=None, icons=icons, render=RenderService(icons),
                       runtime=FakeRuntime(), config=config, plugin_dir=PLUGIN_DIR)
    dienste.input = FakeInput()
    return modul.WowForeverPlugin(manifest, dienste)


def ctx_for(plugin, action, settings, *, label="", icon=None):
    aussehen = Appearance()
    aussehen.label_text = label
    if icon is not None:
        aussehen.icon_by_state = {"default": icon}
    slot = Slot(plugin_id="wow-forever", action_id=action, settings=settings, appearance=aussehen)
    return SlotContext(
        action_id=action, settings=settings, appearance=aussehen,
        input_type="key", index=0, page_id="p", profile_id="pr",
        size=(120, 120), services=plugin.services, slot=slot,
    )


print("Manifest")
manifest = json.loads((PLUGIN_DIR / "manifest.json").read_text())
m = Manifest.model_validate(manifest)
check("ist gültig", m.id == "wow-forever")
check("verlangt die App mit t()", m.min_app_version == "1.4.0")
check("kein Gedankenstrich in den Texten", "—" not in json.dumps(manifest, ensure_ascii=False))
funktionen = [o["value"] for a in manifest["actions"] if a["id"] in ("window", "control")
              for o in a["settings_schema"][0]["options"]]
schluessel = {f["key"] for f in manifest["config_schema"]}
check("jede Funktion hat eine Belegung", all(f"key_{f}" in schluessel for f in funktionen),
      ", ".join(f for f in funktionen if f"key_{f}" not in schluessel))
check("jede Funktion hat ein Bild",
      all((PLUGIN_DIR / "icons" / f"{modul.SYMBOL_FUER[f]}.png").is_file() for f in funktionen))
symbole = [o["value"] for a in manifest["actions"] if a["id"] == "custom"
           for o in a["settings_schema"][1]["options"]]
check("jedes wählbare Symbol liegt bei", all((PLUGIN_DIR / "icons" / f"{s}.png").is_file() for s in symbole))
check("Plugin-Symbol liegt bei", (PLUGIN_DIR / "icon.png").is_file())

# Jede Vorgabe muss sich in eine Taste auflösen lassen, sonst scheitert sie
# erst beim Spielen.
dienst = input_dienst.InputService.__new__(input_dienst.InputService)
dienst._chars = input_dienst._build_char_map("us") if hasattr(input_dienst, "_build_char_map") else {}
dienst._layout = "us"
dienst._ensure_layout = lambda: None
nicht_aufloesbar = []
for feld in manifest["config_schema"]:
    combo = feld.get("default") or ""
    if not combo:
        continue
    modifier, taste = input_dienst.parse_combo(combo)
    try:
        dienst._resolve_key(taste)
    except Exception as exc:  # noqa: BLE001
        nicht_aufloesbar.append(f"{combo}: {exc}")
check("alle Standardtasten sind sendbar", not nicht_aufloesbar, "; ".join(nicht_aufloesbar))

print("\nTasten")
plugin = mache_plugin()
plugin.on_key_down("window", {"window": "bags"}, ctx_for(plugin, "window", {}))
plugin.on_key_down("window", {"window": "all_bags"}, ctx_for(plugin, "window", {}))
plugin.on_key_down("control", {"command": "toggle_ui"}, ctx_for(plugin, "control", {}))
check("schickt die Standardtasten", plugin.services.input.gesendet == ["b", "shift+b", "alt+z"],
      str(plugin.services.input.gesendet))

plugin = mache_plugin({"key_bags": "f12"})
plugin.on_key_down("window", {"window": "bags"}, ctx_for(plugin, "window", {}))
check("eine eigene Belegung gewinnt", plugin.services.input.gesendet == ["f12"])

plugin = mache_plugin({"key_bags": ""})
plugin.on_key_down("window", {"window": "bags"}, ctx_for(plugin, "window", {}))
check("ein geleertes Feld nimmt die Vorgabe", plugin.services.input.gesendet == ["b"])

plugin = mache_plugin()
plugin.on_key_down("window", {"window": "macros"}, ctx_for(plugin, "window", {}))
check("ohne Vorgabe wird nichts gesendet", plugin.services.input.gesendet == [])
check("und erklärt, was zu tun ist",
      plugin.services.runtime.meldungen and "Makros" in plugin.services.runtime.meldungen[-1][1],
      str(plugin.services.runtime.meldungen))

plugin = mache_plugin()
plugin.on_key_down("custom", {"combo": "ctrl+shift+f"}, ctx_for(plugin, "custom", {}))
check("eigene Taste schickt die Kombination", plugin.services.input.gesendet == ["ctrl+shift+f"])
plugin.on_key_down("custom", {}, ctx_for(plugin, "custom", {}))
check("eigene Taste ohne Kombination meldet sich", len(plugin.services.runtime.meldungen) == 1)

print("\nAnzeige")
plugin = mache_plugin()
texte.verbinde_sprache(lambda: "de")
ctx = ctx_for(plugin, "window", {"window": "spellbook"})
check("Beschriftung ist das Fenster", plugin.get_label("window", {"window": "spellbook"}, ctx) == "Zauberbuch")
texte.verbinde_sprache(lambda: "en")
check("auf Englisch englisch", plugin.get_label("window", {"window": "spellbook"}, ctx) == "Spellbook")
ctx = ctx_for(plugin, "window", {"window": "spellbook"}, label="Bücher")
check("eigene Beschriftung bleibt", plugin.get_label("window", {"window": "spellbook"}, ctx) is None)

ctx = ctx_for(plugin, "window", {"window": "spellbook"})
bild = plugin.render("window", {"window": "spellbook"}, ctx)
mitte = bild.convert("RGB").getpixel((60, 45))
check("zeichnet ein Bild", bild.size == (120, 120))
check("mit dem Symbol des Plugins", sum(mitte) > 120, str(mitte))

ctx = ctx_for(plugin, "window", {"window": "spellbook"}, icon=IconRef(kind="none"))
leer = plugin.render("window", {"window": "spellbook"}, ctx).convert("RGB").getpixel((60, 45))
check("ein abgeschaltetes Symbol bleibt aus", leer != mitte, f"{leer} {mitte}")

print()
if FAILS:
    print("FEHLGESCHLAGEN: " + ", ".join(FAILS))
    sys.exit(1)
print("Alle Prüfungen bestanden.")
