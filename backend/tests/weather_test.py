"""Prüft das Wetter-Plugin: Abrisse, Neuversuche, Alter der Daten, Tage.

Ohne Netz: Die Antworten kommen aus der Suite.

Aufruf:

    cd backend
    d=$(mktemp -d); env XDG_CONFIG_HOME=$d XDG_DATA_HOME=$d \\
        ../.venv/bin/python tests/weather_test.py
"""
import _wache  # bricht ab, statt in die echte Config zu schreiben
_wache.sichere_umgebung()

import asyncio
import http.client
import json
import pathlib
import sys
import time
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

PLUGIN_DIR = pathlib.Path(__file__).resolve().parents[2] / "plugin-sources" / "weather"
import _pluginlader  # noqa: E402
_pluginlader.ueberspringe_ohne(PLUGIN_DIR)

from deckswitch.config import Appearance, Slot, default_config  # noqa: E402
from deckswitch.plugins.base import Manifest, Services, SlotContext  # noqa: E402
from deckswitch.services.icons import IconService  # noqa: E402
from deckswitch.services.render import RenderService  # noqa: E402

modul = _pluginlader.lade(PLUGIN_DIR)
api = _pluginlader.nachbar(modul, "api")

FAILS = []
ORT = "52.5200,13.4100,Berlin"


def check(name, bedingung, detail=""):
    print(("  ✔ " if bedingung else "  ✘ ") + name + (f"  ({detail})" if detail else ""))
    if not bedingung:
        FAILS.append(name)


class FakeRuntime:
    def __init__(self):
        self.redraws = 0
        self.fehler = []
        self._loop = asyncio.get_running_loop()

    def request_redraw(self, ctx=None):
        self.redraws += 1

    def notify(self, level, message, **extra):
        self.fehler.append(str(message))

    def publish_plugin_status(self, plugin_id):
        pass


class FakeApi:
    """Liefert Wetter, solange ``geht`` wahr ist."""

    def __init__(self, tag="2026-08-18"):
        self.geht = True
        self.abrufe = 0
        self.tag = tag

    def resolve(self, value, language="de"):
        if not self.geht:
            raise api.WeatherError("kein Netz")
        return api.Location.decode(value) or api.Location(value, 1.0, 2.0)

    def fetch(self, location, *, units="metric", force=False):
        self.abrufe += 1
        if not self.geht:
            raise api.WeatherError("kein Netz")
        tage = [f"2026-08-{18 + i:02d}" for i in range(7)]
        return api.WeatherData(
            location=location, fetched_at=time.time(),
            current={"time": f"{self.tag}T23:15", "temperature_2m": 20, "weather_code": 0},
            hourly={"time": [f"{self.tag}T23:00"], "temperature_2m": [20], "weather_code": [0]},
            daily={"time": tage, "weather_code": [0] * 7,
                   "precipitation_probability_max": [0] * 7,
                   "temperature_2m_max": list(range(20, 27)),
                   "temperature_2m_min": list(range(10, 17))},
        )


manifest = Manifest.model_validate(json.loads((PLUGIN_DIR / "manifest.json").read_text()))
icons = IconService()


def neues_plugin(**einstellungen):
    config = default_config()
    config.plugin_settings["weather"] = einstellungen
    services = Services(audio=None, icons=icons, render=RenderService(icons),
                        runtime=FakeRuntime(), config=config, plugin_dir=PLUGIN_DIR)
    plugin = modul.WeatherPlugin(manifest, services)
    plugin.api = FakeApi()
    return plugin, services


def ctx_for(services, action, settings=None, *, input_type="key"):
    slot = Slot(plugin_id="weather", action_id=action, settings=settings or {},
                appearance=Appearance())
    return SlotContext(
        action_id=action, settings=slot.settings, appearance=slot.appearance,
        input_type=input_type, index=0, page_id="p", profile_id="pr",
        size=(120, 120) if input_type == "key" else (200, 100), services=services, slot=slot,
    )


def texte_auf(plugin, ctx) -> list[str]:
    """Zeichnet die Kachel und sammelt, was darauf geschrieben wird."""
    render, gesehen = plugin.services.render, []
    original = render.draw_text_at, render.draw_text

    def merke(funktion):
        def huelle(bild, text, **kw):
            gesehen.append(str(text))
            return funktion(bild, text, **kw)
        return huelle

    render.draw_text_at, render.draw_text = map(merke, original)
    try:
        plugin.render(ctx.action_id, ctx.settings, ctx)
    finally:
        del render.draw_text_at, render.draw_text
    return gesehen


def abrisse() -> None:
    print("== Verbindungsabbrüche werden zu verständlichen Fehlern ==")

    class Antwort:
        def __init__(self, fehler):
            self.fehler = fehler

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def read(self):
            raise self.fehler

    for fehler in (http.client.RemoteDisconnected("weg"), ConnectionResetError("weg"),
                   http.client.IncompleteRead(b""), TimeoutError("zu spät"),
                   UnicodeDecodeError("utf-8", b"\xff", 0, 1, "kaputt")):
        with patch.object(api.urllib.request, "urlopen", lambda *a, **k: Antwort(fehler)):
            try:
                api.OpenMeteo()._get("http://x", {})
                ergebnis = "nichts"
            except Exception as exc:  # noqa: BLE001
                ergebnis = type(exc).__name__
        check(type(fehler).__name__, ergebnis == "WeatherError", ergebnis)


