"""KI-Assistenten an das Deck anbinden (Model Context Protocol).

Ein Assistent wie Claude kann so Tasten auslösen, die jemand ausdrücklich
dafür freigegeben hat. Freigegeben wird je Belegung (``Slot.ai``), mit einer
Beschreibung, die dem Assistenten sagt, wofür die Taste gut ist. Alles
andere am Deck bleibt ihm verborgen: Er sieht keine Config, kann nichts
umbauen und keine Taste drücken, die nicht freigegeben ist.

Es gibt zwei Wege hinein:

* **HTTP** unter ``/mcp`` auf dem Port der Oberfläche (Streamable HTTP, nur
  Anfrage und Antwort, kein Ereignisstrom). Es gelten dieselben Riegel wie
  für die übrige API: nur ``127.0.0.1``, fremde ``Origin`` abgewiesen.
* **stdio** über ``deckswitch --mcp-stdio`` für Clients, die einen Prozess
  starten wollen. Der reicht jede Zeile an ``/mcp`` weiter und gibt die
  Antwort zurück; die Arbeit macht der laufende Dienst.

Das Protokoll ist hier von Hand umgesetzt. Gebraucht werden vier Methoden,
und das offizielle Paket brächte einen eigenen Server samt Abhängigkeiten
mit, die in den Distributionen nicht überall paketiert sind.
"""

from __future__ import annotations

import json
import logging
import os
import shlex
import shutil
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from . import __version__, texte
from .config import AppSettings
from .plugins.base import localize

if TYPE_CHECKING:
    from .config import Page, Slot
    from .deck import Deck
    from .runtime import Runtime

log = logging.getLogger(__name__)

#: Protokollstände, die dieser Server versteht. Fragt ein Client nach einem
#: davon, bekommt er ihn; sonst den neuesten, und er entscheidet selbst.
PROTOKOLLE = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")

PFAD = "/mcp"

# JSON-RPC-Fehlercodes
PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602

#: Was der Assistent über die Werkzeuge erfährt. Bewusst englisch: Die Texte
#: sind für das Modell, nicht für die Oberfläche.
WERKZEUGE = [
    {
        "name": "list_actions",
        "title": "List deck actions",
        "description": (
            "Lists the Stream Deck actions the user has released for AI use, "
            "with what each one does. Call this before trigger_action."
        ),
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
    {
        "name": "trigger_action",
        "title": "Trigger deck action",
        "description": (
            "Runs one released Stream Deck action, as if its key were pressed "
            "briefly. The id comes from list_actions. The deck stays on its "
            "current page."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "string", "description": "Action id from list_actions"},
            },
            "required": ["id"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": True},
    },
]

ANLEITUNG = (
    "DECK//SWITCH controls the user's Stream Deck. Only actions the user has "
    "explicitly released are available. Use list_actions to see them and "
    "trigger_action to run one."
)


@dataclass(frozen=True)
class Freigabe:
    """Eine freigegebene Belegung, wie der Assistent sie sieht."""

    id: str
    deck: "Deck"
    page_id: str
    input_type: str
    index: int
    name: str
    beschreibung: str
    seite: str
    sichtbar: bool

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.beschreibung,
            "deck": self.deck.label,
            "profile": self.deck.profile.name,
            "page": self.seite,
            "input": self.input_type,
            "on_current_page": self.sichtbar,
        }


def _kennung(deck: "Deck", page_id: str, input_type: str, index: int) -> str:
    return f"{deck.key}/{page_id}/{input_type}/{index}"


def _name(runtime: "Runtime", slot: "Slot", input_type: str, index: int) -> str:
    """Was auf der Taste steht, sonst der Name der Aktion."""
    beschriftung = slot.appearance.label_text.strip()
    if beschriftung:
        return beschriftung
    sprache = runtime.config.app.language
    geladen = runtime.registry.plugins.get(slot.plugin_id)
    if geladen is not None:
        for aktion in geladen.manifest.actions:
            if aktion.id == slot.action_id:
                return localize(aktion.name, sprache)
    return f"{slot.plugin_id}.{slot.action_id} ({input_type} {index + 1})"


