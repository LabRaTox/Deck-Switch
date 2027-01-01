"""Prüft das Thunderbird-Plugin gegen einen nachgebauten Connector.

Der Nachbau spricht dasselbe Protokoll wie die Erweiterung und schreibt mit,
welche Befehle ankommen. Was die Erweiterung in Thunderbird daraus macht,
prüft diese Suite nicht.

Aufruf:

    cd backend
    d=$(mktemp -d); env XDG_CONFIG_HOME=$d XDG_DATA_HOME=$d \\
        ../.venv/bin/python tests/thunderbird_test.py
"""
import _wache  # bricht ab, statt in die echte Config zu schreiben
_wache.sichere_umgebung()

import asyncio
import hashlib
import hmac
import json
import pathlib
import re
import socket
import sys
import tempfile
import threading
import time
import zipfile

PLUGIN_DIR = pathlib.Path(__file__).resolve().parents[2] / "plugin-sources" / "thunderbird"
import _pluginlader  # noqa: E402
_pluginlader.ueberspringe_ohne(PLUGIN_DIR)

from websockets.sync.client import connect  # noqa: E402

from deckswitch import texte  # noqa: E402
from deckswitch.config import IconRef, Slot, default_config  # noqa: E402
from deckswitch.plugins.base import Manifest, Services, SlotContext  # noqa: E402
from deckswitch.services.icons import IconService  # noqa: E402
from deckswitch.services.render import RenderService  # noqa: E402

module = _pluginlader.lade(PLUGIN_DIR)
bridge = _pluginlader.nachbar(module, "bridge")
language = ["de"]
texte.verbinde_sprache(lambda: language[0])

FAILS = []
ORIGIN = "moz-extension://01234567-89ab-cdef-0123-456789abcdef"

loop = asyncio.new_event_loop()
threading.Thread(target=loop.run_forever, daemon=True).start()


def check(name, condition, detail=""):
    print(f"  {'✔' if condition else '✘'} {name}" + (f"  ({detail})" if detail != "" else ""))
    if not condition:
        FAILS.append(name)


def wait(coro):
    return asyncio.run_coroutine_threadsafe(coro, loop).result(10)


