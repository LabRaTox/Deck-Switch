"""Prüft jedes Modell, das die streamdeck-Bibliothek kennt, ohne Hardware.

Die Bibliothek bringt einen Dummy-Transport mit, der für jede bekannte
Produktkennung ein Gerät vortäuscht. Damit läuft hier der echte Weg durch
``StreamDeckDevice``: öffnen, Geräteangaben lesen, Bilder umwandeln.

Aufruf (mit eigener Config, damit die echte unangetastet bleibt):

    cd backend
    env XDG_CONFIG_HOME=/tmp/sd-test XDG_DATA_HOME=/tmp/sd-test \\
        ../.venv/bin/python tests/geraete_test.py

Beendet sich mit Exit-Code 1, sobald eine Prüfung fehlschlägt.
"""
import _wache  # bricht ab, statt in die echte Config zu schreiben
_wache.sichere_umgebung()
import sys

from PIL import Image
from StreamDeck.DeviceManager import DeviceManager

from deckswitch.device import StreamDeckDevice

FAILS = []


def check(name, condition, detail=""):
    mark = "✔" if condition else "✘"
    print(f"  {mark} {name}" + (f"  ({detail})" if detail else ""))
    if not condition:
        FAILS.append(name)


def geoeffnet():
    """Ein geöffnetes Gerät je Modell, nach Klassenname."""
    geraete = {}
    for roh in DeviceManager(transport="dummy").enumerate():
        name = type(roh).__name__
        if name in geraete:
            continue
        dev = StreamDeckDevice()
        if dev.open(roh):
            geraete[name] = dev
    return geraete


def main():
    geraete = geoeffnet()
    try:
        print("\n== Alle Modelle ==")
        erwartet = {
            "StreamDeckOriginal", "StreamDeckOriginalV2", "StreamDeckMini",
            "StreamDeckNeo", "StreamDeckXL", "StreamDeckPedal",
            "StreamDeckPlus", "StreamDeckStudio", "StreamDeckPlusXL",
        }
        check("jedes bekannte Modell lässt sich öffnen",
              erwartet <= set(geraete), str(sorted(erwartet - set(geraete))))

        for name, dev in sorted(geraete.items()):
            info = dev.info
            check(f"{name}: Raster passt zur Tastenzahl",
                  info.key_rows * info.key_columns == info.key_count,
                  f"{info.key_rows}x{info.key_columns} für {info.key_count}")
            if info.has_displays:
                bild = Image.new("RGBA", info.key_size, (200, 30, 30, 255))
                check(f"{name}: Tastenbild wird umgewandelt",
                      dev.prepare_key_image(bild) is not None, str(info.key_size))
            if info.has_touchscreen:
                bild = Image.new("RGB", info.segment_size, (30, 200, 30))
                check(f"{name}: Touchstrip-Segment wird umgewandelt",
                      dev.prepare_touchscreen_image(bild) is not None,
                      str(info.segment_size))

        print("\n== Besonderheiten ==")
        pedal = geraete["StreamDeckPedal"].info
        check("das Pedal hat keine Displays", pedal.has_displays is False,
              repr(pedal.has_displays))
        check("und bekommt keine Tastenbilder geschickt",
              geraete["StreamDeckPedal"].prepare_key_image(Image.new("RGB", (72, 72))) is None)

        studio = geraete["StreamDeckStudio"]
        check("der Studio hat 32 Tasten in 2 × 16",
              (studio.info.key_count, studio.info.key_rows, studio.info.key_columns) == (32, 2, 16))
        check("mit hochkanten Tasten", studio.info.key_size == (80, 120),
              str(studio.info.key_size))
        check("und zwei Dials ohne Touchstrip",
              studio.info.dial_count == 2 and not studio.info.has_touchscreen)
        check("ein Dial-Segment geht dort nicht ans Gerät",
              studio.prepare_touchscreen_image(Image.new("RGB", (1, 1))) is None)

        neo = geraete["StreamDeckNeo"]
        check("der Neo hat eine Infoleiste von 248 × 58",
              neo.info.has_infobar and neo.info.screen_size == (248, 58),
              str(neo.info.screen_size))
        check("und zwei Touch-Tasten", neo.info.touch_key_count == 2)
        check("ein Bild für die Leiste wird umgewandelt",
              neo.prepare_screen_image(Image.new("RGBA", (248, 58), (0, 0, 0, 255))) is not None)
        gemeldet = {"taste": [], "touch": []}
        neo.on_key = lambda i, p: gemeldet["taste"].append((i, p))
        neo.on_touch_key = lambda i, p: gemeldet["touch"].append((i, p))
        neo._key_callback(None, 3, True)
        neo._key_callback(None, 8, True)
        neo._key_callback(None, 9, False)
        check("Taste 3 bleibt eine Taste", gemeldet["taste"] == [(3, True)], str(gemeldet))
        check("8 und 9 kommen als Touch-Tasten 0 und 1 an",
              gemeldet["touch"] == [(0, True), (1, False)], str(gemeldet))
        ohne = [n for n, d in geraete.items() if n != "StreamDeckNeo" and d.info.has_infobar]
        check("kein anderes Modell meldet eine Leiste", not ohne, str(ohne))

        plus_xl = geraete["StreamDeckPlusXL"].info
        check("der + XL hat 36 Tasten in 4 × 9",
              (plus_xl.key_count, plus_xl.key_rows, plus_xl.key_columns) == (36, 4, 9))
        check("und sechs Dials auf einem 1200 px breiten Streifen",
              plus_xl.dial_count == 6 and plus_xl.touchscreen_size == (1200, 100))
        check("ein Segment ist dort 200 px breit wie beim Plus",
              plus_xl.segment_size == (200, 100), str(plus_xl.segment_size))
    finally:
        for dev in geraete.values():
            dev.close()

    print()
    if FAILS:
        print(f"FEHLGESCHLAGEN ({len(FAILS)}): " + ", ".join(FAILS))
        sys.exit(1)
    print("Alle Prüfungen bestanden.")


main()