def freigaben(runtime: "Runtime") -> list[Freigabe]:
    """Alle freigegebenen Belegungen auf den Profilen, die gerade auf einem Deck liegen.

    Ein Profil, das auf keinem Deck liegt, fehlt: Ausgelöst wird immer über
    ein Deck, weil Plugins wissen wollen, auf welchem sie laufen. Liegt
    dasselbe Profil auf zwei Decks, erscheint jede Belegung einmal.
    """
    gesehen: set[tuple[str, str, str, int]] = set()
    liste: list[Freigabe] = []
    for deck in runtime.decks_in_order():
        profil = deck.profile
        seiten: dict[str, "Page"] = profil.pages
        for page_id, seite in seiten.items():
            for input_type, belegungen in seite.alle_belegungen():
                if input_type not in ("key", "dial"):
                    continue
                for index, slot in sorted(belegungen.items()):
                    if slot.ai is None:
                        continue
                    schluessel = (profil.id, page_id, input_type, index)
                    if schluessel in gesehen:
                        continue
                    gesehen.add(schluessel)
                    liste.append(Freigabe(
                        id=_kennung(deck, page_id, input_type, index),
                        deck=deck,
                        page_id=page_id,
                        input_type=input_type,
                        index=index,
                        name=_name(runtime, slot, input_type, index),
                        beschreibung=slot.ai.description.strip(),
                        seite=seite.name,
                        sichtbar=deck.current_page_id_value == page_id,
                    ))
    return liste


# ---------------------------------------------------------------------------
# JSON-RPC
# ---------------------------------------------------------------------------


