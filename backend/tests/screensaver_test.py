"""Prüft Bildschirmschoner auf Decks verschiedener Größe, samt Uhr-Schoner.

Aufruf:

    cd backend
    d=$(mktemp -d); env XDG_CONFIG_HOME=$d XDG_DATA_HOME=$d \\
        ../.venv/bin/python tests/screensaver_test.py
"""
import _wache  # bricht ab, statt in die echte Config zu schreiben
_wache.sichere_umgebung()

import json
import pathlib
import sys
import threading
import time
from types import SimpleNamespace

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from PIL import Image  # noqa: E402

from deckswitch.config import default_config  # noqa: E402
from deckswitch.deck import Deck  # noqa: E402
from deckswitch.plugins.base import Manifest, Services  # noqa: E402
from deckswitch.services import screensaver  # noqa: E402

import _pluginlader  # noqa: E402

PLUGIN_DIR = pathlib.Path(__file__).resolve().parents[2] / "plugin-sources" / "clock-saver"
FAILS = []

#: Name, Spalten, Reihen, Touchstrip.
DECKS = (("Mini", 3, 2, (0, 0)), ("Neo", 4, 2, (0, 0)), ("Plus", 4, 2, (800, 100)),
         ("MK.2", 5, 3, (0, 0)), ("XL", 8, 4, (0, 0)))


def check(name, bedingung, detail=""):
    print(("  ✔ " if bedingung else "  ✘ ") + name + (f"  ({detail})" if detail else ""))
    if not bedingung:
        FAILS.append(name)


def layout(spalten, reihen, streifen):
    return screensaver.layout((96, 96), spalten * reihen, streifen, spalten)


def zerlegen() -> None:
    print("== Zerlegen, mit und ohne Touchstrip ==")
    for name, spalten, reihen, streifen in DECKS:
        flaeche = layout(spalten, reihen, streifen)
        keys, strip = screensaver.split(Image.new("RGBA", flaeche.canvas, "red"), flaeche)
        groesse = strip.size if strip is not None else (0, 0)
        check(name, len(keys) == spalten * reihen and groesse == streifen, str(groesse))
        letzte = flaeche.keys[-1]
        check(f"{name}: die letzte Taste liegt auf der Fläche",
              letzte[0] + letzte[2] <= flaeche.canvas[0]
              and letzte[1] + letzte[3] <= flaeche.canvas[1])


def gleichzeitig() -> None:
    print("\n== Zwei Decks teilen sich ein Plugin ==")

    class Plugin:
        deck_layout = None

        def render(self, size, elapsed):
            vorher = self.deck_layout
            time.sleep(0.002)
            if vorher is not self.deck_layout or self.deck_layout.canvas != size:
                falsch.append(size)
            return Image.new("RGBA", size)

    falsch: list = []
    plugin = Plugin()
    faeden = [
        threading.Thread(target=lambda f=flaeche: [
            Deck._schoner_bild(None, plugin, f, "cover", 0.0) for _ in range(20)])
        for flaeche in (layout(5, 3, (0, 0)), layout(4, 2, (800, 100)))
    ]
    for faden in faeden:
        faden.start()
    for faden in faeden:
        faden.join()
    check("jedes Bild sieht sein eigenes Layout", not falsch, str(len(falsch)))


def uhr() -> None:
    if not _pluginlader.quelle_da(PLUGIN_DIR):
        return
    print("\n== Die Uhr sitzt auf den Tasten ==")
    modul = _pluginlader.lade(PLUGIN_DIR)
    manifest = Manifest.model_validate(json.loads((PLUGIN_DIR / "manifest.json").read_text()))
    services = Services(audio=None, icons=None, render=None, runtime=SimpleNamespace(),
                        config=default_config(), plugin_dir=PLUGIN_DIR)
    plugin = modul.ClockScreensaver(manifest, services)
    soll = {
        "Mini": {0, 2, 3, 5}, "Neo": set(range(8)), "Plus": set(range(8)),
        "MK.2": {0, 1, 3, 4, 5, 6, 8, 9},
        "XL": {10, 11, 12, 13, 18, 19, 20, 21},
    }
    for name, spalten, reihen, streifen in DECKS:
        flaeche = layout(spalten, reihen, streifen)
        keys, strip = Deck._schoner_bild(None, plugin, flaeche, "cover", 0.0)
        belegt = {i for i, bild in enumerate(keys) if bild.convert("L").getextrema()[1] > 100}
        check(f"{name}: Ziffern auf den richtigen Tasten", belegt == soll[name], str(sorted(belegt)))
        # Nichts darf über den Rand der Taste laufen.
        rand = max((max(bild.convert("L").crop(kante).getextrema()[1] for kante in
                        ((0, 0, 1, 96), (95, 0, 96, 96))) for bild in keys), default=0)
        check(f"{name}: keine Ziffer ist abgeschnitten", rand < 100, str(rand))
        if strip is not None:
            check(f"{name}: der Wochentag steht im Streifen",
                  strip.convert("L").getextrema()[1] > 50)


def main() -> int:
    zerlegen()
    gleichzeitig()
    uhr()
    print()
    if FAILS:
        print(f"FEHLGESCHLAGEN: {len(FAILS)}: {', '.join(FAILS)}")
        return 1
    print("Alle Prüfungen bestanden.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
