"""Prüft jede Twitch-Aktion gegen einen nachgebauten Helix-Server.

Keine Attrappe der eigenen Aufrufe: Das Plugin spricht hier wirklich HTTP,
nur eben mit einem Server, der in dieser Datei steht. Geprüft wird, was
tatsächlich über den Draht geht — Methode, Pfad, Abfrage, Rumpf. Genau
daran scheitert eine API-Anbindung nämlich: nicht am Code, sondern an einem
Feld, das im falschen Teil der Anfrage steht.

Twitch selbst wird dabei nicht befragt. Was der Server hier antwortet, ist
nach Twitchs Dokumentation nachgebaut und so knapp gehalten wie möglich —
geprüft wird, was hinausgeht, nicht was zurückkommt.

Aufruf:

    cd backend
    d=$(mktemp -d); env XDG_CONFIG_HOME=$d XDG_DATA_HOME=$d \\
        ../.venv/bin/python tests/twitch_test.py
"""
import _wache  # bricht ab, statt in die echte Config zu schreiben
_wache.sichere_umgebung()

import asyncio
import json
import pathlib
import socket
import sys
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

PLUGIN_DIR = pathlib.Path(__file__).resolve().parents[2] / "plugin-sources" / "twitch"
import _pluginlader  # noqa: E402
_pluginlader.ueberspringe_ohne(PLUGIN_DIR)

from deckswitch.config import Appearance, Slot, default_config  # noqa: E402
from deckswitch.plugins.base import Manifest, Services, SlotContext  # noqa: E402
from deckswitch.services.icons import IconService  # noqa: E402
from deckswitch.services.render import RenderService  # noqa: E402

from _pluginlader import lade, nachbar  # noqa: E402

twitchmod = lade(PLUGIN_DIR)
# Dieselbe Datei, die auch das Plugin benutzt — nur so wirkt das
# Umbiegen der Adressen unten.
apimod = nachbar(twitchmod, "twitch_api")

FAILS = []


def check(name, bedingung, detail=""):
    print(("  ✔ " if bedingung else "  ✘ ") + name + (f"  ({detail})" if detail else ""))
    if not bedingung:
        FAILS.append(name)


# --------------------------------------------------------------------------
# Der nachgebaute Server
# --------------------------------------------------------------------------

#: Was der Server auf GET antwortet. Wird je Prüfung umgestellt.
ANTWORTEN: dict[str, dict] = {}
#: Jede Anfrage, die hereinkam.
PROTOKOLL: list[dict] = []
#: Pfade, die mit diesem HTTP-Code antworten sollen statt mit 200.
FEHLERCODE: dict[str, int] = {}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # noqa: D102 — sonst rauscht die Ausgabe zu
        pass

    def _antworte(self, daten, code=200):
        roh = json.dumps(daten).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(roh)))
        self.end_headers()
        self.wfile.write(roh)

    def _merke(self, methode):
        pfad, _, abfrage = self.path.partition("?")
        laenge = int(self.headers.get("Content-Length") or 0)
        roh = self.rfile.read(laenge) if laenge else b""
        rumpf = None
        if roh:
            try:
                rumpf = json.loads(roh)
            except json.JSONDecodeError:
                rumpf = dict(urllib.parse.parse_qsl(roh.decode()))
        eintrag = {
            "methode": methode,
            "pfad": pfad.replace("/helix", "", 1).replace("/id", "", 1),
            "abfrage": dict(urllib.parse.parse_qsl(abfrage)),
            "query": urllib.parse.parse_qs(abfrage),
            "rumpf": rumpf,
            "client_id": self.headers.get("Client-Id"),
            "auth": self.headers.get("Authorization"),
        }
        PROTOKOLL.append(eintrag)
        return eintrag

    def do_GET(self):  # noqa: N802 — Name gibt die Bibliothek vor
        eintrag = self._merke("GET")
        antwort = ANTWORTEN.get(eintrag["pfad"], {"data": []})
        if callable(antwort):
            antwort = antwort(eintrag)
        self._antworte(antwort, FEHLERCODE.get(eintrag["pfad"], 200))

    def do_POST(self):  # noqa: N802
        eintrag = self._merke("POST")
        code = FEHLERCODE.get(eintrag["pfad"])
        antwort = ANTWORTEN.get(eintrag["pfad"], {"data": []})
        if callable(antwort):
            antwort, code = antwort(eintrag)
        self._antworte(antwort, code or 200)

    def do_PATCH(self):  # noqa: N802
        eintrag = self._merke("PATCH")
        self._antworte(ANTWORTEN.get(eintrag["pfad"], {"data": []}))

    def do_DELETE(self):  # noqa: N802
        self._merke("DELETE")
        self.send_response(204)
        self.end_headers()


def freier_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def letzte(methode=None, pfad=None):
    """Die jüngste Anfrage, die passt."""
    for eintrag in reversed(PROTOKOLL):
        if methode and eintrag["methode"] != methode:
            continue
        if pfad and eintrag["pfad"] != pfad:
            continue
        return eintrag
    return None


# --------------------------------------------------------------------------

manifest = Manifest.model_validate(json.loads((PLUGIN_DIR / "manifest.json").read_text()))
config = default_config()
icons = IconService()


class FakeRuntime:
    def request_redraw(self, ctx=None):
        pass

    def notify(self, *a, **k):
        pass

    def publish_plugin_status(self, *a):
        pass


