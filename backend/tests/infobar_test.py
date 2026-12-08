"""Prüft die Infoleiste und die Touch-Tasten des Stream Deck Neo.

Ohne Hardware: Das Hauptdeck bekommt ein vorgetäuschtes Gerät mit den Maßen
des Neo, und alles, was ans Gerät ginge, wird mitgeschrieben.

Aufruf (mit eigener Config, damit die echte unangetastet bleibt):

    cd backend
    env XDG_CONFIG_HOME=/tmp/sd-test XDG_DATA_HOME=/tmp/sd-test \\
        ../.venv/bin/python tests/infobar_test.py

Beendet sich mit Exit-Code 1, sobald eine Prüfung fehlschlägt.
"""
import _wache  # bricht ab, statt in die echte Config zu schreiben
_wache.sichere_umgebung()
import asyncio
import json
import sys

from PIL import Image

from deckswitch import deck as deck_modul
from deckswitch.config import Page, Slot
from deckswitch.runtime import Runtime
from deckswitch.server import create_app

FAILS = []


def check(name, condition, detail=""):
    mark = "✔" if condition else "✘"
    print(f"  {mark} {name}" + (f"  ({detail})" if detail else ""))
    if not condition:
        FAILS.append(name)


class Mitschrift:
    def __init__(self):
        self.leiste: list[Image.Image] = []
        self.farben: list[tuple[int, tuple[int, int, int]]] = []


def falscher_neo(deck) -> Mitschrift:
    """Ein Neo ohne Hardware. Was ans Gerät ginge, landet in der Mitschrift."""
    mit = Mitschrift()
    geraet = deck.device
    geraet.deck = object()
    info = geraet.info
    info.connected = True
    info.deck_type = "Stream Deck Neo"
    info.key_count = 8
    info.dial_count = 0
    info.key_size = (96, 96)
    info.screen_size = (248, 58)
    info.touch_key_count = 2
    geraet.set_key_image = lambda index, image: None
    geraet.prepare_key_image = lambda image: None
    geraet.write_key_image = lambda index, native: None
    geraet.set_brightness = lambda value: None
    geraet.prepare_screen_image = lambda image: image
    geraet.write_screen_image = lambda native: mit.leiste.append(native)
    geraet.set_touch_key_color = lambda index, rgb: mit.farben.append((index, rgb))
    return mit


def hell(image: Image.Image) -> int:
    """Wie viele Pixel nicht schwarz sind — ob überhaupt etwas zu sehen ist."""
    rgb = image.convert("RGB")
    return sum(n for n, farbe in rgb.getcolors(rgb.width * rgb.height) if max(farbe) > 40)


async def anfrage(app, methode: str, pfad: str, koerper: dict | None = None) -> tuple[int, dict]:
    daten = json.dumps(koerper).encode() if koerper is not None else b""
    antwort = {"status": 0, "body": b""}

    async def receive():
        return {"type": "http.request", "body": daten, "more_body": False}

    async def send(nachricht):
        if nachricht["type"] == "http.response.start":
            antwort["status"] = nachricht["status"]
        elif nachricht["type"] == "http.response.body":
            antwort["body"] += nachricht.get("body", b"")

    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
        "method": methode, "scheme": "http", "path": pfad, "raw_path": pfad.encode(),
        "query_string": b"", "root_path": "",
        "headers": [(b"host", b"127.0.0.1:8770"), (b"content-type", b"application/json")],
        "client": ("127.0.0.1", 1), "server": ("127.0.0.1", 8770),
    }
    await app(scope, receive, send)
    try:
        return antwort["status"], json.loads(antwort["body"] or b"{}")
    except json.JSONDecodeError:
        return antwort["status"], {}


