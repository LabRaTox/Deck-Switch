"""Prüft, dass Plugins für ältere Fassungen der App weiter laden.

Bis 1.4 brachte die App ``dbus-next`` mit, seitdem ``dbus-fast``. Ein
installiertes Plugin, das noch ``dbus_next`` importiert, muss trotzdem laden
und dabei die Klassen aus ``dbus_fast`` bekommen. Geprüft wird über den
echten Loader, nicht über einen nachgebauten Import.

Aufruf:

    cd backend
    d=$(mktemp -d)
    env XDG_CONFIG_HOME=$d XDG_DATA_HOME=$d ../.venv/bin/python tests/kompat_test.py
"""
import _wache  # bricht ab, statt in die echte Config zu schreiben
_wache.sichere_umgebung()

import json
import sys
import tempfile
from pathlib import Path

from deckswitch import paths
from deckswitch.plugins.loader import PluginRegistry

FAILS = []


def check(n, c, d=""):
    print(("  ✔ " if c else "  ✘ ") + n + (f"  ({d})" if d else ""))
    if not c:
        FAILS.append(n)


ALTES_PLUGIN = '''
from dbus_next import BusType, Message, MessageType, Variant
from dbus_next.aio import MessageBus
from dbus_next.service import ServiceInterface, method
from dbus_next.constants import PropertyAccess

from deckswitch.plugins.base import ActionPlugin


class Dienst(ServiceInterface):
    def __init__(self):
        super().__init__("de.beispiel.Alt")

    @method()
    def Ping(self, x: "i") -> "s":  # noqa: F821
        return str(x)


class AltesPlugin(ActionPlugin):
    BUS = MessageBus
    VARIANTE = Variant("s", "hallo")
    DIENST = Dienst()
'''

print("\nAltes Plugin mit dbus_next")
paths.DATA_DIR.mkdir(parents=True, exist_ok=True)
wurzel = Path(tempfile.mkdtemp(dir=paths.DATA_DIR))
ordner = wurzel / "altes-plugin"
ordner.mkdir()
(ordner / "manifest.json").write_text(json.dumps({
    "id": "altes-plugin", "name": "Alt", "version": "1.0.0", "type": "action",
    "entry": "plugin.py", "class": "AltesPlugin",
    "actions": [{"id": "a", "name": "A"}],
}))
(ordner / "plugin.py").write_text(ALTES_PLUGIN)

registry = PluginRegistry()
registry.discover(lambda _d: None, search_paths=[(wurzel, False)])
fehler = {e.plugin_id: getattr(e, "message", str(e)) for e in registry.errors}
geladen = registry.plugins.get("altes-plugin")
geladen = geladen if geladen is not None and geladen.instance is not None else None
check("das Plugin lädt ohne Fehler", geladen is not None and "altes-plugin" not in fehler,
      str(fehler))

if geladen is not None:
    import dbus_fast
    import dbus_fast.aio

    klasse = type(geladen.instance)
    check("MessageBus kommt aus dbus_fast", klasse.BUS is dbus_fast.aio.MessageBus)
    check("Variant auch", isinstance(klasse.VARIANTE, dbus_fast.Variant))
    check("ein Dienst mit @method lässt sich anlegen", klasse.DIENST.name == "de.beispiel.Alt")

print()
if FAILS:
    print(f"FEHLGESCHLAGEN ({len(FAILS)}): " + ", ".join(FAILS))
    sys.exit(1)
print("Alle Prüfungen bestanden.")
