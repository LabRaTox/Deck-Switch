"""Prüft den Zugang für KI-Assistenten (MCP).

Die Aktionen laufen über das eingebaute Plugin ``system``, dessen Hooks hier
abgefangen werden: Gezählt wird, was ankäme, ausgelöst wird nichts.

Aufruf (mit eigener Config, damit die echte unangetastet bleibt):

    cd backend
    env XDG_CONFIG_HOME=/tmp/sd-test XDG_DATA_HOME=/tmp/sd-test \\
        ../.venv/bin/python tests/mcp_test.py

Beendet sich mit Exit-Code 1, sobald eine Prüfung fehlschlägt.
"""
import _wache  # bricht ab, statt in die echte Config zu schreiben
_wache.sichere_umgebung()
import asyncio
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import uvicorn

from deckswitch.config import AiAccess, Appearance, Page, Slot
from deckswitch.runtime import Runtime
from deckswitch.server import create_app

FAILS = []


def check(name, condition, detail=""):
    mark = "✔" if condition else "✘"
    print(f"  {mark} {name}" + (f"  ({detail})" if detail else ""))
    if not condition:
        FAILS.append(name)


async def anfrage(app, methode: str, pfad: str, koerper: bytes = b"", kopf=(),
                  art: bytes = b"application/json") -> tuple[int, bytes]:
    antwort = {"status": 0, "body": b""}

    async def receive():
        return {"type": "http.request", "body": koerper, "more_body": False}

    async def send(nachricht):
        if nachricht["type"] == "http.response.start":
            antwort["status"] = nachricht["status"]
        elif nachricht["type"] == "http.response.body":
            antwort["body"] += nachricht.get("body", b"")

    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
        "method": methode, "scheme": "http", "path": pfad, "raw_path": pfad.encode(),
        "query_string": b"", "root_path": "",
        "headers": [
            (b"host", b"127.0.0.1:8770"),
            (b"content-type", art),
            (b"content-length", str(len(koerper)).encode()),
            *kopf,
        ],
        "client": ("127.0.0.1", 1), "server": ("127.0.0.1", 8770),
    }
    await app(scope, receive, send)
    return antwort["status"], antwort["body"]


async def rpc(app, methode, params=None, kennung=1, kopf=()):
    nachricht = {"jsonrpc": "2.0", "method": methode}
    if kennung is not None:
        nachricht["id"] = kennung
    if params is not None:
        nachricht["params"] = params
    status, roh = await anfrage(app, "POST", "/mcp", json.dumps(nachricht).encode(), kopf)
    return status, (json.loads(roh) if roh else None)