async def main():
    rt = Runtime()
    await rt.start()
    await asyncio.sleep(0.3)

    deck = rt.primary
    mit = falscher_neo(deck)
    profile = deck.profile
    root = profile.root_page()
    root.name = "Startseite"

    print("\n== Standardanzeige ==")
    check("die Leiste gehört zu den Zielen", ("infobar", 0) in deck._all_targets())
    await deck._render_target("infobar", 0)
    check("ein Bild geht an die Leiste", len(mit.leiste) == 1)
    if mit.leiste:
        bild = mit.leiste[-1]
        check("in der Größe der Leiste", bild.size == (248, 58), str(bild.size))
        check("und es steht etwas darauf", hell(bild) > 200, str(hell(bild)))
    check("mit nur einer Seite bleiben die Touch-Tasten dunkel",
          mit.farben[-2:] == [(0, deck_modul.TOUCH_AUS), (1, deck_modul.TOUCH_AUS)],
          str(mit.farben))

    print("\n== Touch-Tasten ==")
    zweite = Page(name="Zweite", parent_id=None, order=1)
    profile.pages[zweite.id] = zweite
    mit.farben.clear()
    await deck._render_target("infobar", 0)
    check("mit einer zweiten Seite leuchten beide",
          mit.farben == [(0, deck_modul.TOUCH_AN), (1, deck_modul.TOUCH_AN)], str(mit.farben))

    await deck.handle_touch_key(1, True)
    await deck.handle_touch_key(1, False)
    check("rechts blättert weiter", deck.current_page_id() == zweite.id)
    await deck.handle_touch_key(0, True)
    check("links blättert zurück", deck.current_page_id() == root.id)

    print("\n== Belegte Leiste ==")
    root.infobar[0] = Slot(plugin_id="system", action_id="monitor")
    vorher = len(rt.errors)
    await deck._render_target("infobar", 0)
    neue_fehler = rt.errors[vorher:]
    check("die Systemanzeige zeichnet ohne Fehler", not neue_fehler, str(neue_fehler))
    check("in der Größe der Leiste", mit.leiste[-1].size == (248, 58))

    vorschau = await deck.render_preview(root.id, "infobar", 0)
    check("die Vorschau hat die Maße der Leiste", vorschau.size == (248, 58))
    vorschau_leer = await deck.render_preview(zweite.id, "infobar", 0)
    check("auch ohne Belegung gibt es eine Vorschau", hell(vorschau_leer) > 200)
    deck._leisten_minute = "alt"
    await deck.render_preview(zweite.id, "infobar", 0)
    check("eine Vorschau lässt die Minute des Geräts in Ruhe", deck._leisten_minute == "alt")

    print("\n== Schoner ==")
    mit.leiste.clear()
    mit.farben.clear()
    await deck._leiste_aus()
    check("der Schoner schwärzt die Leiste",
          len(mit.leiste) == 1 and hell(mit.leiste[0]) == 0, str(len(mit.leiste)))
    check("und schaltet die Touch-Tasten aus",
          mit.farben == [(0, deck_modul.TOUCH_AUS), (1, deck_modul.TOUCH_AUS)], str(mit.farben))
    del root.infobar[0]
    deck._screensaver_task = asyncio.get_running_loop().create_future()
    deck._dirty.clear()
    deck._leisten_minute = "alt"
    await deck._tick_once()
    check("während des Schoners weckt die Uhr die Leiste nicht", ("infobar", 0) not in deck._dirty)
    deck._screensaver_task.cancel()
    deck._screensaver_task = None
    root.infobar[0] = Slot(plugin_id="system", action_id="monitor")

    print("\n== Ohne Neo ==")
    deck.device.info.screen_size = (0, 0)
    check("ohne Leiste ist sie kein Ziel", ("infobar", 0) not in deck._all_targets())
    check("die Vorschau nimmt dann die Maße des Neo",
          (await deck.render_preview(root.id, "infobar", 0)).size == deck_modul.NEO_LEISTE)

    print("\n== API ==")
    app = create_app(rt, host="127.0.0.1", port=8770)
    status, _ = await anfrage(
        app, "PUT", f"/api/pages/{zweite.id}/slots/infobar/0",
        {"slot": {"plugin_id": "audio", "action_id": "volume"}},
    )
    check("eine Aktion mit Leiste lässt sich ablegen", status == 200, str(status))
    status, antwort = await anfrage(
        app, "PUT", f"/api/pages/{zweite.id}/slots/infobar/0",
        {"slot": {"plugin_id": "system", "action_id": "hotkey"}},
    )
    check("eine Aktion ohne Leiste wird abgelehnt", status == 400, f"{status} {antwort}")
    status, _ = await anfrage(app, "PUT", f"/api/pages/{zweite.id}/slots/infobar/1",
                              {"slot": {"plugin_id": "audio", "action_id": "volume"}})
    check("es gibt nur einen Platz", status == 400, str(status))
    status, antwort = await anfrage(app, "POST", f"/api/pages/{zweite.id}/slots/infobar/0/trigger")
    check("auslösen lässt sich die Leiste nicht", status == 400, f"{status} {antwort}")

    await rt.stop()
    print()
    if FAILS:
        print(f"FEHLGESCHLAGEN ({len(FAILS)}): " + ", ".join(FAILS))
        sys.exit(1)
    print("Alle Prüfungen bestanden.")


asyncio.run(main())