services = Services(
    audio=None, icons=icons, render=RenderService(icons), runtime=FakeRuntime(),
    config=config, plugin_dir=PLUGIN_DIR,
)


def ctx_for(action, settings, *, index=0, input_type="key"):
    slot = Slot(plugin_id="twitch", action_id=action, settings=settings,
                appearance=Appearance())
    return SlotContext(
        action_id=action, settings=settings, appearance=slot.appearance,
        input_type=input_type, index=index, page_id="p", profile_id="pr",
        size=(120, 120) if input_type == "key" else (200, 100),
        services=services, slot=slot,
    )


# --------------------------------------------------------------------------
# Mentions and other people's channels
# --------------------------------------------------------------------------

class FakeEventSub:
    """A WebSocket server that speaks Twitch's EventSub messages."""

    def __init__(self):
        self.port = freier_port()
        self.sockets = []
        self.keepalive = 10
        self._number = 0

    async def start(self):
        from websockets.asyncio.server import serve
        self._server = await serve(self._serve, "127.0.0.1", self.port)

    async def stop(self):
        self._server.close()
        await self._server.wait_closed()

    @property
    def url(self):
        return f"ws://127.0.0.1:{self.port}/ws"

    async def _serve(self, ws):
        self.sockets.append(ws)
        await self.send(ws, "session_welcome", {"session": {
            "id": f"session-{len(self.sockets)}", "status": "connected",
            "keepalive_timeout_seconds": self.keepalive, "reconnect_url": None}})
        await ws.wait_closed()

    async def send(self, ws, kind, payload, message_id=None):
        self._number += 1
        meta = {"message_id": message_id or f"m{self._number}", "message_type": kind}
        if kind == "notification":
            meta["subscription_type"] = "channel.chat.message"
        await ws.send(json.dumps({"metadata": meta, "payload": payload}))

    async def chat(self, text, *, sender=("7", "Zuschauer"), channel="labratox",
                   mentions="", reply="", message_id=None, ws=None):
        fragment = {"type": "text", "text": text, "mention": None}
        if mentions:
            fragment = {"type": "mention", "text": text, "mention": {"user_id": mentions}}
        await self.send(ws or self.sockets[-1], "notification", {"event": {
            "broadcaster_user_login": channel, "chatter_user_id": sender[0],
            "chatter_user_name": sender[1], "message_id": "x",
            "message": {"text": text, "fragments": [fragment]},
            "reply": {"parent_user_id": reply} if reply else None,
        }}, message_id)


async def until(condition, seconds=6.0):
    end = asyncio.get_running_loop().time() + seconds
    while asyncio.get_running_loop().time() < end:
        if condition():
            return True
        await asyncio.sleep(0.03)
    return bool(condition())


USERS = {"labratox": "42", "friend": "99", "other": "77"}


def _users(entry):
    login = entry["abfrage"].get("login") or "labratox"
    if login not in USERS:
        return {"data": []}
    return {"data": [{"id": USERS[login], "login": login, "display_name": login.title()}]}


