"""Datenmodell der Belegungen und dessen Persistenz.

Hierarchie: ``Config → Profile → Page → Slot``.

Die Seiten-Ebene ist keine spätere Zutat, sondern von Anfang an da: das
Streamdeck-Plugin (Ordner/Home/Zurück/Gehe-zu-Seite) navigiert genau darauf.
Ein "Ordner" ist keine eigene Entität — es ist eine Page mit ``parent``-Verweis,
auf die eine Taste per Action zeigt.

Profile sind strukturell vollständig vorhanden (mehrere unabhängige
Belegungs-Sets), auch wenn die GUI-Umschaltung nicht v1-kritisch ist.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError, ValidationInfo, field_validator

from . import paths
from . import texte

log = logging.getLogger(__name__)

#: Wie lange frühere Stände aufgehoben werden. Was älter ist, hilft beim
#: Zurückholen einer verunglückten Belegung nicht mehr — dafür schaut man in
#: Stunden oder Tagen zurück, nicht in Wochen.
BACKUP_MAX_AGE_DAYS = 7

#: So lange bleibt jeder einzelne Stand liegen. Danach wird ausgedünnt: von
#: jedem älteren Tag bleibt nur noch der letzte. Ein Fehlgriff fällt meist
#: sofort auf — dafür braucht es die feine Auflösung —, während von
#: vorgestern ein Stand je Tag genügt.
BACKUP_FULL_HOURS = 24

#: Absolute Obergrenze, falls an einem einzigen Tag außergewöhnlich viel
#: gespeichert wird.
BACKUP_KEEP = 30

CONFIG_VERSION = 1

# Stream Deck+ Geometrie. Bewusst hier gespiegelt, damit das Datenmodell auch
# ohne angeschlossenes Gerät validierbar ist.
KEY_COUNT = 8
DIAL_COUNT = 4


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


# --------------------------------------------------------------------------
# Aussehen einer Belegung (generisch, nicht pluginspezifisch)
# --------------------------------------------------------------------------


class IconRef(BaseModel):
    """Verweis auf ein Icon. Die Auflösungs-Priorität steckt im IconService."""

    kind: Literal["iconset", "upload", "none"] = "none"
    #: Plugin-ID des Iconsets (bei kind="iconset"), z. B. "iconset-tabler".
    set_id: str | None = None
    #: Icon-Name innerhalb des Iconsets, z. B. "volume".
    name: str | None = None
    #: Dateiname unterhalb von UPLOADS_DIR (bei kind="upload").
    upload: str | None = None
    #: Einfärbung des Icons als #rrggbb; None = Originalfarben des SVG.
    color: str | None = "#ffffff"


class Background(BaseModel):
    """Hintergrund einer Taste oder eines Touchstrip-Segments.

    Wird *vor* dem Content der Action gezeichnet — die Action malt darüber.
    """

    #: ``transparent`` lässt das Hintergrundbild der Seite durchscheinen —
    #: nur bei Touchstrip-Segmenten sinnvoll, auf einer Taste bleibt es
    #: schlicht schwarz.
    kind: Literal["solid", "gradient", "noise", "accent", "image", "transparent"] = "solid"
    color: str = "#000000"
    #: Zweite Farbe bei kind="gradient".
    color2: str = "#1a1a1a"
    #: Richtung bei kind="gradient".
    direction: Literal["vertical", "horizontal"] = "vertical"
    #: Stärke bei kind="noise" (0..100).
    intensity: int = 12
    #: Bei kind="accent": None = Akzentfarbe der Action verwenden.
    accent: str | None = None
    #: Dateiname unterhalb von UPLOADS_DIR (bei kind="image").
    upload: str | None = None
    #: Einpassung bei kind="image": ``cover`` füllt und beschneidet,
    #: ``contain`` zeigt das ganze Bild, ``stretch`` verzerrt.
    fit: Literal["cover", "contain", "stretch"] = "cover"
    #: Deckkraft des Bildes in Prozent — darunter tritt es hinter Icon und
    #: Beschriftung zurück, statt mit ihnen um Aufmerksamkeit zu ringen.
    opacity: int = 100


class Appearance(BaseModel):
    """Generisches Erscheinungsbild einer Belegung.

    Bewusst *nicht* pluginspezifisch: jedes Action-Plugin liefert nur seinen
    State ("muted", "active", …), das Zeichnen von Hintergrund + Icon + Label
    macht der gemeinsame RenderService. Plugins können das überschreiben,
    müssen aber nicht.
    """

    #: State-Name → Icon. Der Key "default" greift, wenn ein State kein
    #: eigenes Icon hat. Beispiel: {"default": …, "muted": …}
    icon_by_state: dict[str, IconRef] = Field(default_factory=dict)
    #: Icon-Kantenlänge in Prozent der kurzen Kachelseite.
    icon_size: int = 55
    label_text: str = ""
    label_size: int = 16
    label_color: str = "#ffffff"
    label_position: Literal["bottom", "top", "center"] = "bottom"
    show_label: bool = True
    #: Schriftfamilie wie sie fontconfig kennt („Noto Sans“). Leer = Standard.
    #: Bewusst der Familienname und kein Pfad: Der Pfad hinge an der
    #: installierten Version, der Name überlebt ein Schriftpaket-Update.
    label_font: str = ""
    label_bold: bool = False
    label_italic: bool = False
    label_underline: bool = False
    label_align: Literal["center", "left", "right"] = "center"
    background: Background = Field(default_factory=Background)

    def icon_for_state(self, state: str | None) -> IconRef | None:
        if state and state in self.icon_by_state:
            return self.icon_by_state[state]
        return self.icon_by_state.get("default")


# --------------------------------------------------------------------------
# Belegung
# --------------------------------------------------------------------------


class Step(BaseModel):
    """Ein Schritt einer Aktionskette (Multi-Aktion).

    Zwei Sorten: ``action`` löst eine ganz normale Plugin-Action aus,
    ``delay`` wartet. Die Pause ist bewusst ein eigener Schritt und keine
    Eigenschaft der Aktion — so lässt sie sich verschieben, mehrfach
    einsetzen und einzeln abschalten, genau wie bei Elgato.
    """

    id: str = Field(default_factory=_new_id)
    kind: Literal["action", "delay"] = "action"
    plugin_id: str = ""
    action_id: str = ""
    settings: dict[str, Any] = Field(default_factory=dict)
    #: Wartezeit bei ``kind="delay"``.
    delay_ms: int = 200
    #: Abgeschaltete Schritte bleiben in der Kette stehen, laufen aber nicht
    #: mit — praktisch beim Suchen, welcher Schritt hakt.
    enabled: bool = True


class AiAccess(BaseModel):
    """Freigabe einer Belegung für KI-Assistenten.

    Ein Assistent, der über MCP angebunden ist, sieht nur Belegungen mit
    dieser Freigabe und kann nur sie auslösen. Die Beschreibung sagt ihm,
    wofür die Taste da ist; ohne sie hätte er nur Plugin- und Aktionsnamen,
    und „Hotkey“ verrät nicht, ob damit das Mikrofon stumm geht.
    """

    description: str = Field(default="", max_length=500)


class Slot(BaseModel):
    """Eine belegte Taste bzw. ein belegter Dial."""

    plugin_id: str
    action_id: str
    #: Pluginspezifische Einstellungen dieser einen Belegung.
    settings: dict[str, Any] = Field(default_factory=dict)
    appearance: Appearance = Field(default_factory=Appearance)
    #: Optionale zweite Action bei langem Druck (>``long_press_ms``).
    #: Nur eine Ebene tief gedacht — ein Long-Press-Slot hat selbst keinen.
    long_press: "Slot | None" = None
    #: Optionale dritte Action bei Doppeldruck (zweiter Druck binnen
    #: ``double_press_ms``). Zusammen mit ``long_press`` ergibt das die drei
    #: Wege, die Elgato „Key Logic“ nennt: drücken, doppelt drücken, halten.
    double_press: "Slot | None" = None

    # -- Drehrichtungen (nur Dials) ----------------------------------------
    # Ohne diese beiden bekommt die Grundaktion das Drehen als Delta und
    # regelt stufenlos — Lautstärke, Helligkeit, Position. Wer hier etwas
    # hinterlegt, tauscht das Regeln gegen ein Auslösen: Jede Drehung wirkt
    # dann wie ein kurzer Druck auf diese Action.
    #
    # Die Richtungen sind unabhängig voneinander. Ist nur eine belegt, geht
    # die andere weiterhin an die Grundaktion — so lässt sich „links leiser,
    # rechts nächster Titel“ bauen, auch wenn das selten gemeint ist.

    #: Action beim Drehen gegen den Uhrzeigersinn.
    turn_left: "Slot | None" = None
    #: Action beim Drehen im Uhrzeigersinn.
    turn_right: "Slot | None" = None
    #: Nach wie vielen Rasten ausgelöst wird. Ein zügiger Dreh erzeugt
    #: schnell ein Dutzend Rasten — „nächster Titel“ darf nicht ein Dutzend
    #: Mal feuern. Gezählt statt nach Zeit gedrosselt: So führt dieselbe
    #: Handbewegung immer zum selben Ergebnis, egal wie schnell sie war.
    turn_every: int = 2

    # -- Multi-Aktion ------------------------------------------------------
    # Nur belegt, wenn die Belegung auf dem Plugin ``multi`` liegt. Die
    # Schritte stehen hier und nicht in ``settings``, weil sie *Verweise auf
    # Actions* sind: So sind sie typisiert, und beim Entfernen eines Plugins
    # findet die App auch die Schritte, die darauf zeigen.

    #: Schritte der Kette. Beim Umschalter (``action_id="switch"``) ist das
    #: die Kette für den Weg „aus → an“.
    steps: list[Step] = Field(default_factory=list)
    #: Zweite Kette des Umschalters („an → aus“).
    steps_off: list[Step] = Field(default_factory=list)
    #: Kette wiederholen, bis erneut gedrückt wird.
    repeat: bool = False
    #: Zustand des Umschalters — gehört in die Config, damit eine Taste nach
    #: einem Neustart nicht plötzlich verkehrt herum steht.
    toggled: bool = False

    # -- Dial-Stack --------------------------------------------------------

    #: Weitere Belegungen desselben Dials. Der Slot selbst ist Eintrag 1,
    #: hier stehen die Einträge 2..n. Umgeschaltet wird mit langem Druck auf
    #: den Dial; welcher Eintrag gerade oben liegt, führt die Runtime.
    stack: list["Slot"] = Field(default_factory=list)

    #: Für KI-Assistenten freigegeben. ``None`` heißt: nicht freigegeben.
    #: Gilt nur für die Belegung selbst, nicht für ihre Zweige.
    ai: AiAccess | None = None


class TouchWallpaper(BaseModel):
    """Hintergrundbild des Touchstrips — je Seite eines.

    Es ersetzt den Grund der vier Dial-Segmente: Wo eine Belegung keinen
    eigenen Hintergrund gewählt hat, steht das Bild; wer für ein Segment
    bewusst eine Farbe oder einen Verlauf einstellt, bekommt weiterhin
    diese. Anders herum wäre es nie zu sehen — die Segmente zeichnen
    standardmäßig deckendes Schwarz.

    Maße: Der Streifen hat 800 × 100 Pixel. Elgatos SDK nennt 200 × 100 pro
    Dial-Segment, was dasselbe in vier Teilen ist.
    """

    enabled: bool = False
    #: ``upload:<dateiname>`` oder ``plugin:<id>``.
    source: str = ""
    #: ``cover`` füllt den Streifen, ``contain`` zeigt das ganze Bild.
    fit: Literal["cover", "contain"] = "cover"
    #: Deckkraft in Prozent. Unter 100 tritt das Bild hinter die Belegungen
    #: zurück, statt mit ihnen um Aufmerksamkeit zu ringen.
    opacity: int = 100


class Page(BaseModel):
    """Eine Seite bzw. ein Ordner innerhalb eines Profils."""

    id: str = Field(default_factory=_new_id)
    name: str = "Seite"
    #: None = Wurzelseite. Sonst die Page, zu der "Zurück" springt.
    parent_id: str | None = None
    #: Position unter den Geschwistern — kleiner Wert zuerst. Bestimmt die
    #: Reihenfolge in der GUI *und* die Blätter-Richtung von Wischen und
    #: "Nächste Seite". Bei Gleichstand (z. B. Configs aus der Zeit vor
    #: diesem Feld) entscheidet die Reihenfolge im ``pages``-Dict.
    order: int = 0
    #: Index (0..7) → Belegung. Leere Plätze fehlen schlicht.
    keys: dict[int, Slot] = Field(default_factory=dict)
    #: Index (0..3) → Belegung des Dials inkl. seines Touchstrip-Segments.
    dials: dict[int, Slot] = Field(default_factory=dict)
    #: Die Infoleiste des Neo, nur Index 0. Leer zeigt sie Seite und Uhrzeit.
    infobar: dict[int, Slot] = Field(default_factory=dict)
    #: Hintergrundbild des Touchstrips — je Seite ein eigenes.
    touch_wallpaper: TouchWallpaper = Field(default_factory=TouchWallpaper)

    def slots(self, input_type: str) -> dict[int, Slot]:
        """Die Belegungen einer Eingabeart. Unbekannte Arten werfen."""
        if input_type == "key":
            return self.keys
        if input_type == "dial":
            return self.dials
        if input_type == "infobar":
            return self.infobar
        raise ValueError(f"Unbekannte Eingabeart: {input_type}")

    def alle_belegungen(self) -> list[tuple[str, dict[int, Slot]]]:
        """Jede Eingabeart mit ihren Belegungen, für Durchläufe über alles."""
        return [("key", self.keys), ("dial", self.dials), ("infobar", self.infobar)]


class Profile(BaseModel):
    """Ein unabhängiges Belegungs-Set (z. B. „Streaming“ vs. „Arbeit“)."""

    id: str = Field(default_factory=_new_id)
    name: str = "Standard"
    root_page_id: str = ""
    pages: dict[str, Page] = Field(default_factory=dict)
    #: Programme, bei denen dieses Profil von selbst nach vorn kommt —
    #: Teilstücke der Fensterklasse oder des Titels, z. B. ``obs`` oder
    #: ``code``. Leer heißt: nur von Hand oder über eine Taste.
    auto_apps: list[str] = Field(default_factory=list)

    def root_page(self) -> Page:
        page = self.pages.get(self.root_page_id)
        if page is None:
            # Selbstheilung: erste Wurzelseite nehmen, sonst eine anlegen.
            for candidate in self.pages.values():
                if candidate.parent_id is None:
                    self.root_page_id = candidate.id
                    return candidate
            page = Page(name="Start")
            self.pages[page.id] = page
            self.root_page_id = page.id
        return page

    def children(self, parent_id: str | None) -> list[Page]:
        """Unterseiten von ``parent_id`` in ihrer Sortierreihenfolge.

        ``sorted`` ist stabil: Seiten mit gleichem ``order`` behalten die
        Reihenfolge aus dem Dict. Damit sieht eine Config ohne gepflegte
        ``order``-Werte genauso aus wie vorher.
        """
        return sorted(
            (p for p in self.pages.values() if p.parent_id == parent_id),
            key=lambda p: p.order,
        )

    def subtree_ids(self, page_id: str) -> set[str]:
        """``page_id`` und alles darunter — für Löschen und Zyklusprüfung."""
        result = {page_id}
        pending = [page_id]
        while pending:
            current = pending.pop()
            for pid, page in self.pages.items():
                if page.parent_id == current and pid not in result:
                    result.add(pid)
                    pending.append(pid)
        return result

    def reindex(self, parent_id: str | None) -> None:
        """Vergibt 0..n-1 an die Geschwister — hält die Werte lückenlos."""
        for position, page in enumerate(self.children(parent_id)):
            page.order = position

    def move_page(self, page_id: str, parent_id: str | None, index: int) -> None:
        """Hängt eine Seite an ``parent_id`` und setzt sie auf Position ``index``.

        Der Aufrufer muss sichergestellt haben, dass ``parent_id`` weder die
        Seite selbst noch eine ihrer Unterseiten ist — sonst hinge der
        Teilbaum an sich selbst und wäre von der Wurzel aus unerreichbar.
        """
        page = self.pages[page_id]
        old_parent = page.parent_id
        page.parent_id = parent_id

        siblings = [p for p in self.children(parent_id) if p.id != page_id]
        index = max(0, min(index, len(siblings)))
        siblings.insert(index, page)
        for position, sibling in enumerate(siblings):
            sibling.order = position

        if old_parent != parent_id:
            self.reindex(old_parent)

    def path_to_root(self, page_id: str) -> list[str]:
        """Kette von der Wurzel bis ``page_id`` (für Breadcrumbs/Zurück)."""
        chain: list[str] = []
        seen: set[str] = set()
        current = page_id
        while current and current not in seen:
            seen.add(current)
            chain.append(current)
            page = self.pages.get(current)
            if page is None or page.parent_id is None:
                break
            current = page.parent_id
        chain.reverse()
        return chain


# --------------------------------------------------------------------------
# Geräte- und Anwendungseinstellungen
# --------------------------------------------------------------------------


class Screensaver(BaseModel):
    """Bildschirmschoner über das ganze Deck."""

    enabled: bool = False
    #: Woher das Bild kommt: ``upload:<dateiname>`` oder ``plugin:<id>``.
    #: Leer heißt „nichts gewählt“ — dann bleibt der Schoner aus, auch wenn
    #: ``enabled`` gesetzt ist.
    source: str = ""
    #: Nach so vielen Sekunden ohne Eingabe. Bewusst getrennt vom Abdunkeln:
    #: Erst dimmen, dann den Schoner zeigen ist die übliche Reihenfolge, und
    #: mancher will nur eines von beidem.
    after_s: int = 600
    #: Helligkeit während der Schoner läuft.
    brightness: int = 40
    #: ``cover`` füllt das Deck und schneidet ab, ``contain`` zeigt alles.
    fit: Literal["cover", "contain"] = "cover"


class DeviceSettings(BaseModel):
    brightness: int = 70
    #: Idle-Dimming: nach so vielen Sekunden ohne Eingabe abdunkeln. 0 = aus.
    idle_dim_after_s: int = 300
    idle_brightness: int = 15
    #: Schwelle, ab der ein Druck als "lang" gilt.
    long_press_ms: int = 500
    #: Fenster, in dem ein zweiter Druck als Doppeldruck zählt. Nur Tasten
    #: mit hinterlegtem Doppeldruck warten so lange — alle anderen lösen
    #: weiterhin sofort aus.
    double_press_ms: int = 280
    #: Animierte Tastenbilder (GIF, animiertes WebP/PNG) abspielen. Kostet
    #: USB-Bandbreite: jedes Bild geht einzeln zum Gerät.
    animations: bool = True
    #: Obergrenze der Bildrate für animierte Kacheln. Mehr als das schafft
    #: der USB-Weg zum Deck ohnehin nicht sinnvoll.
    animation_fps: int = 10
    #: Intervall des periodischen ``on_tick``-Aufrufs.
    tick_interval_s: float = 1.0
    #: Wischen über den Touchstrip blättert zur nächsten/vorherigen Seite.
    swipe_switches_page: bool = True
    #: Mindeststrecke in Pixeln, ab der eine Bewegung als Wischen zählt —
    #: aufaddiert über die Teilstrecken einer Geste. Am Gerät gemessen liegen
    #: einzelne Teilstrecken bei 40–120 px, ein zügiger Wisch summiert sich
    #: also schnell darüber; kurzes Verrutschen beim Tippen bleibt darunter.
    swipe_min_distance: int = 50
    #: Am Ende der Seitenreihe wieder von vorn beginnen.
    swipe_wraps: bool = True
    #: Bildschirmschoner nach längerer Ruhe.
    screensaver: Screensaver = Field(default_factory=Screensaver)


class DeckBinding(BaseModel):
    """Ein Gerät und was daran hängt.

    Mehrere Decks sind untereinander unabhängig: Jedes zeigt sein eigenes
    Profil, hat eigene Helligkeit, eigenen Bildschirmschoner und eigene
    Zeiten. Verknüpft wird über die **Seriennummer** — die bleibt gleich,
    auch wenn das Gerät an einem anderen USB-Anschluss steckt oder in einer
    anderen Reihenfolge erkannt wird.

    Ein leeres ``serial`` ist der Platzhalter für „das Gerät, das als
    erstes kommt". So funktioniert eine Config aus der Zeit vor mehreren
    Decks unverändert weiter: Sie hat genau eine Bindung ohne Seriennummer,
    und das erste angeschlossene Deck übernimmt sie samt Belegung.
    """

    serial: str = ""
    #: Anzeigename. Leer = Modellbezeichnung des Geräts.
    name: str = ""
    deck_type: str = ""
    profile_id: str = ""
    device: DeviceSettings = Field(default_factory=DeviceSettings)
    #: Reihenfolge in der GUI.
    order: int = 0

    #: ``hardware`` hängt am USB, ``virtual`` ist ein Overlay auf dem
    #: Bildschirm, ``network`` ein Deck, das jemand anderes im selben Netz
    #: im Browser bedient. Für alles darüber — Seiten, Tastenlogik,
    #: Multi-Aktionen — ist der Unterschied belanglos: Die Deck-Sitzung weiß
    #: nicht, woher ihre Eingaben kommen und wohin ihre Bilder gehen.
    kind: Literal["hardware", "virtual", "network"] = "hardware"
    #: Nicht bei ``hardware``: Größe des Rasters. Frei wählbar — ein Deck
    #: ohne Gehäuse hat keine feste Tastenzahl.
    columns: int = 4
    rows: int = 2
    #: Zahl der Dials unter den Tasten. 0 = keine.
    dials: int = 0
    #: Kantenlänge einer Kachel in Pixeln, in der gerendert wird.
    key_size: int = 120
    #: Overlay ohne eigenen Grund — es schweben dann nur die Kacheln über
    #: dem Bildschirm, ohne Platte darunter.
    overlay_transparent: bool = False
    #: Unbelegte Kacheln gar nicht erst zeigen. Auf einem Gerät muss jede
    #: Taste sichtbar bleiben, ein Overlay darf dagegen genau so groß sein
    #: wie das, was darauf liegt.
    hide_empty: bool = False
    #: Das Overlay verschwindet von selbst, sobald eine Kachel angeklickt
    #: wurde — wie ein Menü, nicht wie ein Fenster. Wer länger drauf bleibt
    #: (Push-to-Talk), trifft das erst beim Loslassen.
    overlay_close_on_click: bool = False
    #: Wo das Overlay zuletzt abgelegt wurde. ``-1`` heißt „noch nie
    #: verschoben" — dann sucht sich der Overlay-Dienst eine Stelle. Die
    #: Position gehört zum Deck und nicht zur auslösenden Taste: Wer das
    #: Overlay einmal dorthin gezogen hat, wo es ihm passt, will es dort
    #: wiederfinden, egal von welcher Taste aus er es ruft.
    overlay_x: int = -1
    overlay_y: int = -1
    #: Tastenkombination, die das Overlay holt und wieder wegschickt —
    #: Schreibweise wie bei der Hotkey-Aktion (``"ctrl+alt+d"``). Leer heißt
    #: „kein Kurzbefehl". Ein Deck ohne Gehäuse hat sonst keinen Griff:
    #: Wer nur ein virtuelles Deck hat, käme ohne die Oberfläche gar nicht
    #: an es heran.
    overlay_hotkey: str = ""

    # -- Nur bei ``network`` -----------------------------------------------

    #: Passwort als abgeleiteter Schlüssel, nie im Klartext. Leer heißt: noch
    #: keins gesetzt — dann bleibt das Deck im Netz gesperrt. Ein Deck, das
    #: fremde Rechner steuert, darf nicht versehentlich offen stehen.
    password_hash: str = ""
    #: Ob das Deck im Netz angeboten wird. Ausgeschaltet bleibt es ein
    #: gewöhnliches Deck, das nur lokal existiert.
    network_enabled: bool = True

    @property
    def is_virtual(self) -> bool:
        """Kein Gerät am USB — die Bilder entstehen im Speicher.

        Gilt für Overlay *und* Netz-Deck: Beide hängen an derselben
        :class:`~deckswitch.virtualdeck.VirtualDevice`. Nur die Bedienung
        unterscheidet sich, und die steht außerhalb der Deck-Sitzung.
        """
        return self.kind in ("virtual", "network")

    @property
    def is_overlay(self) -> bool:
        """Wird als Fläche auf dem eigenen Bildschirm gezeigt."""
        return self.kind == "virtual"

    @property
    def is_network(self) -> bool:
        return self.kind == "network"


class AppSettings(BaseModel):
    language: Literal["de", "en"] = "de"
    # Hier stand bis zum 2026-09-08 ``active_iconset``. Die eingebauten
    # Symbole gehören zum Programm und kommen jetzt fest aus
    # ``services.icons.SYSTEM_ICONSET``; hochgeladene Sets sind für die
    # Kacheln da und werden je Belegung gewählt. Ältere Konfigurationen
    # tragen das Feld noch — Pydantic übergeht es beim Laden.
    host: str = "127.0.0.1"
    port: int = Field(default=8770, ge=0, le=65535)
    #: Eigener Port für Netz-Decks. Bewusst getrennt vom Port oben: Der
    #: bedient die Oberfläche und darf deshalb das Gerät und die gesamte
    #: Konfiguration ändern — der gehört ausschließlich auf ``127.0.0.1``.
    #: Ins Netz geht nur die zweite, viel kleinere Anwendung.
    network_port: int = Field(default=8771, ge=0, le=65535)

    @field_validator("port", "network_port", mode="before")
    @classmethod
    def _port_im_bereich(cls, wert: Any, info: ValidationInfo) -> Any:
        """Ein unmöglicher Port fällt auf den Standard zurück.

        Würde er abgelehnt, gälte die ganze Datei als kaputt und alle
        Belegungen landeten in der Sicherungskopie, nur wegen dieses Werts.
        """
        try:
            zahl = int(wert)
        except (TypeError, ValueError):
            zahl = -1
        if 0 <= zahl <= 65535:
            return zahl
        standard = cls.model_fields[info.field_name].default
        log.warning("Port %r für %s ungültig, nehme %s", wert, info.field_name, standard)
        return standard

    #: Selbsttätig nach neuen Fassungen der Anwendung suchen. Installiert wird
    #: auch damit nur auf Knopfdruck.
    update_check: bool = True

    #: Vom User festgelegte Reihenfolge der Plugins (IDs). Was hier fehlt —
    #: etwa ein frisch installiertes Plugin — wird hinten angehängt.
    plugin_order: list[str] = Field(default_factory=list)


class Config(BaseModel):
    version: int = CONFIG_VERSION
    app: AppSettings = Field(default_factory=AppSettings)
    #: Vorlage für neu hinzukommende Geräte — und die Einstellungen des
    #: einen Decks in Configs, die noch keine ``decks`` kennen.
    device: DeviceSettings = Field(default_factory=DeviceSettings)
    #: Seriennummer → Bindung. Wird beim ersten Start aus ``device`` und dem
    #: aktiven Profil erzeugt.
    decks: dict[str, DeckBinding] = Field(default_factory=dict)
    active_profile_id: str = ""
    profiles: dict[str, Profile] = Field(default_factory=dict)
    #: Globale Einstellungen pro Plugin (OBS-Host, Discord-App-ID, …) —
    #: getrennt von den Settings einer einzelnen Belegung.
    plugin_settings: dict[str, dict[str, Any]] = Field(default_factory=dict)
    #: Deaktivierte Plugins (ID-Liste), damit man sie in der GUI abschalten kann.
    disabled_plugins: list[str] = Field(default_factory=list)

    # -- Zugriffshelfer ----------------------------------------------------

    def active_profile(self) -> Profile:
        profile = self.profiles.get(self.active_profile_id)
        if profile is None:
            if not self.profiles:
                profile = _make_default_profile()
                self.profiles[profile.id] = profile
            else:
                profile = next(iter(self.profiles.values()))
            self.active_profile_id = profile.id
        return profile

    def page(self, page_id: str | None = None, profile_id: str | None = None) -> Page:
        profile = self.profile(profile_id) if profile_id else self.active_profile()
        if page_id and page_id in profile.pages:
            return profile.pages[page_id]
        return profile.root_page()

    def profile(self, profile_id: str | None) -> Profile:
        """Ein bestimmtes Profil — mit Rückfall auf das aktive.

        Der Rückfall ist kein Kaschieren: Ein Deck kann auf ein Profil
        zeigen, das jemand gelöscht hat. Dann ist ein sichtbares Ersatzprofil
        deutlich besser als ein schwarzes Gerät.
        """
        if profile_id and profile_id in self.profiles:
            return self.profiles[profile_id]
        return self.active_profile()

    # -- Deck-Bindungen ----------------------------------------------------

    def decks_in_order(self) -> list[DeckBinding]:
        return sorted(self.decks.values(), key=lambda b: (b.order, b.name, b.serial))

    def ensure_decks(self) -> None:
        """Legt beim ersten Start die Bindung für das eine Deck an.

        Configs aus der Zeit vor mehreren Geräten haben genau ein Profil und
        keine Bindung. Die bekommen hier einen Platzhalter ohne
        Seriennummer — das erste angeschlossene Deck übernimmt ihn.
        """
        if self.decks:
            return
        profile = self.active_profile()
        self.decks[""] = DeckBinding(
            serial="", profile_id=profile.id, device=self.device.model_copy(deep=True)
        )

    def new_profile_for_deck(self, name: str) -> Profile:
        """Ein frisches, leeres Profil für ein neu hinzugekommenes Gerät."""
        profile = _make_default_profile()
        profile.name = name or "Deck"
        self.profiles[profile.id] = profile
        return profile


Slot.model_rebuild()


def _make_default_profile() -> Profile:
    root = Page(name="Start")
    return Profile(name="Standard", root_page_id=root.id, pages={root.id: root})


def default_config() -> Config:
    profile = _make_default_profile()
    return Config(active_profile_id=profile.id, profiles={profile.id: profile})


# --------------------------------------------------------------------------
# Persistenz
# --------------------------------------------------------------------------


class ConfigStore:
    """Lädt/speichert die Config als JSON unter ``~/.config/deckswitch/``.

    Schreibt atomar (temp + replace) und legt bei kaputtem JSON eine
    ``.broken``-Kopie an, statt die Belegung des Users stillschweigend zu
    verlieren.
    """

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or paths.CONFIG_FILE
        self.config: Config = default_config()
        #: Speichern kann aus mehreren Threads kommen (Plugin-Hooks laufen im
        #: Executor). Ohne Sperre schreiben zwei gleichzeitig in dieselbe
        #: Zwischendatei, und einer von beiden findet sie danach nicht mehr.
        self._schreibsperre = threading.Lock()

    def peek_app(self) -> AppSettings:
        """Die App-Einstellungen, nur gelesen.

        Für den Start, der Host und Port wissen muss, bevor die Runtime
        lädt. Schreibt nichts und legt nichts an: Fehlt die Datei oder ist
        sie kaputt, gelten die Vorgaben, und das eigentliche Laden meldet
        den Fehler später dort, wo die Oberfläche ihn sieht.
        """
        try:
            daten = json.loads(self.path.read_text(encoding="utf-8"))
            return AppSettings.model_validate(daten.get("app") or {})
        except (OSError, ValueError, AttributeError, ValidationError):
            return AppSettings()

    def load(self) -> Config:
        if not self.path.exists():
            self.config = default_config()
            self.save()
            return self.config

        try:
            # Das Lesen gehört mit hinein: Eine Datei in falscher Kodierung
            # scheitert schon hier, und das bei jedem Start aufs Neue.
            raw = self.path.read_text(encoding="utf-8")
            data = json.loads(raw)
            self.config = Config.model_validate(data)
        except (ValueError, ValidationError, OSError) as exc:
            # Mit Zeitstempel: Geht die Datei ein zweites Mal kaputt, bliebe
            # sonst nur die jüngere Kopie übrig.
            stempel = time.strftime("%Y%m%d-%H%M%S")
            backup = self.path.with_name(f"{self.path.stem}.broken-{stempel}.json")
            self.config = default_config()
            try:
                shutil.copy2(self.path, backup)
            except OSError:
                # Ohne Kopie wird die Datei nicht überschrieben, sonst wäre
                # die Belegung ersatzlos weg.
                log.exception("Kopie der unlesbaren Config nicht möglich")
                raise ConfigLoadError(
                    texte.t("config.config_unlesbar_ohne_kopie", exc=exc)
                ) from exc
            self.save()
            raise ConfigLoadError(
                texte.t("config.config_unlesbar_kopie_liegt", exc=exc, backup=backup)
            ) from exc

        self.config.active_profile()  # Selbstheilung erzwingen
        return self.config

    def save(self, config: Config | None = None) -> None:
        if config is not None:
            self.config = config
        with self._schreibsperre:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._rotate_backup()
            payload = self.config.model_dump(mode="json", exclude_none=False)
            text = json.dumps(payload, indent=2, ensure_ascii=False)
            # Eigene Zwischendatei je Vorgang, im selben Ordner, damit das
            # Umbenennen atomar bleibt.
            fd, name = tempfile.mkstemp(
                prefix=f".{self.path.name}.", suffix=".tmp", dir=self.path.parent
            )
            tmp = Path(name)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as datei:
                    datei.write(text)
                tmp.replace(self.path)
            except BaseException:
                tmp.unlink(missing_ok=True)
                raise

    def _rotate_backup(self) -> None:
        """Legt den bisherigen Stand beiseite, bevor er überschrieben wird.

        Eine Belegung ist Handarbeit von Stunden und steht in genau einer
        Datei. Wer sie überschreibt — ein Fehlgriff, ein Import, ein Testlauf
        ohne eigenes ``XDG_CONFIG_HOME`` — hat sie sonst ersatzlos verloren.
        Deshalb wandert vor jedem Schreiben eine Kopie in den Verlauf.

        Höchstens einmal je Stunde, damit häufiges Speichern (jeder Regler am
        Deck ruft ``save``) den Verlauf nicht in Minuten leerdrückt.
        """
        if not self.path.is_file():
            return
        ordner = paths.BACKUP_DIR
        ordner.mkdir(parents=True, exist_ok=True)

        stempel = time.strftime("%Y%m%d-%H", time.localtime())
        ziel = ordner / f"config-{stempel}.json"
        # Für diese Stunde ist der Ausgangsstand womöglich schon gesichert —
        # aufgeräumt wird trotzdem, sonst bliebe ein alter Verlauf so lange
        # liegen, bis zufällig eine neue Stunde beginnt.
        if not ziel.exists():
            try:
                shutil.copy2(self.path, ziel)
            except OSError:
                log.warning("Sicherung der Config nicht möglich", exc_info=True)

        self._prune_backups()

    @staticmethod
    def _prune_backups() -> None:
        """Räumt den Verlauf auf: nach Alter, dann nach Dichte.

        Drei Regeln, von grob nach fein:

        1. Älter als ``BACKUP_MAX_AGE_DAYS`` — weg.
        2. Älter als ``BACKUP_FULL_HOURS`` — je Tag bleibt nur der letzte
           Stand. So bleibt der Verlauf über eine Woche überschaubar, statt
           auf über hundert Dateien anzuwachsen.
        3. Bleiben trotzdem mehr als ``BACKUP_KEEP`` übrig, gehen die
           ältesten.

        Der Zeitpunkt kommt aus dem Dateinamen (``config-JJJJMMTT-HH.json``)
        und nur ersatzweise aus der Änderungszeit: Ein Kopiervorgang oder ein
        Umzug des Datenverzeichnisses setzt Zeitstempel neu, den Namen nicht.
        """
        ordner = paths.BACKUP_DIR
        if not ordner.is_dir():
            return

        jetzt = time.time()
        staende: list[tuple[float, str, Path]] = []
        for datei in ordner.glob("config-*.json"):
            stempel = datei.stem.removeprefix("config-")
            try:
                zeit = time.mktime(time.strptime(stempel, "%Y%m%d-%H"))
                tag = stempel.split("-")[0]
            except ValueError:
                try:
                    zeit = datei.stat().st_mtime
                except OSError:
                    continue
                tag = time.strftime("%Y%m%d", time.localtime(zeit))
            staende.append((zeit, tag, datei))

        staende.sort(key=lambda eintrag: eintrag[0], reverse=True)

        behalten: list[Path] = []
        tage_gesehen: set[str] = set()
        for zeit, tag, datei in staende:
            alter = jetzt - zeit
            if alter > BACKUP_MAX_AGE_DAYS * 86400:
                datei.unlink(missing_ok=True)
                continue
            if alter > BACKUP_FULL_HOURS * 3600:
                if tag in tage_gesehen:
                    datei.unlink(missing_ok=True)
                    continue
                tage_gesehen.add(tag)
            behalten.append(datei)

        for veraltet in behalten[BACKUP_KEEP:]:
            veraltet.unlink(missing_ok=True)

    # -- Export/Import -----------------------------------------------------

    def export_json(self) -> str:
        return json.dumps(
            self.config.model_dump(mode="json"), indent=2, ensure_ascii=False
        )

    def import_json(self, raw: str, *, merge_profiles: bool = False) -> Config:
        """Importiert eine exportierte Config.

        ``merge_profiles=True`` übernimmt nur die Profile und lässt Geräte-/
        App-Einstellungen unangetastet — praktisch beim Umzug auf ein
        zweites System.
        """
        data = json.loads(raw)
        incoming = Config.model_validate(data)
        if merge_profiles:
            self.config.profiles.update(incoming.profiles)
            if incoming.active_profile_id in self.config.profiles:
                self.config.active_profile_id = incoming.active_profile_id
        else:
            self.config = incoming
        self.save()
        return self.config


class ConfigLoadError(RuntimeError):
    """Config war vorhanden, aber nicht lesbar — Detail steckt in der Message."""