def _fehler(kennung: Any, code: int, text: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": kennung, "error": {"code": code, "message": text}}


def _ergebnis(kennung: Any, ergebnis: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": kennung, "result": ergebnis}


def _werkzeug_antwort(daten: Any, *, fehler: bool = False) -> dict[str, Any]:
    if isinstance(daten, str):
        return {"content": [{"type": "text", "text": daten}], "isError": fehler}
    return {
        "content": [{"type": "text", "text": json.dumps(daten, ensure_ascii=False, indent=2)}],
        "structuredContent": daten,
        "isError": fehler,
    }


async def _rufe_werkzeug(runtime: "Runtime", name: str, argumente: dict[str, Any]) -> dict[str, Any]:
    if name == "list_actions":
        return _werkzeug_antwort({"actions": [f.as_dict() for f in freigaben(runtime)]})

    kennung = argumente.get("id")
    if not isinstance(kennung, str) or not kennung:
        # Als Ergebnis mit isError, nicht als Protokollfehler: So sieht das
        # Modell, was fehlt, und kann es beim nächsten Aufruf richtig machen.
        return _werkzeug_antwort(texte.t("mcp.id_fehlt"), fehler=True)
    treffer = next((f for f in freigaben(runtime) if f.id == kennung), None)
    if treffer is None:
        return _werkzeug_antwort(texte.t("mcp.nicht_freigegeben", id=kennung), fehler=True)
    log.info("KI löst aus: %s (%s)", treffer.name, treffer.id)
    if not await treffer.deck.fire_slot(treffer.input_type, treffer.index, treffer.page_id):
        return _werkzeug_antwort(texte.t("mcp.nicht_ausgeloest", name=treffer.name), fehler=True)
    return _werkzeug_antwort(texte.t("mcp.ausgeloest", name=treffer.name))


async def bearbeite(runtime: "Runtime", nachricht: Any) -> dict[str, Any] | None:
    """Eine JSON-RPC-Nachricht. ``None`` heißt: Benachrichtigung, keine Antwort."""
    if not isinstance(nachricht, dict) or nachricht.get("jsonrpc") != "2.0":
        return _fehler(None, INVALID_REQUEST, "Invalid Request")
    methode = nachricht.get("method")
    if "id" not in nachricht:
        # Benachrichtigungen (initialized, cancelled) brauchen keine Antwort.
        return None
    if methode is None and ("result" in nachricht or "error" in nachricht):
        # Eine Antwort des Clients auf eine Anfrage, die dieser Server nie
        # stellt. Annehmen und vergessen.
        return None
    kennung = nachricht["id"]
    if not isinstance(methode, str):
        return _fehler(kennung, INVALID_REQUEST, "Invalid Request")
    parameter = nachricht.get("params") or {}
    if not isinstance(parameter, dict):
        return _fehler(kennung, INVALID_PARAMS, "params must be an object")

    if methode == "initialize":
        gewuenscht = parameter.get("protocolVersion")
        return _ergebnis(kennung, {
            "protocolVersion": gewuenscht if gewuenscht in PROTOKOLLE else PROTOKOLLE[0],
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "deckswitch", "title": "DECK//SWITCH", "version": __version__},
            "instructions": ANLEITUNG,
        })
    if methode == "ping":
        return _ergebnis(kennung, {})
    if methode == "tools/list":
        return _ergebnis(kennung, {"tools": WERKZEUGE})
    if methode == "tools/call":
        name = parameter.get("name")
        if name not in {w["name"] for w in WERKZEUGE}:
            return _fehler(kennung, INVALID_PARAMS, f"Unknown tool: {name}")
        argumente = parameter.get("arguments") or {}
        if not isinstance(argumente, dict):
            return _fehler(kennung, INVALID_PARAMS, "arguments must be an object")
        return _ergebnis(kennung, await _rufe_werkzeug(runtime, name, argumente))
    return _fehler(kennung, METHOD_NOT_FOUND, f"Method not found: {methode}")


# ---------------------------------------------------------------------------
# stdio-Brücke
# ---------------------------------------------------------------------------


def stdio_befehl(port: int) -> str:
    """Der Befehl, den ein Client für die Brücke starten soll.

    Ein Paket legt ``deckswitch`` in den Pfad. Eine Installation aus dem
    Quellcode hat nur ihre venv, dann muss deren Python genannt werden.
    """
    teile = (
        ["deckswitch"]
        if shutil.which("deckswitch")
        else [os.path.abspath(sys.executable), "-m", "deckswitch"]
    )
    teile.append("--mcp-stdio")
    if port != AppSettings.model_fields["port"].default:
        teile += ["--port", str(port)]
    return shlex.join(teile)


def stdio_bruecke(port: int) -> int:
    """Reicht JSON-RPC von stdin an den laufenden Dienst und zurück.

    Jede Zeile auf stdin ist eine Nachricht, jede Antwort eine Zeile auf
    stdout. Auf stdout darf sonst nichts landen, Meldungen gehen nach stderr.
    """
    adresse = f"http://127.0.0.1:{port}{PFAD}"
    # Ohne Proxy: Ein gesetztes http_proxy nähme sonst auch 127.0.0.1 mit.
    oeffner = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for zeile in sys.stdin:
        zeile = zeile.strip()
        if not zeile:
            continue
        try:
            kennung = json.loads(zeile).get("id")
        except (ValueError, AttributeError):
            kennung = None
        anfrage = urllib.request.Request(
            adresse,
            data=zeile.encode(),
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream",
            },
            method="POST",
        )
        try:
            with oeffner.open(anfrage, timeout=60) as antwort:
                koerper = antwort.read().decode()
        except urllib.error.HTTPError as exc:
            # Der Dienst läuft und hat abgelehnt. Seine JSON-RPC-Antwort
            # gehört zum Client, auch die auf einen Parse-Fehler mit id null.
            koerper = exc.read().decode(errors="replace")
            try:
                json.loads(koerper)
            except ValueError:
                koerper = json.dumps(_fehler(kennung, -32603, f"HTTP {exc.code}"))
        except (urllib.error.URLError, OSError) as exc:
            print(f"deckswitch: {adresse} nicht erreichbar: {exc}", file=sys.stderr)
            if kennung is None:
                continue
            koerper = json.dumps(_fehler(kennung, -32000, texte.t("mcp.dienst_aus")))
        if koerper.strip():
            sys.stdout.write(koerper.strip() + "\n")
            sys.stdout.flush()
    return 0