async def main():
    rt = Runtime()
    await rt.start()
    await asyncio.sleep(0.3)
    deck = rt.primary
    profil = deck.profile
    wurzel = profil.root_page()
    andere = Page(name="Zweite", parent_id=wurzel.id)
    profil.pages[andere.id] = andere

    beschriftet = Appearance()
    beschriftet.label_text = "Mikro aus"
    wurzel.keys[0] = Slot(plugin_id="system", action_id="hotkey", appearance=beschriftet,
                          ai=AiAccess(description="Schaltet das Mikrofon stumm"))
    wurzel.keys[1] = Slot(plugin_id="system", action_id="hotkey")  # nicht freigegeben
    wurzel.dials[0] = Slot(plugin_id="system", action_id="hotkey", ai=AiAccess())
    andere.keys[2] = Slot(plugin_id="system", action_id="hotkey", ai=AiAccess(description="Zweite Seite"))
    rt.store.save()
    deck.navigate(wurzel.id)

    # Hooks abfangen: Was ankommt, wird notiert, nichts läuft wirklich.
    plugin = rt.registry.instance("system")
    angekommen: list[tuple[str, str]] = []
    plugin.on_key_down = lambda a, s, ctx: angekommen.append(("down", ctx.page_id))
    plugin.on_key_up = lambda a, s, ctx: angekommen.append(("up", ctx.page_id))
    plugin.on_dial_push = lambda a, s, ctx: angekommen.append(("dial", ctx.page_id))

    app = create_app(rt, host="127.0.0.1", port=8770)

    print("\n== Handschlag ==")
    status, antwort = await rpc(app, "initialize", {
        "protocolVersion": "2025-06-18", "capabilities": {},
        "clientInfo": {"name": "test", "version": "1"},
    })
    ergebnis = (antwort or {}).get("result", {})
    check("initialize antwortet", status == 200 and "tools" in ergebnis.get("capabilities", {}),
          str(antwort))
    check("mit dem Protokollstand des Clients", ergebnis.get("protocolVersion") == "2025-06-18")
    _, antwort = await rpc(app, "initialize", {"protocolVersion": "1999-01-01"})
    check("ein unbekannter Stand bekommt den neuesten",
          antwort["result"]["protocolVersion"] == "2025-11-25")
    status, antwort = await rpc(app, "notifications/initialized", kennung=None)
    check("eine Benachrichtigung bekommt 202 ohne Körper", status == 202 and antwort is None)
    _, antwort = await rpc(app, "ping")
    check("ping", antwort.get("result") == {})
    _, antwort = await rpc(app, "resources/list")
    check("Unbekanntes heißt Methode nicht gefunden",
          antwort.get("error", {}).get("code") == -32601)
    status, roh = await anfrage(app, "POST", "/mcp", b"{kaputt")
    check("kaputtes JSON gibt einen Parse-Fehler",
          status == 400 and json.loads(roh)["error"]["code"] == -32700)
    status, _ = await anfrage(app, "GET", "/mcp")
    check("GET gibt 405, es gibt keinen Ereignisstrom", status == 405)
    status, _ = await anfrage(app, "POST", "/mcp", b'{"jsonrpc":"2.0","id":1,"method":"ping"}',
                              art=b"text/plain")
    check("text/plain wird abgewiesen", status == 415, str(status))
    status, _ = await rpc(app, "ping", kopf=[(b"mcp-protocol-version", b"1999-01-01")])
    check("ein unbekannter Protokollstand im Kopf gibt 400", status == 400, str(status))
    status, _ = await rpc(app, "ping", kopf=[(b"mcp-protocol-version", b"2025-06-18")])
    check("ein bekannter geht durch", status == 200)
    status, roh = await anfrage(app, "POST", "/mcp", b'{"jsonrpc":"2.0","id":5,"result":{}}')
    check("eine Antwort des Clients bekommt 202", status == 202 and not roh, str(status))
    status, _ = await anfrage(app, "POST", "/mcp", b"[]")
    check("ein leerer Stapel ist eine ungültige Anfrage", status == 400, str(status))
    status, _ = await anfrage(app, "POST", "/mcp", b'{"jsonrpc":"1.0","id":1,"method":"ping"}')
    check("eine ungültige Anfrage gibt 400", status == 400, str(status))

    print("\n== Werkzeuge ==")
    _, antwort = await rpc(app, "tools/list")
    namen = [w["name"] for w in antwort["result"]["tools"]]
    check("zwei Werkzeuge", namen == ["list_actions", "trigger_action"], str(namen))

    _, antwort = await rpc(app, "tools/call", {"name": "list_actions", "arguments": {}})
    aktionen = antwort["result"]["structuredContent"]["actions"]
    nach_name = {a["name"]: a for a in aktionen}
    check("nur Freigegebenes ist zu sehen", len(aktionen) == 3, str([a["id"] for a in aktionen]))
    mikro = nach_name.get("Mikro aus", {})
    check("die Beschriftung ist der Name", bool(mikro))
    check("die Beschreibung kommt mit", mikro.get("description") == "Schaltet das Mikrofon stumm")
    check("sichtbar steht dabei", mikro.get("on_current_page") is True)
    zweite = next((a for a in aktionen if a["page"] == "Zweite"), {})
    check("auch Seiten, die gerade nicht zu sehen sind",
          bool(zweite) and zweite.get("on_current_page") is False, str(zweite))
    check("ohne Beschriftung gilt der Aktionsname",
          all(a["name"] and "system.hotkey" not in a["name"] for a in aktionen),
          str([a["name"] for a in aktionen]))
    check("der Text gibt dasselbe als JSON",
          json.loads(antwort["result"]["content"][0]["text"])["actions"] == aktionen)

    print("\n== Auslösen ==")
    _, antwort = await rpc(app, "tools/call", {"name": "trigger_action", "arguments": {"id": mikro["id"]}})
    check("eine freigegebene Taste wird gedrückt und losgelassen",
          angekommen == [("down", wurzel.id), ("up", wurzel.id)], str(angekommen))
    check("ohne Fehler", antwort["result"]["isError"] is False)

    angekommen.clear()
    _, antwort = await rpc(app, "tools/call", {"name": "trigger_action", "arguments": {"id": zweite["id"]}})
    check("eine Taste einer anderen Seite läuft auf ihrer Seite",
          angekommen == [("down", andere.id), ("up", andere.id)], str(angekommen))
    check("das Deck bleibt, wo es war", deck.current_page_id() == wurzel.id)

    angekommen.clear()
    dial = next(a for a in aktionen if a["input"] == "dial")
    await rpc(app, "tools/call", {"name": "trigger_action", "arguments": {"id": dial["id"]}})
    check("ein Dial wird gedrückt", angekommen == [("dial", wurzel.id)], str(angekommen))

    angekommen.clear()
    gesperrt = f"{deck.key}/{wurzel.id}/key/1"
    _, antwort = await rpc(app, "tools/call", {"name": "trigger_action", "arguments": {"id": gesperrt}})
    check("eine nicht freigegebene Taste bleibt unberührt",
          angekommen == [] and antwort["result"]["isError"] is True, str(antwort))
    _, antwort = await rpc(app, "tools/call", {"name": "trigger_action", "arguments": {}})
    check("ohne id ein Werkzeugfehler, den das Modell lesen kann",
          antwort.get("result", {}).get("isError") is True, str(antwort))
    _, antwort = await rpc(app, "tools/call", {"name": "rm_rf", "arguments": {}})
    check("ein unbekanntes Werkzeug ist ein Parameterfehler",
          antwort.get("error", {}).get("code") == -32602)

    print("\n== Riegel ==")
    angekommen.clear()
    status, _ = await rpc(
        app, "tools/call", {"name": "trigger_action", "arguments": {"id": mikro["id"]}},
        kopf=[(b"origin", b"https://boese.example")],
    )
    check("eine fremde Webseite kommt nicht durch", status == 403 and angekommen == [], str(status))

    print("\n== Freigabe übersteht Speichern und Laden ==")
    roh = json.loads(rt.store.path.read_text())
    gespeichert = next(iter(roh["profiles"].values()))["pages"][wurzel.id]["keys"]["0"]
    check("die Freigabe steht in der Datei",
          gespeichert.get("ai") == {"description": "Schaltet das Mikrofon stumm"}, str(gespeichert.get("ai")))
    check("eine Belegung ohne Freigabe trägt null",
          next(iter(roh["profiles"].values()))["pages"][wurzel.id]["keys"]["1"].get("ai") is None)

    print("\n== stdio-Brücke ==")
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="error"))
    faden = threading.Thread(target=server.run, daemon=True)
    faden.start()
    while not server.started:
        await asyncio.sleep(0.05)
    port = server.servers[0].sockets[0].getsockname()[1]
    eingabe = "\n".join(json.dumps(n) for n in [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    ]) + "\n"
    ergebnis = await asyncio.to_thread(
        subprocess.run,
        [sys.executable, "-m", "deckswitch", "--mcp-stdio", "--port", str(port)],
        input=eingabe, capture_output=True, text=True, timeout=30,
        cwd=Path(__file__).resolve().parent.parent,
        # Ein Proxy, den es nicht gibt: Die Brücke darf ihn nicht benutzen.
        env={**os.environ, "http_proxy": "http://127.0.0.1:9", "no_proxy": ""},
    )
    zeilen = [json.loads(z) for z in ergebnis.stdout.splitlines() if z.strip()]
    check("zwei Antworten, die Benachrichtigung bleibt stumm",
          [z.get("id") for z in zeilen] == [1, 2], ergebnis.stdout[:200] + ergebnis.stderr[-300:])
    check("auf stdout steht nur Protokoll",
          all(z.get("jsonrpc") == "2.0" for z in zeilen))
    ergebnis = await asyncio.to_thread(
        subprocess.run,
        [sys.executable, "-m", "deckswitch", "--mcp-stdio", "--port", str(port)],
        input="{kaputt\n", capture_output=True, text=True, timeout=30,
        cwd=Path(__file__).resolve().parent.parent, env=os.environ,
    )
    zeilen = [json.loads(z) for z in ergebnis.stdout.splitlines() if z.strip()]
    check("ein Parse-Fehler kommt als JSON-RPC-Fehler durch, nicht als „Dienst aus“",
          len(zeilen) == 1 and zeilen[0].get("error", {}).get("code") == -32700, ergebnis.stdout)
    server.should_exit = True
    await asyncio.to_thread(faden.join, 5)

    ergebnis = await asyncio.to_thread(
        subprocess.run,
        [sys.executable, "-m", "deckswitch", "--mcp-stdio", "--port", str(port)],
        input=json.dumps({"jsonrpc": "2.0", "id": 7, "method": "ping"}) + "\n",
        capture_output=True, text=True, timeout=30,
        cwd=Path(__file__).resolve().parent.parent, env=os.environ,
    )
    zeilen = [json.loads(z) for z in ergebnis.stdout.splitlines() if z.strip()]
    check("läuft der Dienst nicht, kommt ein Fehler statt Schweigen",
          len(zeilen) == 1 and zeilen[0].get("id") == 7 and "error" in zeilen[0], ergebnis.stdout)

    await rt.stop()


asyncio.run(main())
print()
if FAILS:
    print(f"FEHLGESCHLAGEN ({len(FAILS)}): " + ", ".join(FAILS))
    sys.exit(1)
print("Alle Prüfungen bestanden.")