async def check_watching() -> None:
    events = nachbar(twitchmod, "chat_events")
    hub = FakeEventSub()
    await hub.start()
    events.WS_URL = hub.url
    events.CHECK_S = 0.05
    events.BACKOFF_MIN_S = 0.05
    banned = set()

    def subscribe(entry):
        channel = entry["rumpf"]["condition"]["broadcaster_user_id"]
        if channel in banned:
            return {"status": 403, "message": "subscription missing proper authorization"}, 403
        return {"data": [{"id": f"sub-{channel}"}]}, 202

    ANTWORTEN["/users"] = _users
    ANTWORTEN["/eventsub/subscriptions"] = subscribe

    page = next(iter(next(iter(config.profiles.values())).pages.values()))
    page.keys.clear()
    plugin = twitchmod.TwitchPlugin(manifest, services)
    plugin.api.client_id = "pruef-client"
    opened = []
    real_open, twitchmod._oeffne = twitchmod._oeffne, opened.append
    plugin.run_async = lambda coro: asyncio.ensure_future(coro)
    messages = []
    plugin.notify_error = messages.append
    old = {"access_token": "old", "refresh_token": "r", "laeuft_ab": 9e12,
           "login": "labratox", "anzeigename": "LabRaTox", "benutzer_id": "42"}
    try:
        print("\n== A sign-in from an earlier version ==")
        page.keys["0"] = Slot(plugin_id="twitch", action_id="mention", settings={})
        twitchmod._schreib_token(old)
        ANTWORTEN["/validate"] = {"scopes": ["channel:manage:broadcast"], "user_id": "42"}
        PROTOKOLL.clear()
        await plugin.setup()
        tile = ctx_for("mention", {})
        await until(lambda: plugin.api.anmeldung.scopes is not None)
        check("the token is validated at start",
              letzte("GET", "/validate")["auth"] == "OAuth old", str(letzte("GET", "/validate")))
        check("the tile asks to connect again",
              plugin.get_label("mention", {}, tile) == "neu verbinden",
              str(plugin.get_label("mention", {}, tile)))
        check("the card says so too", "neu verbinden" in plugin.get_status()["detail"])
        await asyncio.sleep(0.3)
        check("no chat connection without the permission", not hub.sockets)
        check("a token with unchanged rights is not replaced",
              letzte("POST", "/token") is None)

        ctx = ctx_for("followed_live", {})
        await plugin.on_tick("followed_live", {}, ctx)
        await asyncio.sleep(0.1)
        check("followed channels are not requested either",
              letzte("GET", "/streams/followed") is None)

        print("\n== Mentions arrive ==")
        plugin.api.anmeldung.scopes = list(apimod.SCOPES)
        check("the watcher subscribes", await until(lambda: plugin._watcher.watching))
        entry = letzte("POST", "/eventsub/subscriptions")["rumpf"]
        check("with channel, reader and session",
              entry["type"] == "channel.chat.message" and entry["version"] == "1"
              and entry["condition"] == {"broadcaster_user_id": "42", "user_id": "42"}
              and entry["transport"] == {"method": "websocket", "session_id": "session-1"},
              json.dumps(entry))
        check("quiet at first", plugin.get_state("mention", {}, tile) == "quiet"
              and plugin.get_label("mention", {}, tile) is None)

        await hub.chat("hello everyone")
        await hub.chat("labratoxisch is a word")
        await hub.chat("I am LabRaTox", sender=("42", "LabRaTox"))
        await hub.chat("@LabRaTox hi", mentions="42", message_id="same")
        await hub.chat("@LabRaTox hi", mentions="42", message_id="same")
        check("a mention is noticed",
              await until(lambda: plugin.get_state("mention", {}, tile) == "new"))
        check("the label names the sender",
              plugin.get_label("mention", {}, tile) == "Zuschauer",
              str(plugin.mentions))
        await hub.chat("hey labratox!", sender=("8", "Gast"))
        await hub.chat("yes", sender=("9", "Dritte"), reply="42")
        check("plain name and reply count, other messages and repeats do not",
              await until(lambda: plugin.mentions["labratox"][0] == 3)
              and plugin.get_label("mention", {}, tile) == "3 · Dritte", str(plugin.mentions))

        me = ("42", "LabRaTox")
        await hub.chat("@LabRaTox reply", sender=me, mentions="42", reply="42")
        await hub.chat("@LabRaTox test", sender=me)
        check("an own message counts with an @, but not as a reply",
              await until(lambda: plugin.mentions["labratox"][0] == 4)
              and plugin.mentions["labratox"][1].text == "@LabRaTox test", str(plugin.mentions))

        print("\n== Flashing and pressing ==")
        seen = []
        for _ in range(4):
            await plugin.on_tick("mention", {}, tile)
            seen.append(bool(tile.scratch.get("flash")))
        check("it flashes every second", seen == [True, False, True, False], str(seen))
        await plugin.on_tick("mention", {}, tile)
        bright = plugin.render("mention", {}, tile).tobytes()
        await plugin.on_tick("mention", {}, tile)
        check("and the picture changes", bright != plugin.render("mention", {}, tile).tobytes())
        check("not when switched off", not plugin._flashing({"flash": "off"}))
        check("ten seconds are over at some point", plugin._flashing({"flash": "short"}))
        count, last, _ = plugin.mentions["labratox"]
        plugin.mentions["labratox"] = (count, last, -1e6)
        check("then it only shows", not plugin._flashing({"flash": "short"})
              and plugin.get_state("mention", {}, tile) == "new")
        await plugin.on_key_down("mention", {}, tile)
        check("a press resets it", plugin.get_state("mention", {}, tile) == "quiet"
              and not opened)
        await plugin.on_key_down("mention", {"open_chat": True}, tile)
        check("and opens the chat if wanted",
              opened == ["https://www.twitch.tv/popout/labratox/chat"], str(opened))

        print("\n== Twitch moves the connection ==")
        posts = sum(e["pfad"] == "/eventsub/subscriptions" for e in PROTOKOLL)
        first = hub.sockets[-1]
        await hub.send(first, "session_reconnect", {"session": {
            "id": "session-1", "status": "reconnecting", "reconnect_url": hub.url}})
        await hub.chat("@LabRaTox late", mentions="42", ws=first)
        check("a new connection replaces the old one",
              await until(lambda: len(hub.sockets) == 2 and first.state.name == "CLOSED"))
        check("messages on the old one are not lost",
              await until(lambda: "labratox" in plugin.mentions))
        await hub.chat("@LabRaTox new", mentions="42")
        check("messages on the new one arrive",
              await until(lambda: plugin.mentions["labratox"][0] == 2), str(plugin.mentions))
        check("without subscribing again",
              posts == sum(e["pfad"] == "/eventsub/subscriptions" for e in PROTOKOLL))

        print("\n== Connection lost or silent ==")
        hub.keepalive = 0.1
        events.KEEPALIVE_GRACE_S = 0.3
        await hub.sockets[-1].close()
        check("it reconnects and subscribes again",
              await until(lambda: len(hub.sockets) == 3 and plugin._watcher.watching))
        check("silence counts as lost", await until(lambda: len(hub.sockets) >= 4))
        hub.keepalive, events.KEEPALIVE_GRACE_S = 10, 5.0
        await hub.sockets[-1].close()
        count = len(hub.sockets)
        await until(lambda: len(hub.sockets) > count and plugin._watcher.watching)

        print("\n== Other channels, on any page ==")
        page.keys["1"] = Slot(
            plugin_id="page", action_id="x",
            long_press=Slot(plugin_id="twitch", action_id="mention",
                            settings={"channel": "https://www.twitch.tv/Friend"}))
        check("a channel on a long press is watched",
              await until(lambda: plugin._watcher.watching == {"labratox", "friend"}),
              str(plugin._watcher.watching))
        plugin.mentions.clear()
        await hub.chat("@LabRaTox", mentions="42", channel="friend")
        await until(lambda: plugin.mentions)
        check("mentions are kept per channel", set(plugin.mentions) == {"friend"},
              str(plugin.mentions))
        banned.add("77")
        page.keys["1"].long_press.settings["channel"] = "other"
        check("a removed channel is unsubscribed",
              await until(lambda: letzte("DELETE", "/eventsub/subscriptions") is not None)
              and letzte("DELETE", "/eventsub/subscriptions")["abfrage"]["id"] == "sub-99")
        check("a closed chat shows on its tile only",
              await until(lambda: "other" in plugin._watcher.errors)
              and plugin.get_label("mention", {"channel": "other"}, tile) == "kein Zugriff"
              and plugin._watcher.watching == {"labratox"} and not messages,
              f"{plugin._watcher.errors} {messages}")
        count = len(PROTOKOLL)
        await asyncio.sleep(0.4)
        check("and is not asked for again at once", len(PROTOKOLL) == count)
        page.keys.clear()
        check("without tiles the connection closes",
              await until(lambda: hub.sockets[-1].state.name == "CLOSED"))

        print("\n== Channel live ==")
        streams = [{"user_login": "friend", "user_name": "Friend", "viewer_count": 1234,
                    "game_name": "Just Chatting"}]
        ANTWORTEN["/streams"] = lambda entry: {"data": [
            s for s in streams if s["user_login"] in entry["query"].get("user_login", [])]}
        check("names and addresses lead to the login",
              [twitchmod.channel_login(x) for x in
               (" @Friend ", "twitch.tv/Friend", "https://m.twitch.tv/friend/videos?x=1",
                "https://www.twitch.tv/popout/friend/chat", "two words", "")]
              == ["friend"] * 4 + ["", ""])
        PROTOKOLL.clear()
        live = ctx_for("channel_live", {"channel": "Friend"})
        off = ctx_for("channel_live", {"channel": "other"}, index=1)
        bad = ctx_for("channel_live", {"channel": "nobody"}, index=2)
        plugin._channels_at = float("-inf")
        for c in (live, off, bad):
            plugin._want_channels("channel_live", c.settings)
        check("the answer arrives", await until(lambda: "friend" in plugin.channels))
        plugin._channels_at = float("-inf")
        for c in (live, off, bad):
            await plugin.on_tick("channel_live", c.settings, c)
        await until(lambda: not plugin._channels_busy)
        check("live, offline and unknown are told apart",
              plugin.channels == {"friend": streams[0], "other": None}
              and set(plugin.channel_errors) == {"nobody"},
              f"{plugin.channels} {plugin.channel_errors}")
        check("one request covers all channels",
              letzte("GET", "/streams")["query"]["user_login"] == ["friend", "other"],
              str(letzte("GET", "/streams")))
        count = len(PROTOKOLL)
        for _ in range(3):
            for c in (live, off, bad):
                await plugin.on_tick("channel_live", c.settings, c)
        await asyncio.sleep(0.1)
        check("ticks do not ask again within a minute", len(PROTOKOLL) == count)
        for c in (live, off, bad):
            for kind in ("key", "dial"):
                c.input_type, c.size = kind, (120, 120) if kind == "key" else (200, 100)
                check(f"{c.settings['channel']} draws as {kind}",
                      plugin.render("channel_live", c.settings, c).size == c.size)
        opened.clear()
        await plugin.on_key_down("channel_live", live.settings, live)
        check("a press opens the channel", opened == ["https://www.twitch.tv/friend"], str(opened))

        print("\n== Followed channels ==")
        followed = [{"user_login": f"c{i}", "user_name": f"C{i}", "viewer_count": i,
                     "game_name": "Chess"} for i in range(1, 4)]
        ANTWORTEN["/streams/followed"] = lambda entry: (
            {"data": followed[2:], "pagination": {}} if entry["abfrage"].get("after")
            else {"data": followed[:2], "pagination": {"cursor": "next"}})
        dial = ctx_for("followed_live", {}, input_type="dial")
        plugin._channels_at = float("-inf")
        await plugin.on_tick("followed_live", {}, dial)
        check("all pages are read", await until(lambda: plugin.followed)
              and [s["user_login"] for s in plugin.followed] == ["c3", "c2", "c1"],
              str(plugin.followed))
        await plugin.on_dial_rotate("followed_live", {}, 1, dial)
        check("turning goes to the next one", plugin._selected(dial)[1]["user_login"] == "c2")
        plugin.followed = [{"user_login": "big", "viewer_count": 999}, *plugin.followed]
        check("and stays on it when the order changes",
              plugin._selected(dial)[1]["user_login"] == "c2")
        opened.clear()
        await plugin.on_dial_push("followed_live", {}, dial)
        key = ctx_for("followed_live", {})
        await plugin.on_key_down("followed_live", {}, key)
        check("the dial opens the channel, the key the overview",
              opened == ["https://www.twitch.tv/c2", twitchmod.FOLLOWING_URL], str(opened))
        for c in (dial, key):
            check(f"draws as {c.input_type}",
                  plugin.render("followed_live", {}, c).size == c.size)

        print("\n== Twitch is down ==")
        FEHLERCODE["/streams/followed"] = 500
        for _ in range(2):
            await plugin.on_tick("followed_live", {}, dial)
            plugin._channels_at = float("-inf")
            await plugin._fetch_channels()
        check("the error is reported once", len(messages) == 1, str(messages))
        check("recent values stay", plugin.followed is not None)
        plugin._channels_ok_at = float("-inf")
        await plugin._fetch_channels()
        check("old ones do not", plugin.followed is None and plugin.channels == {})
        FEHLERCODE.clear()

        print("\n== An expired token is renewed on validation ==")
        ANTWORTEN["/token"] = {"access_token": "fresh", "refresh_token": "r2",
                               "expires_in": 14000, "scope": ["user:read:chat"]}
        FEHLERCODE["/validate"] = 401
        plugin._validated = float("-inf")
        await plugin._validate_if_due()
        saved = json.loads(twitchmod.TOKEN_DATEI.read_text())
        check("token and rights are stored",
              saved["access_token"] == "fresh" and saved["scopes"] == ["user:read:chat"],
              str({k: saved[k] for k in ("access_token", "scopes")}))
        FEHLERCODE.clear()
        PROTOKOLL.clear()
        await plugin._validate_if_due()
        check("and not checked again within the hour", not PROTOKOLL)
    finally:
        twitchmod._oeffne = real_open
        await plugin.teardown()
        await hub.stop()


