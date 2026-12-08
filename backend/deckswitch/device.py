"""Anbindung des physischen Stream Deck+.

Kapselt die ``streamdeck``-Bibliothek: Suchen, Öffnen, Wiederverbinden,
Bildkonvertierung und Callback-Weiterleitung. Die Bibliothek liefert Events
aus einem eigenen Reader-Thread — dieses Modul reicht sie unverändert weiter,
das Einsortieren in den asyncio-Loop macht die Runtime.

Das Gerät kann jederzeit weg sein (abgezogen, noch keine udev-Regel). Genau
deshalb ist "nicht verbunden" hier ein normaler Betriebszustand und kein
Fehlerfall, der die App beendet.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from PIL import Image
from StreamDeck.DeviceManager import DeviceManager
from StreamDeck.Devices.StreamDeck import DialEventType, TouchscreenEventType
from StreamDeck.ImageHelpers import PILHelper
from StreamDeck.Transport.Transport import TransportError
from . import texte

log = logging.getLogger(__name__)

#: So lange gilt ein gesendetes Bild als noch auf dem Gerät.
GESENDET_GILT_S = 60.0

#: Nur das Plus hat Dials + Touchstrip. Andere Decks laufen im Tastenbetrieb.
SUPPORTED_TYPES = {"Stream Deck +", "Stream Deck Plus"}

#: Die Bibliothek pollt das Gerät standardmäßig nur mit 20 Hz — bis zu 50 ms
#: Verzögerung je Ereignis. Für Tastendrücke reicht das, für Wischgesten auf
#: dem Touchstrip ist es zu träge. 100 Hz kostet kaum CPU (ein Read alle
#: 10 ms) und macht die Gestenerkennung spürbar zuverlässiger.
READ_POLL_HZ = 100


@dataclass(slots=True)
class DeviceInfo:
    connected: bool = False
    deck_type: str = ""
    serial: str = ""
    firmware: str = ""
    key_count: int = 0
    dial_count: int = 0
    key_size: tuple[int, int] = (120, 120)
    touchscreen_size: tuple[int, int] = (800, 100)
    #: Anordnung der Tasten. Nicht jedes Modell ist 4x2 — der Mini hat 3x2,
    #: das Original 5x3, das XL 8x4. Die GUI baut ihr Raster daraus.
    key_rows: int = 2
    key_columns: int = 4
    #: Hat das Gerät überhaupt Displays? Das Pedal hat keine.
    has_displays: bool = True
    #: Die Infoleiste des Neo über den Tasten. (0, 0) bei allen anderen.
    screen_size: tuple[int, int] = (0, 0)
    #: Touch-Tasten neben der Infoleiste. Der Neo hat zwei, links und rechts.
    touch_key_count: int = 0
    error: str | None = None

    @property
    def has_dials(self) -> bool:
        return self.dial_count > 0

    @property
    def has_touchscreen(self) -> bool:
        return self.touchscreen_size[0] > 0 and self.dial_count > 0

    @property
    def has_infobar(self) -> bool:
        return self.screen_size[0] > 0 and self.screen_size[1] > 0

    @property
    def segment_size(self) -> tuple[int, int]:
        """Breite eines Touchstrip-Segments (ein Streifen, vier Dials)."""
        width, height = self.touchscreen_size
        return (width // max(1, self.dial_count or 4), height)

    def as_dict(self) -> dict[str, Any]:
        return {
            "connected": self.connected,
            "deck_type": self.deck_type,
            "serial": self.serial,
            "firmware": self.firmware,
            "key_count": self.key_count,
            "dial_count": self.dial_count,
            "key_size": list(self.key_size),
            "touchscreen_size": list(self.touchscreen_size),
            "segment_size": list(self.segment_size),
            "key_rows": self.key_rows,
            "key_columns": self.key_columns,
            "has_displays": self.has_displays,
            "has_dials": self.has_dials,
            "has_touchscreen": self.has_touchscreen,
            "screen_size": list(self.screen_size),
            "has_infobar": self.has_infobar,
            "touch_key_count": self.touch_key_count,
            "error": texte.aktuell(self.error),
        }


class StreamDeckDevice:
    """Dünne, fehlertolerante Hülle um ein geöffnetes Deck."""

    def __init__(self) -> None:
        self.deck = None
        self.info = DeviceInfo()
        self._lock = threading.RLock()
        #: Was zuletzt an jeder Stelle steht, als fertige Gerätedaten mit
        #: Zeitpunkt. Ein Neuzeichnen ohne Änderung schickt so nichts über USB.
        self._gesendet: dict[tuple, tuple[float, bytes]] = {}

        # Von der Runtime gesetzt. Werden aus dem Reader-Thread gerufen.
        self.on_key: Callable[[int, bool], None] | None = None
        #: Touch-Tasten neben der Infoleiste, gezählt ab 0.
        self.on_touch_key: Callable[[int, bool], None] | None = None
        self.on_dial_rotate: Callable[[int, int], None] | None = None
        self.on_dial_push: Callable[[int, bool], None] | None = None
        self.on_touch: Callable[[str, dict], None] | None = None
        self.on_disconnect: Callable[[], None] | None = None

    # -- Verbindung --------------------------------------------------------

    def open(self, deck=None) -> bool:
        """Öffnet ein Deck — ein bestimmtes oder das erste gefundene.

        ``deck`` ist ein noch nicht geöffnetes Gerät aus :func:`enumerate_decks`.
        Ohne Angabe wird das erste gesuchte genommen; das ist der Weg für
        Aufrufer, die nur ein Deck kennen (Tests, Einzelgerät-Betrieb).
        """
        with self._lock:
            if self.deck is not None:
                return True
            if deck is None:
                try:
                    decks = DeviceManager().enumerate()
                except Exception as exc:
                    self.info = DeviceInfo(error=texte.t("device.geraete_suche_fehlgeschlagen", exc=exc))
                    return False

                if not decks:
                    self.info = DeviceInfo(error=texte.t("device.kein_stream_deck_gefunden"))
                    return False
                deck = decks[0]

            try:
                deck.open()
                deck.reset()
                if hasattr(deck, "set_poll_frequency"):
                    deck.set_poll_frequency(READ_POLL_HZ)
            except TransportError as exc:
                self.info = DeviceInfo(
                    error=(
                        texte.t("device.geraet_gefunden_aber_nicht", exc=exc)
                    )
                )
                return False
            except Exception as exc:
                self.info = DeviceInfo(error=texte.t("device.geraet_nicht_oeffnen", exc=exc))
                return False

            self.deck = deck
            self._gesendet.clear()
            # key_layout() liefert (Reihen, Spalten) — die einzige Quelle
            # dafür, wie das Gerät wirklich aussieht.
            rows, columns = _layout(deck)
            self.info = DeviceInfo(
                connected=True,
                deck_type=deck.deck_type(),
                serial=_safe(deck.get_serial_number),
                firmware=_safe(deck.get_firmware_version),
                key_count=deck.key_count(),
                dial_count=getattr(deck, "dial_count", lambda: 0)(),
                key_size=(deck.KEY_PIXEL_WIDTH, deck.KEY_PIXEL_HEIGHT),
                touchscreen_size=(
                    getattr(deck, "TOUCHSCREEN_PIXEL_WIDTH", 0),
                    getattr(deck, "TOUCHSCREEN_PIXEL_HEIGHT", 0),
                ),
                key_rows=rows,
                key_columns=columns,
                has_displays=_ist_sichtbar(deck),
                screen_size=_bildschirm(deck),
                touch_key_count=int(getattr(deck, "TOUCH_KEY_COUNT", 0) or 0),
            )
            self._wire_callbacks(deck)
            log.info(
                "Verbunden: %s (Serial %s, Firmware %s)",
                self.info.deck_type,
                self.info.serial,
                self.info.firmware,
            )
            return True

    def close(self) -> None:
        with self._lock:
            deck, self.deck = self.deck, None
            self._gesendet.clear()
            if deck is None:
                return
            try:
                deck.reset()
                deck.close()
            except Exception as exc:
                log.debug("Schließen ignoriert: %s", exc)
            self.info = DeviceInfo()

    @property
    def connected(self) -> bool:
        return self.deck is not None and self.info.connected

    def _handle_transport_error(self, exc: Exception) -> None:
        log.warning("Verbindung zum Deck verloren: %s", exc)
        was_connected = self.info.connected
        self.close()
        self.info.error = texte.t("device.verbindung_verloren")
        if was_connected and self.on_disconnect is not None:
            self.on_disconnect()

    # -- Callbacks ---------------------------------------------------------

    def _wire_callbacks(self, deck) -> None:
        deck.set_key_callback(self._key_callback)
        if hasattr(deck, "set_dial_callback"):
            deck.set_dial_callback(self._dial_callback)
        if hasattr(deck, "set_touchscreen_callback"):
            deck.set_touchscreen_callback(self._touch_callback)

    def _key_callback(self, _deck, key: int, pressed: bool) -> None:
        # Die Bibliothek zählt die Touch-Tasten des Neo hinter den normalen
        # Tasten weiter. Als Taste 8 und 9 landeten sie sonst auf Plätzen,
        # die es im Raster nicht gibt.
        if key >= self.info.key_count and self.info.touch_key_count:
            if self.on_touch_key is not None:
                self.on_touch_key(key - self.info.key_count, pressed)
            return
        if self.on_key is not None:
            self.on_key(key, pressed)

    def _dial_callback(self, _deck, dial: int, event, value) -> None:
        if event == DialEventType.TURN:
            if self.on_dial_rotate is not None:
                self.on_dial_rotate(dial, int(value))
        elif event == DialEventType.PUSH:
            if self.on_dial_push is not None:
                self.on_dial_push(dial, bool(value))

    def _touch_callback(self, _deck, event, value: dict) -> None:
        if self.on_touch is None:
            return
        name = {
            TouchscreenEventType.SHORT: "short",
            TouchscreenEventType.LONG: "long",
            TouchscreenEventType.DRAG: "drag",
        }.get(event, "short")
        self.on_touch(name, dict(value or {}))

    # -- Ausgabe -----------------------------------------------------------

    def set_brightness(self, percent: int) -> None:
        deck = self.deck
        if deck is None:
            return
        try:
            deck.set_brightness(max(0, min(100, int(percent))))
        except (TransportError, OSError) as exc:
            self._handle_transport_error(exc)

    def set_key_image(self, index: int, image: Image.Image) -> None:
        self.write_key_image(index, self.prepare_key_image(image))

    def prepare_key_image(self, image: Image.Image) -> Any:
        """Wandelt ein Bild ins Format des Geräts. Darf in einem Thread laufen."""
        deck = self.deck
        if deck is None or not self.info.has_displays:
            return None
        try:
            return PILHelper.to_native_key_format(deck, _flatten(image))
        except Exception as exc:
            log.warning("Tastenbild nicht umwandelbar: %s", exc)
            return None

    def write_key_image(self, index: int, native: Any) -> None:
        """Schickt ein fertig umgewandeltes Bild ans Gerät."""
        deck = self.deck
        if deck is None or native is None:
            return
        if self._schon_da(("taste", index), native):
            return
        try:
            deck.set_key_image(index, native)
        except (TransportError, OSError) as exc:
            self._handle_transport_error(exc)
        except Exception as exc:
            self._gesendet.pop(("taste", index), None)
            log.warning("Tastenbild %s fehlgeschlagen: %s", index, exc)

    def set_touchscreen_image(
        self, image: Image.Image, x: int = 0, y: int = 0
    ) -> None:
        self.write_touchscreen_image(
            self.prepare_touchscreen_image(image), x=x, y=y,
            width=image.width, height=image.height,
        )

    def prepare_touchscreen_image(self, image: Image.Image) -> Any:
        """Wie :meth:`prepare_key_image`, für den Touchstrip."""
        deck = self.deck
        # Der Studio hat Dials, aber keinen Touchstrip. Die Bibliothek bietet
        # die Methode trotzdem an, sie tut dort nur nichts.
        if deck is None or not self.info.has_touchscreen:
            return None
        try:
            return PILHelper.to_native_touchscreen_format(deck, _flatten(image))
        except Exception as exc:
            log.warning("Touchstrip-Bild nicht umwandelbar: %s", exc)
            return None

    def write_touchscreen_image(
        self, native: Any, x: int = 0, y: int = 0, width: int = 0, height: int = 0
    ) -> None:
        deck = self.deck
        if deck is None or native is None or not hasattr(deck, "set_touchscreen_image"):
            return
        if self._schon_da(("streifen", x, y, width, height), native):
            return
        try:
            deck.set_touchscreen_image(native, x, y, width, height)
        except (TransportError, OSError) as exc:
            self._handle_transport_error(exc)
        except Exception as exc:
            self._gesendet.pop(("streifen", x, y, width, height), None)
            log.warning("Touchstrip-Bild fehlgeschlagen: %s", exc)

    def prepare_screen_image(self, image: Image.Image) -> Any:
        """Wie :meth:`prepare_key_image`, für die Infoleiste des Neo."""
        deck = self.deck
        if deck is None or not self.info.has_infobar:
            return None
        try:
            return PILHelper.to_native_screen_format(deck, _flatten(image))
        except Exception as exc:
            log.warning("Bild der Infoleiste nicht umwandelbar: %s", exc)
            return None

    def write_screen_image(self, native: Any) -> None:
        deck = self.deck
        if deck is None or native is None:
            return
        if self._schon_da(("leiste",), native):
            return
        try:
            deck.set_screen_image(native)
        except (TransportError, OSError) as exc:
            self._handle_transport_error(exc)
        except Exception as exc:
            self._gesendet.pop(("leiste",), None)
            log.warning("Bild der Infoleiste fehlgeschlagen: %s", exc)

    def set_screen_image(self, image: Image.Image) -> None:
        self.write_screen_image(self.prepare_screen_image(image))

    def set_touch_key_color(self, index: int, rgb: tuple[int, int, int]) -> None:
        """Färbt eine Touch-Taste des Neo. Schwarz schaltet sie aus."""
        deck = self.deck
        if deck is None or not 0 <= index < self.info.touch_key_count:
            return
        if self._schon_da(("touchfarbe", index), bytes(rgb)):
            return
        try:
            deck.set_key_color(self.info.key_count + index, *rgb)
        except (TransportError, OSError) as exc:
            self._handle_transport_error(exc)
        except Exception as exc:
            self._gesendet.pop(("touchfarbe", index), None)
            log.warning("Farbe der Touch-Taste %s fehlgeschlagen: %s", index, exc)

    def _schon_da(self, stelle: tuple, native: Any) -> bool:
        """Steht genau dieses Bild schon dort? Merkt es sich sonst.

        Ein Bild auf dem Touchstrip kann Teile anderer überdecken, etwa ein
        Bildschirmschoner über die ganze Breite. Was sich überschneidet, wird
        deshalb vergessen. Nach einer Weile wird ohnehin neu gesendet, falls
        das Gerät doch einmal etwas verloren hat.
        """
        daten = bytes(native)
        jetzt = time.monotonic()
        with self._lock:
            alt = self._gesendet.get(stelle)
            if alt is not None and alt[1] == daten and jetzt - alt[0] < GESENDET_GILT_S:
                return True
            if stelle[0] == "streifen":
                for andere in [s for s in self._gesendet if s[0] == "streifen" and s != stelle]:
                    if _ueberschneiden(andere[1:], stelle[1:]):
                        del self._gesendet[andere]
            self._gesendet[stelle] = (jetzt, daten)
        return False

    def clear(self) -> None:
        deck = self.deck
        self._gesendet.clear()
        if deck is None:
            return
        try:
            deck.reset()
        except Exception as exc:
            log.debug("Reset ignoriert: %s", exc)


def _ueberschneiden(a: tuple, b: tuple) -> bool:
    """Überlappen zwei Bereiche ``(x, y, breite, höhe)``?

    Breite oder Höhe 0 heißt bei der Bibliothek „ganzer Streifen“.
    """
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    if not (aw and ah and bw and bh):
        return True
    return ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah


def enumerate_decks() -> list:
    """Alle angeschlossenen Decks, noch ungeöffnet.

    Ein Deck verrät seine Seriennummer erst im geöffneten Zustand — bis
    dahin unterscheidet sie nur ihr Geräteknoten (:func:`deck_path`). Der
    reicht, um zu erkennen, was schon offen ist und was neu dazukam.
    """
    try:
        return list(DeviceManager().enumerate())
    except Exception as exc:
        log.warning("Geräte-Suche fehlgeschlagen: %s", exc)
        return []


def deck_path(deck) -> str:
    """Stabile Kennung eines Geräts, ohne es zu öffnen."""
    try:
        value = deck.id()
    except Exception:
        return ""
    return value.decode() if isinstance(value, bytes) else str(value)


def _flatten(image: Image.Image) -> Image.Image:
    """RGBA → RGB auf Schwarz. Das Deck erwartet JPEG ohne Alphakanal."""
    if image.mode == "RGB":
        return image
    background = Image.new("RGB", image.size, (0, 0, 0))
    rgba = image.convert("RGBA")
    background.paste(rgba, mask=rgba.getchannel("A"))
    return background


def _layout(deck) -> tuple[int, int]:
    """(Reihen, Spalten) des Tastenfelds.

    Fällt auf eine Zeile zurück, wenn ein Gerät das nicht meldet — dann
    steht wenigstens alles nebeneinander statt übereinander.
    """
    try:
        rows, columns = deck.key_layout()
        if rows > 0 and columns > 0:
            return int(rows), int(columns)
    except Exception:
        pass
    count = max(1, deck.key_count())
    return 1, count


def _bildschirm(deck) -> tuple[int, int]:
    """Größe der Infoleiste. Nur der Neo hat eine.

    Die Basisklasse der Bibliothek kennt die Methode für alle Modelle, tut
    aber bei den meisten nichts. Maßgeblich ist deshalb die gemeldete Größe.
    """
    try:
        breite = int(getattr(deck, "SCREEN_PIXEL_WIDTH", 0) or 0)
        hoehe = int(getattr(deck, "SCREEN_PIXEL_HEIGHT", 0) or 0)
    except (TypeError, ValueError):
        return (0, 0)
    if breite <= 0 or hoehe <= 0:
        return (0, 0)
    return (breite, hoehe)


def _ist_sichtbar(deck) -> bool:
    """Hat das Gerät Tastendisplays? Das Pedal hat keine.

    Nicht über :func:`_safe`: Das liefert Text, und ``bool("False")`` ist wahr.
    """
    try:
        return bool(deck.is_visual())
    except Exception:
        return True


def _safe(getter) -> str:
    try:
        return str(getter())
    except Exception:
        return ""