def until(test, seconds=3.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if test():
            return True
        time.sleep(0.01)
    return bool(test())


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def folder(account, name, use="", unread=0, total=0, **extra):
    return {"id": f"{account}://{name}", "account": account, "name": name, "path": f"/{name}",
            "use": use, "unread": unread, "total": total, **extra}


FOLDERS = [folder("a1", "Projekte", unread=2, total=9), folder("a1", "Inbox", "inbox", 3, 10),
           folder("a1", "Trash", "trash"), folder("a2", "Inbox", "inbox", 1200, 5000),
           folder("a2", "Outbox", "outbox"), folder("a2", "Suche", virtual=True, unread=7)]


class FakeConnector:
    """Meldet sich an wie die Erweiterung und beantwortet Befehle."""

    def __init__(self, port, key, version="1.0.0"):
        self.key = key
        self.log, self.refuse = [], {}
        self.silent = False
        self.socket = connect(f"ws://127.0.0.1:{port}/", origin=ORIGIN)
        nonce = json.loads(self.socket.recv(5))["nonce"]
        self.send(type="hello", nonce="mine", proof=self.sign(f"connector:{nonce}"), version=version)
        self.welcome = json.loads(self.socket.recv(5))
        threading.Thread(target=self.listen, daemon=True).start()

    def sign(self, text):
        return hmac.new(self.key.encode(), text.encode(), hashlib.sha256).hexdigest()

    def send(self, **message):
        self.socket.send(json.dumps(message))

    def listen(self):
        try:
            for text in self.socket:
                message = json.loads(text)
                self.log.append((message["command"], message["args"]))
                if self.silent:
                    continue
                reason = self.refuse.get(message["command"])
                self.send(type="result", id=message["id"], ok=not reason, reason=reason)
        except Exception:  # noqa: BLE001, das Ende der Verbindung beendet den Nachbau
            pass

    def publish(self):
        self.send(type="folders", accounts=[{"id": "a1", "name": "Privat"}, {"id": "a2", "name": "Arbeit"}],
                  folders=FOLDERS)
        self.send(type="tags", tags=[{"key": "k1", "name": "Wichtig", "color": "#FF0000"}])
        self.view()

    def view(self, **values):
        self.send(**{"type": "view", "space": "mail", "folder": "a1://Inbox", "filter": "", "count": 0,
                     "read": False, "flagged": False, "tags": [], **values})


def test_bridge():
    print("\n== Bridge ==")
    port, key, changes = free_port(), "k" * 64, []
    b = bridge.Bridge(port, key, lambda: changes.append(1))
    wait(b.start())
    second = bridge.Bridge(port, key, lambda: None)
    wait(second.start())
    check("a port in use is noticed", second.blocked and not b.blocked)

    def refused(**options):
        try:
            with connect(f"ws://127.0.0.1:{port}/", **options) as c:
                c.recv(2)
            return False
        except Exception:  # noqa: BLE001
            return True

    check("web pages and unknown programs are turned away",
          refused(origin="https://example.invalid") and refused())
    with connect(f"ws://127.0.0.1:{port}/", origin=ORIGIN) as c:
        c.recv(2)
        c.send(json.dumps({"type": "hello", "nonce": "x", "proof": "0" * 64}))
        try:
            answer = c.recv(2)
        except Exception:  # noqa: BLE001
            answer = None
    check("a wrong key gets no answer", answer is None and not b.connected)
    with connect(f"ws://127.0.0.1:{port}/", origin=ORIGIN) as c:
        c.recv(2)
        c.send("[1]")
    check("nonsense does no harm", not b.connected)

    fake = FakeConnector(port, key)
    check("the right key connects", until(lambda: b.connected) and b.version == "1.0.0")
    check("and this side proves itself too", fake.welcome["proof"] == fake.sign("deck:mine"))
    fake.publish()
    check("state arrives", until(lambda: b.state.view.space == "mail") and len(b.state.folders) == 6)
    fake.send(type="folder", folder={**FOLDERS[0], "unread": 5, "future": 1})
    check("one folder changes, unknown fields are ignored",
          until(lambda: b.state.folders["a1://Projekte"].unread == 5))
    fake.send(type="folders")
    fake.view(count=2)
    check("a broken message does not end the connection", until(lambda: b.state.view.count == 2) and b.connected)
    other = connect(f"ws://127.0.0.1:{port}/", origin=ORIGIN)
    nonce = json.loads(other.recv(2))["nonce"]
    other.send(json.dumps({"nonce": "x", "proof": fake.sign(f"connector:{nonce}")}))
    time.sleep(0.2)
    b.call("tab.first")
    check("a second Thunderbird does not push out the first", fake.log == [("tab.first", {})])
    other.close()

    def reason(command):
        try:
            b.call(command)
        except bridge.ThunderbirdError as exc:
            return exc.reason
        return ""

    fake.refuse["message.new"] = "no_message"
    check("a refusal comes back with its reason", reason("message.new") == "no_message")
    fake.silent = True
    results = []
    thread = threading.Thread(target=lambda: results.append(reason("message.reply")))
    thread.start()
    until(lambda: len(fake.log) == 3)
    fake.socket.close()
    thread.join(5)
    check("a lost connection ends waiting commands", results == ["gone"])
    check("and clears the state", until(lambda: not b.connected) and not b.state.folders)
    check("no connection, no command", reason("tab.first") == "gone")
    wait(b.stop())

    print("\n== Connector file ==")
    place = pathlib.Path(tempfile.mkdtemp())
    first = bridge.load_key(place / "deep/key")
    check("the key stays and is private", bridge.load_key(place / "deep/key") == first and len(first) == 64
          and (place / "deep/key").stat().st_mode & 0o777 == 0o600)
    path = bridge.build_connector(PLUGIN_DIR / "connector", place / "c.xpi", 1234, first)
    path = bridge.build_connector(PLUGIN_DIR / "connector", place / "c.xpi", 1234, first)
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        connection = json.loads(archive.read("connection.json"))
    check("complete, with port and key", names == {"manifest.json", "background.js", "icon.png", "connection.json"}
          and connection == {"port": 1234, "key": first})
    check("and private", path.stat().st_mode & 0o777 == 0o600 and len(list(place.glob("*.xpi"))) == 1)
    proc = place / "proc"
    (proc / "12").mkdir(parents=True)
    (proc / "12/comm").write_text("bash\n")
    check("Thunderbird is not running", not bridge.is_running(proc))
    (proc / "13").mkdir()
    (proc / "13/comm").write_text("thunderbird\n")
    (proc / "13/stat").write_text("13 (thunderbird) Z 1 13 13 0\n")
    check("a process that has ended does not count", not bridge.is_running(proc))
    (proc / "13/stat").write_text("13 (thunderbird) S 1 13 13 0\n")
    check("now it is", bridge.is_running(proc))


class Runtime:
    _loop = loop

    def __init__(self):
        self.redraws, self.messages, self.published = 0, [], 0

    def request_redraw(self, ctx=None):
        self.redraws += 1

    def notify(self, level, message, **extra):
        self.messages.append((level, message))

    def publish_plugin_status(self, plugin_id):
        self.published += 1


def make_plugin():
    manifest = Manifest.model_validate(json.loads((PLUGIN_DIR / "manifest.json").read_text("utf-8")))
    icons = IconService(None)
    config = default_config()
    config.plugin_settings["thunderbird"] = {"port": free_port()}
    services = Services(audio=None, icons=icons, render=RenderService(icons), runtime=Runtime(),
                        config=config, plugin_dir=PLUGIN_DIR)
    return module.ThunderbirdPlugin(manifest, services)


def context(plugin, action, settings, kind="key", size=None):
    slot = Slot(plugin_id="thunderbird", action_id=action, settings=settings)
    size = size or {"key": (120, 120), "dial": (200, 100), "infobar": (248, 58)}[kind]
    return SlotContext(action_id=action, settings=settings, appearance=slot.appearance, input_type=kind,
                       index=0, page_id="p", profile_id="x", size=size, services=plugin.services, slot=slot)


CASES = [("folder", {}), ("folder", {"folder": "a2://Inbox"}), ("folder", {"folder": "gone"}),
         ("folder", {"folder": "a1://Projekte", "counter": "total"})] \
    + [("message", {"command": c}) for c in module.COMMANDS] \
    + [("mark", {"what": "read"}), ("mark", {"what": "flagged"}), ("mark", {"what": "tag", "tag": "k1"}),
       ("mark", {"what": "tag"}), ("move", {}), ("move", {"folder": "a1://Projekte", "mode": "copy"})] \
    + [("navigate", {"go": g}) for g in module.STEPS] + [("filter", {"filter": f}) for f in module.FILTERS] \
    + [("space", {"space": s}) for s in module.SPACES] + [("tabs", {"go": g}) for g in module.TABS]


def test_plugin():
    p = make_plugin()
    wait(p.setup())
    runtime = p.services.runtime

    def draw_all():
        broken = []
        for action, settings in CASES:
            for kind, size in (("key", None), ("key", (48, 48)), ("dial", None), ("dial", (120, 60)),
                               ("infobar", None)):
                ctx = context(p, action, settings, kind, size)
                p.on_tick(action, settings, ctx)
                if p.render(action, settings, ctx).size != ctx.size:
                    broken.append((action, settings, kind))
        return broken

    def look(action, ctx=None, **settings):
        return p.look(action, settings, ctx or context(p, action, settings))

    print("\n== Without a connection ==")
    check("every tile can be drawn", not draw_all())
    check("tiles are dimmed", look("message")["dim"] and not p.get_status()["connected"])
    started, running = [], [True]
    bridge.start_program = lambda: started.append(1) or True
    bridge.is_running = lambda: running[0]
    downloads = pathlib.Path(tempfile.mkdtemp())
    p._downloads = lambda: downloads
    ctx = context(p, "message", {})
    p.on_key_down("message", {}, ctx)
    check("the first press puts the connector into the download folder",
          (downloads / bridge.FILE_NAME).is_file() and not started and look("message", ctx)["label"] == "Siehe App"
          and str(downloads) in runtime.messages[-1][1] and runtime.messages[-1][0] == "warning")
    running[0] = False
    p.on_key_down("message", {}, ctx)
    check("and starts Thunderbird if needed", started == [1])

    fake = FakeConnector(p.bridge.port, p.bridge.key)
    fake.publish()
    until(lambda: p.bridge.state.view.space)
    check("status names the accounts", p.get_status() == {"connected": True, "detail": "Privat, Arbeit"}
          and runtime.published == 1)

    def press(action, ctx=None, dial=False, **settings):
        fake.log.clear()
        ctx = ctx or context(p, action, settings, "dial" if dial else "key")
        (p.on_dial_push if dial else p.on_key_down)(action, settings, ctx)
        return fake.log[-1] if fake.log else None

    print("\n== Folders ==")
    check("every tile in every size", not draw_all())
    check("all inboxes together", (look("folder")["count"], look("folder")["label"]) == (1203, "Posteingang"))
    check("an inbox is named after its account", look("folder", folder="a2://Inbox")["label"] == "Arbeit"
          and look("folder", folder="a1://Projekte")["label"] == "Projekte")
    check("count of all messages, or none", look("folder", folder="a1://Inbox", counter="total")["count"] == 10
          and look("folder", counter="none")["count"] == 0)
    known = p.bridge.state.folders
    nested = [folder("a1", "Inbox/Listen", unread=4, total=40), folder("a1", "Inbox/Listen/Alt", unread=1, total=5),
              folder("a1", "Inbox/Trash", "trash", 50, 500), folder("a1", "Inbox/Trash/Weg", unread=7, total=70),
              folder("a1", "Inbox2", unread=100, total=100), folder("a1", "Inbox/Suche", virtual=True, unread=9),
              folder("a3", "Inbox/Fremd", unread=100, total=100)]
    p.bridge.state.folders = {**known, **{f["id"]: module.Folder(**f) for f in nested}}
    check("subfolders count, without trash, searches and other accounts",
          look("folder", folder="a1://Inbox")["count"] == 8
          and look("folder", folder="a1://Inbox", counter="total")["count"] == 55,
          str(look("folder", folder="a1://Inbox")["count"]))
    check("also for all inboxes together", look("folder")["count"] == 1208, str(look("folder")["count"]))
    check("a trash below the inbox still counts for itself",
          look("folder", folder="a1://Inbox/Trash")["count"] == 57)
    check("only the folder itself if wanted", look("folder", folder="a1://Inbox", subfolders=False)["count"] == 3
          and look("folder", subfolders=False)["count"] == 1203)
    p.bridge.state.folders = known
    check("large numbers are shortened", module.unread_text(1203) == "999+")
    check("the open folder has a frame", look("folder", folder="a1://Inbox")["frame"] == module.ACCENT
          and not look("folder", folder="a2://Inbox")["frame"])
    check("a folder that is gone", look("folder", folder="gone")["label"] == "Ordner fehlt")
    check("press opens it", press("folder", folder="a1://Projekte") == ("folder.open", {"folder": "a1://Projekte"}))
    ctx = context(p, "folder", {}, "dial")
    names = []
    for _ in range(3):
        p.on_dial_rotate("folder", {}, 1, ctx)
        names.append(look("folder", ctx)["label"])
    check("turning only chooses", names == ["Privat", "Arbeit", "Posteingang"] and look("folder", ctx)["frame"] == module.ORANGE)
    p.on_dial_rotate("folder", {}, -1, ctx)
    check("press opens the chosen one", press("folder", ctx, dial=True) == ("folder.open", {"folder": "a2://Inbox"}))
    ctx.scratch["browsing"] = ("a2://Inbox", 0.0)
    check("an old choice expires", p.target("folder", {}, ctx) == "unified:inbox")
    check("what turning offers", p._browsable("folder", {"browse": "unread"}) == ["a1://Inbox", "a1://Projekte", "a2://Inbox"]
          and p._browsable("move", {"folder": "a2://Inbox"}) == ["a2://Inbox", "a2://Outbox"]
          and len(p._browsable("folder", {"browse": "all"})) == 5)
    folders, targets = p.get_dynamic_options("folders"), p.get_dynamic_options("targets")
    check("lists for the settings", (len(folders), len(targets)) == (12, 4)
          and folders[6]["label"] == "Privat · Inbox" and p.get_dynamic_options("tags") == [{"value": "k1", "label": "Wichtig"}])

    print("\n== Messages ==")
    check("without a selection the keys are dimmed", look("message", command="reply")["dim"]
          and not look("message", command="new")["dim"])
    fake.view(count=2, read=True, flagged=True, tags=["k1"])
    until(lambda: p.bridge.state.view.count == 2)
    check("two selected: archive yes, reply no", not look("message", command="archive")["dim"]
          and look("message", command="reply")["dim"])
    check("read, star and tag are shown", look("mark", what="read")["label"] == "Gelesen"
          and look("mark", what="flagged")["frame"] == module.YELLOW
          and (look("mark", what="tag", tag="k1")["label"], look("mark", what="tag", tag="k1")["frame"]) == ("Wichtig", "#FF0000"))
    check("marking", press("mark", what="tag", tag="k1") == ("message.mark", {"what": "tag", "tag": "k1"}))
    check("a tag must be chosen first", press("mark", what="tag") is None)
    check("commands", all(press("message", command=c)[0] == f"message.{c}" for c in module.COMMANDS))
    settings = {"command": "delete", "confirm": True}
    ctx = context(p, "message", settings)
    check("with confirmation the first press only asks", press("message", ctx, **settings) is None
          and look("message", ctx, **settings)["label"] == "Sicher?")
    check("the second one deletes", press("message", ctx, **settings) == ("message.delete", {}))
    check("move and copy", press("move", folder="a1://Projekte")[1] == {"folder": "a1://Projekte", "copy": False}
          and press("move", folder="a1://Projekte", mode="copy")[1]["copy"] is True)
    ctx = context(p, "move", {})
    check("no destination, no move", press("move", ctx) is None and look("move", ctx)["label"] == "Ordner wählen")
    settings = {"folder": "a1://Projekte", "confirm": True}
    ctx = context(p, "move", settings, "dial")
    press("move", ctx, dial=True, **settings)
    p.on_dial_rotate("move", settings, 1, ctx)
    check("turning takes back the confirmation", press("move", ctx, dial=True, **settings) is None)
    fake.refuse["message.archive"] = "no_message"
    before = len(runtime.messages)
    ctx = context(p, "message", {"command": "archive"})
    press("message", ctx, command="archive")
    check("a harmless refusal stays on the key", look("message", ctx, command="archive")["label"] == "Nichts gewählt"
          and len(runtime.messages) == before)
    fake.refuse["message.archive"] = "surprise"
    press("message", ctx, command="archive")
    check("a real error reaches the app", look("message", ctx, command="archive")["label"] == "Fehler"
          and len(runtime.messages) == before + 1)

    print("\n== Browsing, filter, spaces, tabs ==")
    check("next unread", press("navigate", go="next_unread") == ("message.step", {"delta": 1, "unread": True})
          and press("navigate", go="previous")[1] == {"delta": -1, "unread": False})
    ctx = context(p, "navigate", {}, "dial")
    fake.log.clear()
    p.on_dial_rotate("navigate", {}, -3, ctx)
    check("the dial goes several at once", fake.log == [("message.step", {"delta": -3, "unread": False})])
    check("press on the dial opens", press("navigate", dial=True)[0] == "message.open"
          and press("navigate", dial=True, press="flagged")[1]["what"] == "flagged"
          and press("navigate", dial=True, press="none") is None)
    check("filter on", press("filter", filter="flagged") == ("filter.set", {"filter": "flagged"}))
    fake.view(filter="flagged")
    until(lambda: p.bridge.state.view.filter)
    check("and off again", look("filter", filter="flagged")["frame"] and press("filter", filter="flagged")[1] == {"filter": ""})
    check("another filter replaces it", press("filter", filter="unread")[1] == {"filter": "unread"})
    ctx = context(p, "filter", {}, "dial")
    fake.log.clear()
    p.on_dial_rotate("filter", {}, 1, ctx)
    check("the dial shows and switches the active one", look("filter", ctx)["label"] == "Mit Stern"
          and fake.log[-1][1] == {"filter": "contact"} and press("filter", ctx, dial=True)[1] == {"filter": ""})
    fake.view(space="calendar", folder="")
    until(lambda: p.bridge.state.view.space == "calendar")
    check("the open space has a frame", look("space", space="calendar")["frame"] and not look("space")["frame"])
    fake.view(space="addressBook", folder="")
    check("the address book too", until(lambda: look("space", space="addressbook")["frame"]))
    check("spaces", press("space", space="tasks") == ("space.open", {"space": "tasks"}))
    check("tabs", [press("tabs", go=g) for g in module.TABS] == [("tab.step", {"delta": 1}), ("tab.step", {"delta": -1}),
                                                                ("tab.first", {}), ("tab.close", {})])

    print("\n== Appearance ==")
    ctx = context(p, "folder", {})
    ctx.appearance.label_text = "Post"
    check("an own label wins", look("folder", ctx)["label"] == "Post")
    p.render("folder", {}, ctx)
    before = runtime.redraws
    for _ in range(3):
        p.on_tick("folder", {}, ctx)
    check("an unchanged tile is not drawn again", runtime.redraws == before)
    ctx.appearance.icon_by_state["default"] = IconRef(kind="none")
    check("no icon is fine", p.render("folder", {}, ctx).size == (120, 120))

    print("\n== Connection lost ==")
    fake.socket.close()
    until(lambda: not p.bridge.connected)
    ctx = context(p, "folder", {})
    running[0] = True
    (downloads / bridge.FILE_NAME).unlink()
    p.on_key_down("folder", {}, ctx)
    check("shortly after, it only waits", look("folder", ctx)["label"] == "Verbindet …" and look("folder", ctx)["count"] == 0)
    p._alone_since -= 60
    known, p._alone_since = p._alone_since, None
    p.on_key_down("folder", {}, ctx)
    check("started by hand, it gets time to connect as well", not (downloads / bridge.FILE_NAME).exists())
    p._alone_since = known
    p.on_key_down("folder", {}, ctx)
    check("later it offers the connector again", (downloads / bridge.FILE_NAME).is_file())
    running[0] = False
    started.clear()
    p.on_key_down("folder", {}, ctx)
    check("if Thunderbird is closed, it starts", started == [1] and look("folder", ctx)["label"] == "Startet …")
    thoth = {"folder": "a1://Projekte"}
    ctx = context(p, "folder", thoth)
    check("the folder keeps its name without a count", (look("folder", ctx, **thoth)["label"], look("folder", ctx, **thoth)["count"])
          == ("Projekte", 0) and len(p.get_dynamic_options("folders")) == 12)
    names = p.data / "folders.json"
    check("also after a restart of the deck", p._load_names()[1]["a1://Projekte"].name == "Projekte"
          and names.stat().st_mode & 0o777 == 0o600)
    p.on_key_down("folder", thoth, ctx)
    back = FakeConnector(p.bridge.port, p.bridge.key)
    until(lambda: p.bridge.connected)
    time.sleep(0.1)
    check("nothing is sent before the folders are known", not back.log)
    back.refuse["folder.open"] = "failed"
    back.publish()
    until(lambda: back.log)
    back.refuse.clear()
    check("after the start the folder opens, on the second try if need be",
          until(lambda: len(back.log) == 2) and back.log[1] == ("folder.open", thoth))
    back.publish()
    time.sleep(0.2)
    check("but only once", len(back.log) == 2)
    back.socket.close()
    until(lambda: not p.bridge.connected)
    later = lambda action, **s: (p._later(action, s, context(p, action, s)) or (0, None))[1]
    check("space and new message too, deleting never", (later("space"), later("message"), later("message", command="delete"),
          later("move")) == ("space.open", "message.new", None, None))
    old = FakeConnector(p.bridge.port, p.bridge.key, version="0.9")
    until(lambda: p.bridge.connected)
    check("an old connector is pointed out", "neueren" in p.get_status()["detail"])
    old.socket.close()
    old_port = p.bridge.port
    p.plugin_config["port"] = free_port()
    p.on_plugin_config_changed(p.plugin_config)
    check("a new port applies at once", until(lambda: p.bridge.port != old_port and p.bridge._server is not None))
    wait(p.teardown())


def test_texts():
    print("\n== Texts ==")
    de, en = (json.loads((PLUGIN_DIR / f"locales/{c}.json").read_text("utf-8")) for c in ("de", "en"))
    check("both languages have the same keys", de.keys() == en.keys())
    fields = lambda t: set(re.findall(r"{(\w+)}", t))
    check("and the same placeholders", all(fields(de[k]) == fields(en[k]) for k in de))
    source = (PLUGIN_DIR / "plugin.py").read_text("utf-8")
    used = set(re.findall(r'["\']((?:note|label|status|message|filter|option)\.[a-z_]+)["\']', source)) - {
        "message.step", "message.open", "message.new", "message.mark", "message.move", "filter.set"}
    groups = {"note": module.QUIET, "command": module.COMMANDS, "space": module.SPACES, "tab": module.TABS,
              "go": module.STEPS, "folder": module.UNIFIED, "filter": module.FILTERS,
              "message": ("timeout", "no_folder", "no_window", "unknown", "failed")}
    used |= {f"{group}.{name}" for group, names in groups.items() for name in names}
    check("every key used in the code exists", used <= de.keys(), str(used - de.keys() or ""))
    check("and none is left over", de.keys() <= used, str(de.keys() - used or ""))
    connector = (PLUGIN_DIR / "connector/background.js").read_text("utf-8")
    reasons = set(re.findall(r'Refusal\("(\w+)"\)', connector))
    check("every refusal of the connector has a text",
          all(f"note.{r}" in de if r in module.QUIET else f"message.{r}" in de for r in reasons), str(reasons))
    commands = set(re.findall(r'async "([\w.]+)"', connector))
    sent = {f"message.{c}" for c in module.COMMANDS} | set(re.findall(r'_run\(ctx, "([\w.]+)"', source)) \
        | {"tab.first", "tab.close"}
    check("the connector knows every command", sent <= commands, str(sent - commands or ""))
    check("no long dash in visible texts", "—" not in json.dumps([de, en], ensure_ascii=False)
          + (PLUGIN_DIR / "manifest.json").read_text("utf-8"))


test_bridge()
test_plugin()
test_texts()
print(f"\n{len(FAILS)} failed" if FAILS else "\nAll good")
sys.exit(1 if FAILS else 0)