async def main() -> int:
    port = freier_port()
    server = HTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    apimod.HELIX = f"http://127.0.0.1:{port}/helix"
    apimod.ID_BASIS = f"http://127.0.0.1:{port}/id"

    plugin = twitchmod.TwitchPlugin(manifest, services)
    plugin.api.client_id = "pruef-client"
    twitchmod.EINGEBAUTE_CLIENT_ID = "pruef-client"

    try:
        print("== Anmeldung über Gerätecode ==")
        ANTWORTEN["/device"] = {
            "device_code": "GERAET-1", "user_code": "ABCD-1234",
            "verification_uri": "https://www.twitch.tv/activate",
            "expires_in": 1800, "interval": 5,
        }
        ANTWORTEN["/token"] = {
            "access_token": "zugriff-1", "refresh_token": "erneuern-1",
            "expires_in": 14000,
        }
        ANTWORTEN["/users"] = {"data": [{"id": "42", "login": "labratox",
                                         "display_name": "LabRaTox"}]}

        start = await plugin.gui_command("verbinden", {})
        check("der Code kommt zurück", start["code"] == "ABCD-1234", str(start))
        check("mit der Adresse zum Eintippen",
              start["url"] == "https://www.twitch.tv/activate")
        gefragt = letzte("POST", "/device")
        check("gefragt wird mit der Client-ID",
              gefragt["rumpf"]["client_id"] == "pruef-client", str(gefragt["rumpf"]))
        check("und mit allen Berechtigungen",
              gefragt["rumpf"]["scopes"] == " ".join(apimod.SCOPES),
              gefragt["rumpf"]["scopes"][:60] + " …")
        check("ein Secret wird nirgends mitgeschickt",
              "client_secret" not in (gefragt["rumpf"] or {}))

        # Twitch drückt „noch nicht bestätigt" als 400 mit der Kennung
        # authorization_pending aus. Vorher galt hier *jede* 400 als Warten
        # — eine falsche Client-ID hätte den Dialog bis zum Ablauf des Codes
        # wartend stehen lassen, ohne zu sagen, was los ist.
        ANTWORTEN["/token"] = {"status": 400, "message": "authorization_pending"}
        FEHLERCODE["/token"] = 400
        wartet = await plugin.gui_command("nachfragen", {})
        check("noch nicht bestätigt heißt warten",
              wartet == {"angemeldet": False, "wartet": True}, json.dumps(wartet))

        ANTWORTEN["/token"] = {"status": 400, "message": "invalid client"}
        try:
            await plugin.gui_command("nachfragen", {})
            check("eine echte Ablehnung wird gemeldet", False, "kam ohne Fehler durch")
        except twitchmod.TwitchError as exc:
            check("eine echte Ablehnung wird gemeldet", "invalid client" in str(exc),
                  str(exc)[:70])
        FEHLERCODE.clear()
        ANTWORTEN["/token"] = {
            "access_token": "zugriff-1", "refresh_token": "erneuern-1",
            "expires_in": 14000,
        }

        fertig = await plugin.gui_command("nachfragen", {})
        check("nach dem Eintippen ist man angemeldet", fertig["angemeldet"], str(fertig))
        check("und das Konto steht fest", fertig["konto"] == "LabRaTox", str(fertig))
        check("das Token liegt nur für den Benutzer lesbar",
              oct(twitchmod.TOKEN_DATEI.stat().st_mode)[-3:] == "600",
              oct(twitchmod.TOKEN_DATEI.stat().st_mode)[-3:])
        check("jeder Helix-Aufruf trägt die Client-ID",
              letzte("GET", "/users")["client_id"] == "pruef-client")
        check("und das Token",
              letzte("GET", "/users")["auth"] == "Bearer zugriff-1")

        print("\n== Ein erneuertes Token landet sofort auf der Platte ==")
        # Twitch tauscht beim Erneuern auch das Refresh-Token aus und macht
        # das alte ungültig. Wer das neue nur im Speicher hält, hat auf der
        # Platte eine verbrannte Anmeldung — im Betrieb merkt man nichts,
        # beim nächsten Start kommt „Invalid refresh token". Genau so
        # passiert am 2026-08-24.
        ANTWORTEN["/token"] = {
            "access_token": "zugriff-2", "refresh_token": "erneuern-2",
            "expires_in": 14000,
        }
        plugin.api.erneuere()
        auf_platte = json.loads(twitchmod.TOKEN_DATEI.read_text())
        check("das neue Zugriffstoken steht in der Datei",
              auf_platte["access_token"] == "zugriff-2", auf_platte["access_token"])
        check("und das neue Refresh-Token auch",
              auf_platte["refresh_token"] == "erneuern-2", auf_platte["refresh_token"])
        check("im Speicher steht dasselbe",
              plugin.api.anmeldung.refresh_token == "erneuern-2",
              plugin.api.anmeldung.refresh_token)

        # Scheitert die Anfrage nach dem Konto, ist das alte Refresh-Token
        # trotzdem schon verbraucht.
        ANTWORTEN["/token"] = {
            "access_token": "zugriff-3", "refresh_token": "erneuern-3",
            "expires_in": 14000,
        }
        FEHLERCODE["/users"] = 500
        try:
            plugin.api.erneuere()
        except twitchmod.TwitchError:
            pass
        FEHLERCODE.clear()
        auf_platte = json.loads(twitchmod.TOKEN_DATEI.read_text())
        check("auch wenn die Anfrage danach scheitert",
              auf_platte["refresh_token"] == "erneuern-3", auf_platte["refresh_token"])

        print("\n== Was jede Aktion wirklich schickt ==")
        ANTWORTEN["/search/categories"] = {"data": [{"id": "509658", "name": "Just Chatting"}]}
        ANTWORTEN["/streams"] = {"data": []}
        ANTWORTEN["/channels"] = {"data": [{"title": "Alter Titel", "game_name": "Nix"}]}
        ANTWORTEN["/channels/followers"] = {"total": 1234, "data": []}
        ANTWORTEN["/chat/settings"] = {"data": [{"subscriber_mode": False,
                                                 "slow_mode": False}]}
        ANTWORTEN["/polls"] = {"data": []}
        ANTWORTEN["/predictions"] = {"data": []}
        ANTWORTEN["/clips"] = {"data": [{"id": "clip1",
                                         "edit_url": "https://clips.twitch.tv/clip1/edit"}]}

        faelle = [
            ("title", {"title": "Neuer Titel"}, "PATCH", "/channels"),
            ("category", {"category": "Just Chatting"}, "PATCH", "/channels"),
            ("commercial", {"length": "90", "confirm": False}, "POST", "/channels/commercial"),
            ("marker", {"description": "Highlight"}, "POST", "/streams/markers"),
            ("clip", {}, "POST", "/clips"),
            ("chat", {"message": "Hallo"}, "POST", "/chat/messages"),
            ("chat_mode", {"mode": "subscriber"}, "PATCH", "/chat/settings"),
            ("clear_chat", {"confirm": False}, "DELETE", "/moderation/chat"),
        ]
        for aktion, einstellungen, methode, pfad in faelle:
            PROTOKOLL.clear()
            ctx = ctx_for(aktion, einstellungen)
            await plugin.on_key_down(aktion, einstellungen, ctx)
            treffer = letzte(methode, pfad)
            check(f"{aktion} → {methode} {pfad}", treffer is not None,
                  json.dumps([f"{e['methode']} {e['pfad']}" for e in PROTOKOLL]))

        print("\n== Und mit welchem Inhalt ==")
        PROTOKOLL.clear()
        ctx = ctx_for("title", {"title": "Neuer Titel", "category": "Just Chatting"})
        await plugin.on_key_down("title", ctx.settings, ctx)
        anfrage = letzte("PATCH", "/channels")
        check("der Titel steht im Rumpf",
              anfrage["rumpf"]["title"] == "Neuer Titel", json.dumps(anfrage["rumpf"]))
        check("die Kategorie als Kennung, nicht als Name",
              anfrage["rumpf"]["game_id"] == "509658", json.dumps(anfrage["rumpf"]))
        check("und der Kanal in der Abfrage",
              anfrage["abfrage"]["broadcaster_id"] == "42", json.dumps(anfrage["abfrage"]))

        PROTOKOLL.clear()
        ctx = ctx_for("commercial", {"length": "90", "confirm": False})
        await plugin.on_key_down("commercial", ctx.settings, ctx)
        anfrage = letzte("POST", "/channels/commercial")
        check("die Werbedauer ist eine Zahl, kein Text",
              anfrage["rumpf"]["length"] == 90, json.dumps(anfrage["rumpf"]))

        PROTOKOLL.clear()
        ctx = ctx_for("chat", {"message": "Hallo Welt"})
        await plugin.on_key_down("chat", ctx.settings, ctx)
        anfrage = letzte("POST", "/chat/messages")
        check("die Chatnachricht nennt Absender und Kanal",
              anfrage["rumpf"]["sender_id"] == "42"
              and anfrage["rumpf"]["broadcaster_id"] == "42",
              json.dumps(anfrage["rumpf"]))

        print("\n== Rückfrage, wo es kein Zurück gibt ==")
        PROTOKOLL.clear()
        ctx = ctx_for("commercial", {"length": "60", "confirm": True}, index=3)
        await plugin.on_key_down("commercial", ctx.settings, ctx)
        check("der erste Druck schickt nichts",
              letzte("POST", "/channels/commercial") is None,
              json.dumps([e["pfad"] for e in PROTOKOLL]))
        await plugin.on_key_down("commercial", ctx.settings, ctx)
        check("der zweite löst aus",
              letzte("POST", "/channels/commercial") is not None)

        print("\n== Der Chatmodus schaltet um, statt blind zu setzen ==")
        ANTWORTEN["/chat/settings"] = {"data": [{"subscriber_mode": True,
                                                 "slow_mode": False}]}
        plugin.api.vergiss()
        PROTOKOLL.clear()
        ctx = ctx_for("chat_mode", {"mode": "subscriber"})
        await plugin.on_key_down("chat_mode", ctx.settings, ctx)
        anfrage = letzte("PATCH", "/chat/settings")
        check("ist er an, wird er ausgeschaltet",
              anfrage["rumpf"]["subscriber_mode"] is False, json.dumps(anfrage["rumpf"]))

        plugin.api.vergiss()
        PROTOKOLL.clear()
        ctx = ctx_for("chat_mode", {"mode": "slow", "seconds": 45})
        await plugin.on_key_down("chat_mode", ctx.settings, ctx)
        anfrage = letzte("PATCH", "/chat/settings")
        check("beim Einschalten kommt die Wartezeit mit",
              anfrage["rumpf"] == {"slow_mode": True, "slow_mode_wait_time": 45},
              json.dumps(anfrage["rumpf"]))

        ANTWORTEN["/chat/settings"] = {"data": [{"emote_mode": False}]}
        plugin.api.vergiss()
        plugin.api.chat_einstellungen()
        ANTWORTEN["/chat/settings"] = {"data": [{"emote_mode": True}]}
        PROTOKOLL.clear()
        ctx = ctx_for("chat_mode", {"mode": "emote"})
        await plugin.on_key_down("chat_mode", ctx.settings, ctx)
        anfrage = letzte("PATCH", "/chat/settings")
        check("was ein Moderator inzwischen umgestellt hat, zählt",
              anfrage["rumpf"]["emote_mode"] is False, json.dumps(anfrage["rumpf"]))

        print("\n== Eine zurückgehaltene Nachricht ist ein Fehler ==")
        ANTWORTEN["/chat/messages"] = {"data": [{
            "message_id": "", "is_sent": False,
            "drop_reason": {"code": "msg_duplicate", "message": "Your message is identical"}}]}
        meldungen = []
        echt, plugin.notify_error = plugin.notify_error, meldungen.append
        ctx = ctx_for("chat", {"message": "Hallo Welt"})
        await plugin.on_key_down("chat", ctx.settings, ctx)
        check("der Grund von Twitch steht dabei",
              any("identical" in m for m in meldungen), str(meldungen))
        del ANTWORTEN["/chat/messages"]

        print("\n== Ein Abruf, der scheitert, nimmt die anderen nicht mit ==")
        meldungen.clear()
        plugin._letzter_fehler = ""
        FEHLERCODE.update({"/polls": 403, "/predictions": 403})
        ANTWORTEN["/channels/followers"] = {"total": 4321, "data": []}
        plugin.api.vergiss()
        await plugin._hole_stand()
        check("ohne Umfragen kommen die Follower trotzdem an",
              plugin.follower == 4321, str(plugin.follower))
        check("und fehlende Umfragen sind keine Fehlermeldung", not meldungen, str(meldungen))
        FEHLERCODE.clear()
        plugin.notify_error = echt

        print("\n== Der Tick wartet nicht auf Twitch ==")
        gestartet = []
        echt_async, plugin.run_async = plugin.run_async, lambda coro: (
            gestartet.append(1), coro.close())
        plugin.stand_geholt = -1000.0
        PROTOKOLL.clear()
        await plugin.on_tick("status", {}, ctx_for("status", {}))
        check("aufgefrischt wird im Hintergrund",
              gestartet == [1] and not PROTOKOLL, f"{gestartet} {len(PROTOKOLL)}")
        plugin.run_async = echt_async

        print("\n== Umfrage und Vorhersage kennen ihren Zustand ==")
        plugin.umfrage = None
        PROTOKOLL.clear()
        ctx = ctx_for("poll", {"question": "Weiter?", "choices": "Ja | Nein",
                               "duration": 60})
        await plugin.on_key_down("poll", ctx.settings, ctx)
        anfrage = letzte("POST", "/polls")
        check("ohne laufende Umfrage wird eine gestartet", anfrage is not None)
        check("mit zwei Antworten",
              [c["title"] for c in anfrage["rumpf"]["choices"]] == ["Ja", "Nein"],
              json.dumps(anfrage["rumpf"]))

        plugin.umfrage = {"id": "umfrage-1", "status": "ACTIVE"}
        PROTOKOLL.clear()
        await plugin.on_key_down("poll", ctx.settings, ctx)
        anfrage = letzte("PATCH", "/polls")
        check("läuft eine, wird sie beendet",
              anfrage and anfrage["rumpf"]["status"] == "TERMINATED",
              json.dumps(anfrage["rumpf"] if anfrage else None))

        plugin.vorhersage = {"id": "v1", "status": "ACTIVE",
                             "outcomes": [{"id": "a"}, {"id": "b"}]}
        PROTOKOLL.clear()
        ctx = ctx_for("prediction", {"question": "Schaffe ich das?",
                                     "choices": "Ja | Nein", "winner": 2})
        await plugin.on_key_down("prediction", ctx.settings, ctx)
        anfrage = letzte("PATCH", "/predictions")
        check("eine offene Vorhersage wird gesperrt",
              anfrage and anfrage["rumpf"]["status"] == "LOCKED",
              json.dumps(anfrage["rumpf"] if anfrage else None))

        plugin.vorhersage = {"id": "v1", "status": "LOCKED",
                             "outcomes": [{"id": "a"}, {"id": "b"}]}
        PROTOKOLL.clear()
        await plugin.on_key_down("prediction", ctx.settings, ctx)
        anfrage = letzte("PATCH", "/predictions")
        check("eine gesperrte wird aufgelöst",
              anfrage and anfrage["rumpf"]["status"] == "RESOLVED",
              json.dumps(anfrage["rumpf"] if anfrage else None))
        check("und zwar auf die gewählte Antwort",
              anfrage and anfrage["rumpf"]["winning_outcome_id"] == "b",
              json.dumps(anfrage["rumpf"] if anfrage else None))

        print("\n== Raid: erst hin, dann ab ==")
        ANTWORTEN["/users"] = {"data": [{"id": "99", "login": "freund",
                                         "display_name": "Freund"}]}
        plugin.api.vergiss()
        PROTOKOLL.clear()
        ctx = ctx_for("raid", {"channel": "freund"})
        await plugin.on_key_down("raid", ctx.settings, ctx)
        anfrage = letzte("POST", "/raids")
        check("der erste Druck startet den Raid",
              anfrage and anfrage["abfrage"]["to_broadcaster_id"] == "99",
              json.dumps(anfrage["abfrage"] if anfrage else None))
        check("die Taste zeigt den Countdown",
              plugin.get_state("raid", ctx.settings, ctx) == "laeuft")
        PROTOKOLL.clear()
        await plugin.on_key_down("raid", ctx.settings, ctx)
        check("der zweite bricht ab", letzte("DELETE", "/raids") is not None)
        check("und die Taste ist wieder bereit",
              plugin.get_state("raid", ctx.settings, ctx) == "default")

        print("\n== Was die Kacheln zeigen ==")
        check("große Zahlen werden gekürzt",
              (twitchmod._zahl(999), twitchmod._zahl(1234), twitchmod._zahl(45678),
               twitchmod._zahl(1_200_000)) == ("999", "1,2k", "46k", "1,2M"),
              str((twitchmod._zahl(999), twitchmod._zahl(1234),
                   twitchmod._zahl(45678), twitchmod._zahl(1_200_000))))
        check("Laufzeit unter einer Stunde ohne Stundenanteil",
              twitchmod._dauer(134) == "2:14", twitchmod._dauer(134))
        check("darüber mit", twitchmod._dauer(43387) == "12:03:07",
              twitchmod._dauer(43387))

        plugin.stream = None
        for art in ("key", "dial"):
            bild = plugin.render("status", {}, ctx_for("status", {}, input_type=art))
            check(f"offline zeichnet als {art}",
                  bild.size == ((120, 120) if art == "key" else (200, 100)),
                  str(bild.size))

        plugin.stream = {"viewer_count": 1234, "started_at": "2026-08-23T10:00:00Z"}
        plugin.follower = 5678
        bild = plugin.render("status", {"show": "viewers"}, ctx_for("status", {}))
        check("live zeichnet auch", bild.size == (120, 120))
        check("und der Zustand ist live",
              plugin.get_state("status", {}, ctx_for("status", {})) == "live")

        print("\n== Eine verworfene Anmeldung steht auf der Karte ==")
        ANTWORTEN["/token"] = {"status": 400, "message": "Invalid refresh token"}
        FEHLERCODE["/token"] = 400
        plugin.api.anmeldung.laeuft_ab = 1.0
        plugin.api.vergiss()
        await plugin._hole_stand()
        stand = plugin.get_status()
        check("die Karte sagt, dass neu verbunden werden muss",
              not stand["connected"] and "neu verbinden" in stand["detail"], str(stand))
        PROTOKOLL.clear()
        await plugin._hole_stand()
        check("und es wird nicht weiter gefragt", not PROTOKOLL,
              json.dumps([e["pfad"] for e in PROTOKOLL]))
        FEHLERCODE.clear()

        print("\n== Ohne Anmeldung passiert nichts Schlimmes ==")
        await plugin.gui_command("abmelden", {})
        check("das Token ist weg", not twitchmod.TOKEN_DATEI.exists())
        check("die Kachel sagt es",
              plugin.get_status()["detail"] == "nicht mit Twitch verbunden",
              json.dumps(plugin.get_status()))
        PROTOKOLL.clear()
        await plugin.on_key_down("chat", {"message": "Hallo"}, ctx_for("chat", {}))
        check("und ein Druck schickt nichts", not PROTOKOLL,
              json.dumps([e["pfad"] for e in PROTOKOLL]))
        bild = plugin.render("followers", {}, ctx_for("followers", {}))
        check("gezeichnet wird trotzdem", bild.size == (120, 120))
        FEHLERCODE.clear()
        await check_watching()
    finally:
        await plugin.teardown()
        server.shutdown()

    print()
    if FAILS:
        print(f"FEHLGESCHLAGEN: {len(FAILS)} — {', '.join(FAILS)}")
        return 1
    print("Alle Prüfungen bestanden.")
    return 0


sys.exit(asyncio.run(main()))