async def schleife() -> None:
    print("\n== Der regelmäßige Abruf ==")
    plugin, _ = neues_plugin(location=ORT)
    modul.SCHLAF_S = 0.02
    plugin.api.fetch = lambda *a, **k: 1 / 0
    await plugin.setup()
    await asyncio.sleep(0.1)
    check("ein unerwarteter Fehler beendet ihn nicht", not plugin._task.done())
    plugin.api = FakeApi()
    versatz = [0.0]
    echt = time.time
    with patch.object(modul.time, "time", lambda: echt() + versatz[0]):
        versatz[0] = 3600
        await asyncio.sleep(0.15)
        check("nach dem Standby wird gleich geholt", plugin.api.abrufe >= 1,
              str(plugin.api.abrufe))
    await plugin.teardown()

    uebergeben = []
    plugin, _ = neues_plugin(location=ORT, refresh_minutes=5)
    echte = plugin.api.fetch
    plugin.api.fetch = lambda ort, **k: (uebergeben.append(k["force"]), echte(ort, **k))[1]
    await plugin.setup()
    await asyncio.sleep(0.1)
    check("er geht am Zwischenspeicher vorbei", uebergeben == [True], str(uebergeben))
    await plugin.teardown()


async def ohne_netz() -> None:
    print("\n== Start ohne Netz ==")
    plugin, services = neues_plugin(location="")
    plugin.api.geht = False
    ctx = ctx_for(services, "current", {"location_override": "Hamburg"})
    check("noch lädt sie", texte_auf(plugin, ctx) == ["…"], str(texte_auf(plugin, ctx)))
    await asyncio.sleep(0.1)
    check("dann steht da „keine Daten“, nicht „kein Ort“",
          texte_auf(plugin, ctx) == ["keine Daten"], str(texte_auf(plugin, ctx)))
    plugin.api.geht = True
    plugin._failed_at["Hamburg"] -= modul.RETRY_S
    vorher = services.runtime.redraws
    plugin.on_tick("current", ctx.settings, ctx)
    await asyncio.sleep(0.1)
    check("der Tick versucht es erneut", "Hamburg" in plugin._data)
    check("und zeichnet neu", services.runtime.redraws > vorher)
    leer = ctx_for(services, "current")
    check("ohne Ortsangabe bleibt „kein Ort“", texte_auf(plugin, leer) == ["kein Ort"])


async def alter() -> None:
    print("\n== Überholte Daten ==")
    plugin, services = neues_plugin(location=ORT)
    ctx = ctx_for(services, "current")
    await plugin._refresh_all()
    check("frisch steht kein Alter da", not any("vor " in t for t in texte_auf(plugin, ctx)))
    check("und der Status ist verbunden", plugin.get_status()["connected"])
    plugin.on_tick("current", {}, ctx)
    plugin._data[ORT].fetched_at -= 45 * 60
    vorher = services.runtime.redraws
    plugin.on_tick("current", {}, ctx)
    check("der Tick bemerkt das Alter", services.runtime.redraws == vorher + 1)
    for art in ("key", "dial"):
        for action in ("current", "forecast"):
            c = ctx_for(services, action, input_type=art)
            check(f"{action} als {art} nennt es", "vor 45 min" in texte_auf(plugin, c),
                  str(texte_auf(plugin, c)))
    status = plugin.get_status()
    check("der Status ebenso", not status["connected"] and "vor 45 min" in status["detail"],
          str(status))


async def tage() -> None:
    print("\n== Tage der Vorhersage ==")
    plugin, services = neues_plugin(location=ORT)
    plugin.api = FakeApi(tag="2026-08-19")
    await plugin._refresh_all()
    c = ctx_for(services, "forecast", {"day": 1})
    check("„Heute“ ist das Datum am Ort", "Heute" in texte_auf(plugin, c))
    c = ctx_for(services, "forecast", {"day": 0})
    check("der Tag davor nicht", "Heute" not in texte_auf(plugin, c))
    c = ctx_for(services, "forecast", {"day": 6}, input_type="dial")
    gesehen = texte_auf(plugin, c)
    check("am Dial ist auch der letzte Tag zu sehen", "26°" in gesehen and "20°" not in gesehen,
          str(gesehen))


async def alles() -> None:
    await schleife()
    await ohne_netz()
    await alter()
    await tage()


def main() -> int:
    abrisse()
    asyncio.run(alles())
    print()
    if FAILS:
        print(f"FEHLGESCHLAGEN: {len(FAILS)}: {', '.join(FAILS)}")
        return 1
    print("Alle Prüfungen bestanden.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
