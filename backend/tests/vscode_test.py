"""Checks the VS Code plugin against a stand-in for the connector.

The stand-in speaks the same protocol as the extension and records which
commands arrive. What the extension does with them inside VS Code is not part
of this suite.

Run:

    cd backend
    d=$(mktemp -d); env XDG_CONFIG_HOME=$d XDG_DATA_HOME=$d \\
        ../.venv/bin/python tests/vscode_test.py
"""
import _wache  # refuses to write to the real configuration
_wache.sichere_umgebung()

import asyncio
import json
import pathlib
import re
import socket
import sys
import tempfile
import threading
import time
import zipfile

PLUGIN_DIR = pathlib.Path(__file__).resolve().parents[2] / "plugin-sources" / "vscode"
import _pluginlader  # noqa: E402
_pluginlader.ueberspringe_ohne(PLUGIN_DIR)

from deckswitch import texte  # noqa: E402
from deckswitch.config import ConfigStore, IconRef, Slot, default_config  # noqa: E402
from deckswitch.plugins.base import Manifest, Services, SlotContext  # noqa: E402
from deckswitch.services import backup  # noqa: E402
from deckswitch.services.icons import IconService  # noqa: E402
from deckswitch.services.render import RenderService  # noqa: E402

module = _pluginlader.lade(PLUGIN_DIR)
bridge = _pluginlader.nachbar(module, "bridge")
texte.verbinde_sprache(lambda: "de")
MANIFEST = json.loads((PLUGIN_DIR / "manifest.json").read_text("utf-8"))
ICONS = pathlib.Path(__file__).resolve().parents[1] / "plugins/iconset-tabler/icons"

FAILS = []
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


class FakeWindow:
    """Connects like a VS Code window and answers commands."""

    def __init__(self, path, name="proj", version="1.0.0", **state):
        self.log, self.refuse, self.values = [], {}, {}
        self.silent = False
        self.socket = socket.socket(socket.AF_UNIX)
        self.socket.connect(str(path))
        self.now = {"focused": True, "name": name, "folders": [f"/tmp/{name}"], "debug": "off",
                    "problems": {"errors": 0, "warnings": 0}, "git": None, "tasks": {}, **state}
        self.send(type="hello", version=version, app="Visual Studio Code")
        self.state()
        threading.Thread(target=self.listen, daemon=True).start()

    def send(self, **message):
        self.socket.sendall(json.dumps(message).encode() + b"\n")

    def state(self, **values):
        self.now.update(values)
        self.send(type="state", **self.now)

    def listen(self):
        try:
            for line in self.socket.makefile():
                message = json.loads(line)
                self.log.append((message["command"], message["args"]))
                if not self.silent:
                    reason = self.refuse.get(message["command"])
                    self.send(type="result", id=message["id"], ok=not reason, reason=reason,
                              value=self.values.get(message["command"]))
        except OSError:
            pass

    def close(self):
        self.socket.shutdown(socket.SHUT_RDWR)
        self.socket.close()


class Runtime:
    _loop = loop

    def __init__(self):
        self.redraws, self.messages, self.published = 0, [], 0

    def request_redraw(self, ctx=None):
        self.redraws += 1

    def notify(self, level, message, **extra):
        self.messages.append(str(message))

    def publish_plugin_status(self, plugin_id):
        self.published += 1


def make_plugin():
    icons = IconService(None)
    services = Services(audio=None, icons=icons, render=RenderService(icons), runtime=Runtime(),
                        config=default_config(), plugin_dir=PLUGIN_DIR)
    return module.VSCodePlugin(Manifest.model_validate(MANIFEST), services)


def context(plugin, action, settings, kind="key", size=None):
    slot = Slot(plugin_id="vscode", action_id=action, settings=settings)
    size = size or {"key": (120, 120), "dial": (200, 100), "infobar": (248, 58)}[kind]
    return SlotContext(action_id=action, settings=settings, appearance=slot.appearance, input_type=kind,
                       index=0, page_id="p", profile_id="x", size=size, services=plugin.services, slot=slot)


CASES = [("command", {"group": g, g: n}) for g, names in module.COMMANDS.items() for n in names] \
    + [("command", {"group": "own", "own": "a.b"}), ("command", {"group": "own"})] \
    + [("debug", {"command": c}) for c in module.DEBUG] + [("git", {"command": c}) for c in module.GIT] \
    + [("dial", {"function": f}) for f in module.DIALS] \
    + [("problems", {}), ("task", {}), ("task", {"task": "npm: dev"}), ("project", {}),
       ("project", {"folder": "/tmp/proj"})]


def test_bridge():
    print("\n== Bridge ==")
    place = pathlib.Path(tempfile.mkdtemp())
    b = bridge.Bridge(place / "deep/socket", lambda: None)
    wait(b.start())
    check("only this user can open the socket", b.socket.stat().st_mode & 0o777 == 0o600
          and b.socket.parent.stat().st_mode & 0o777 == 0o700)
    one = FakeWindow(b.socket, "one")
    check("a window connects", until(lambda: b.window) and b.window.name == "one")
    two = FakeWindow(b.socket, "two", focused=False)
    until(lambda: sum(w.ready for w in b.windows) == 2)
    check("a window in the background does not take over", b.window.name == "one")
    one.state(focused=False)
    two.state(focused=True)
    check("the focus decides", until(lambda: b.window.name == "two"))
    two.state(focused=False)
    time.sleep(0.1)
    check("the last one stays while another program is in front", b.window.name == "two")
    b.call("run", command="x")
    check("commands go there", two.log == [("run", {"command": "x"})] and not one.log)
    two.socket.sendall(b"nonsense\n[1]\n{\"type\":\"state\"}\n")
    two.state(name="still")
    check("a broken message does not end the connection", until(lambda: b.window.name == "still"))
    two.send(type="result", id=999, ok=True)

    def reason(command):
        try:
            b.call(command)
        except bridge.EditorError as exc:
            return exc.reason
        return ""

    two.refuse["task.run"] = "no_task"
    check("a refusal comes back with its reason", reason("task.run") == "no_task")
    two.silent, results = True, []
    thread = threading.Thread(target=lambda: results.append(reason("run")))
    thread.start()
    until(lambda: len(two.log) == 3)
    two.close()
    thread.join(5)
    check("closing a window ends waiting commands", results == ["gone"])
    check("the other one takes over", until(lambda: b.window and b.window.name == "one"))
    wait(b.stop())
    check("nobody left after stopping", until(lambda: not b.windows) and reason("run") == "gone")

    path = bridge.build_connector(PLUGIN_DIR / "connector", place / "c.vsix", b.socket)
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        target = json.loads(archive.read("extension/connection.json"))
    check("the package is complete", names == {
        "[Content_Types].xml", "extension.vsixmanifest", "extension/package.json", "extension/extension.js",
        "extension/icon.png", "extension/connection.json"} and target == {"socket": str(b.socket)})


def test_setup():
    print("\n== Setting up ==")
    p = make_plugin()
    wait(p.setup())
    check("the profile is where the description says", (p.data / "VS-Code.deckswitch-profile.zip").is_file()
          and "deckswitch/vscode/VS-Code.deckswitch-profile.zip" in MANIFEST["description"]["de"])
    installed, started, runtime = [], [], p.services.runtime
    bridge.install_connector = lambda program, package: installed.append(package)
    bridge.start_program = lambda program, *arguments: started.append(arguments)
    bridge.find_program = lambda chosen="": None
    module.SETTLE_S = 0.2
    ctx = context(p, "task", {})
    p.on_key_down("task", {}, ctx)
    check("no VS Code, no mystery", "nicht gefunden" in runtime.messages[-1] and p._pending is None)
    bridge.find_program = lambda chosen="": "/usr/bin/code"
    p.on_key_down("task", {}, ctx)
    check("the first press installs and starts", len(installed) == 1 and started == [()]
          and installed[0].is_file() and p.look("task", {}, ctx)["label"] == "Startet …")
    window = FakeWindow(p.bridge.socket)
    check("then the press is made up for", until(lambda: window.log) and window.log == [("task.run", {"task": "build"})])
    check("status", p.get_status() == {"connected": True, "detail": "proj"})
    window.close()
    until(lambda: not p.bridge.windows)
    p._started = time.monotonic() - 3600
    p.on_key_down("git", {"command": "push"}, context(p, "git", {"command": "push"}))
    check("later it starts without installing again", len(installed) == 1 and len(started) == 2)
    check("and never pushes on its own", p._pending is None)
    p.on_key_down("task", {}, ctx)
    check("while it starts, another press waits", len(started) == 2 and p.look("task", {}, ctx)["label"] == "Verbindet …")
    p._started -= 60
    p.on_key_down("task", {}, ctx)
    check("if nobody comes, the connector is installed again", len(installed) == 2)
    p._pending = None
    old = FakeWindow(p.bridge.socket, version="0.9.0")
    check("an old connector is renewed once", until(lambda: len(installed) == 3) and "neu" in p.get_status()["detail"])
    old.state(name="x")
    time.sleep(0.1)
    check("and only once", len(installed) == 3)
    folder = tempfile.mkdtemp()
    p.on_key_down("project", {"folder": folder}, context(p, "project", {"folder": folder}))
    check("a project opens through the program", started[-1] == (folder,))
    ctx = context(p, "project", {"folder": "/no/such"})
    p.on_key_down("project", {"folder": "/no/such"}, ctx)
    check("a missing folder is said", p.look("project", {"folder": "/no/such"}, ctx)["label"] == "Ordner fehlt")
    wait(p.teardown())


def test_plugin():
    p = make_plugin()
    wait(p.setup())
    runtime = p.services.runtime

    def draw_all():
        broken = []
        for action, settings in CASES:
            for kind, size in (("key", None), ("key", (48, 48)), ("dial", None), ("infobar", None)):
                ctx = context(p, action, settings, kind, size)
                p.on_tick(action, settings, ctx)
                if p.render(action, settings, ctx).size != ctx.size:
                    broken.append((action, settings, kind))
        return broken

    def look(action, ctx=None, **settings):
        return p.look(action, settings, ctx or context(p, action, settings))

    print("\n== Tiles ==")
    check("every tile without a connection", not draw_all() and look("git")["dim"] and not look("project")["dim"])
    window = FakeWindow(p.bridge.socket)
    until(lambda: p.bridge.window)
    check("every tile with a connection", not draw_all())
    check("nothing to report", look("problems")["label"] == "Keine Probleme" and look("git")["dim"])
    window.state(debug="paused", problems={"errors": 2, "warnings": 5}, tasks={"build": "running", "npm: dev": "failed"},
                 git={"branch": "main", "changes": 3, "ahead": 1, "behind": 4})
    until(lambda: p.bridge.window.errors)
    check("every tile with everything", not draw_all())
    check("errors first", (look("problems")["count"], look("problems")["label"]) == (2, "Fehler"))
    check("git", (look("git")["label"], look("git")["count"], look("git", command="push")["count"],
                  look("git", command="pull")["count"]) == ("main", 3, 1, 4))
    check("debugger", look("debug")["label"] == "Weiter" and look("debug")["frame"] == module.ORANGE
          and not look("debug", command="step_over")["dim"])
    check("tasks", look("task")["icon"] == "loader-2" and look("task", task="npm: dev")["icon"] == "circle-x"
          and look("task", task="npm: dev")["label"] == "dev")
    check("the open project has a frame", look("project", folder="/tmp/proj/")["frame"] and not look("project", folder="/tmp")["frame"])
    window.state(debug="off", problems={"errors": 0, "warnings": 5})
    until(lambda: not p.bridge.window.errors)
    check("then warnings, unless not wanted", look("problems")["count"] == 5 and look("problems", count="errors")["count"] == 0)
    check("steps are dimmed without a debugger", look("debug", command="step_over")["dim"]
          and not look("debug", command="breakpoint")["dim"])
    ctx = context(p, "git", {})
    ctx.appearance.label_text = "Repo"
    check("an own label wins", look("git", ctx)["label"] == "Repo")
    ctx.appearance.icon_by_state["default"] = IconRef(kind="none")
    check("no icon is fine", p.render("git", {}, ctx).size == (120, 120))
    before = runtime.redraws
    p.on_tick("git", {}, ctx)
    check("an unchanged tile is not drawn again", runtime.redraws == before)

    print("\n== Input ==")

    def press(action, ctx=None, dial=False, **settings):
        window.log.clear()
        ctx = ctx or context(p, action, settings, "dial" if dial else "key")
        (p.on_dial_push if dial else p.on_key_down)(action, settings, ctx)
        return window.log[-1] if window.log else None

    def turn(action, delta, **settings):
        window.log.clear()
        p.on_dial_rotate(action, settings, delta, context(p, action, settings, "dial"))
        return window.log[-1] if window.log else None

    check("a command from the list", press("command", group="view", view="zen") == ("run", {"command": "workbench.action.toggleZenMode"}))
    check("without settings the first one", press("command")[1]["command"] == "editor.action.commentLine")
    check("an own command with arguments", press("command", group="own", own=" a.b ", arguments='{"x": 1}')
          == ("run", {"command": "a.b", "args": [{"x": 1}]})
          and press("command", group="own", own="a.b", arguments="[1, 2]")[1]["args"] == [1, 2])
    check("broken arguments are said, not sent", press("command", group="own", own="a.b", arguments="{") is None
          and "JSON" in runtime.messages[-1])
    check("no command, nothing sent", press("command", group="own") is None)
    check("start with a configuration", press("debug", launch="App") == ("debug.start", {"name": "App"}))
    for state, command in (("running", "pause"), ("paused", "continue")):
        window.state(debug=state)
        until(lambda: p.bridge.window.debug == state)
        check(f"start key while {state}", press("debug")[1]["command"].endswith(f".{command}"))
    check("the dial steps", turn("debug", 1)[1]["command"].endswith("stepOver")
          and turn("debug", -1)[1]["command"].endswith("stepOut"))
    window.state(debug="off")
    until(lambda: p.bridge.window.debug == "off")
    check("but only while paused", turn("debug", 1) is None)
    check("problems", press("problems")[1] == {"delta": 1} and press("problems", press="previous")[1] == {"delta": -1}
          and press("problems", press="list")[1]["command"].endswith("problems")
          and press("problems", dial=True)[1]["command"].endswith("quickFix") and turn("problems", -2)[1] == {"delta": -2})
    settings = {"command": "push", "confirm": True}
    ctx = context(p, "git", settings)
    check("with confirmation the first press only asks", press("git", ctx, **settings) is None
          and look("git", ctx, **settings)["label"] == "Sicher?" and press("git", ctx, **settings)[1] == {"command": "git.push"})
    check("dial functions", turn("dial", 3, function="line")[1] == {"command": "editor.action.moveLinesDownAction", "times": 3}
          and turn("dial", -1, function="undo")[1] == {"command": "undo", "times": 1}
          and press("dial", dial=True, function="font")[1]["command"].endswith("fontZoomReset"))
    window.refuse["problem.step"] = "no_problem"
    before, ctx = len(runtime.messages), context(p, "problems", {})
    press("problems", ctx)
    check("a harmless refusal stays on the key", look("problems", ctx)["label"] == "Keine Probleme" and len(runtime.messages) == before)
    window.refuse["run"] = "surprise"
    ctx = context(p, "git", {})
    press("git", ctx)
    check("a real error reaches the app", look("git", ctx)["label"] == "Fehler" and len(runtime.messages) == before + 1)

    print("\n== Choices ==")
    window.values = {"list.tasks": ["npm: dev"], "list.launches": ["App"], "list.commands": [["a.b", "Do it"], ["c", ""]]}
    options = lambda source: [(o["value"], o["label"]) for o in wait(p.get_dynamic_options(source))]
    check("tasks", options("tasks") == [("build", "Build"), ("test", "Tests"), ("npm: dev", "npm: dev")])
    check("launches, commands, folders", options("launches") == [("App", "App")]
          and options("commands") == [("a.b", "Do it"), ("c", "c")] and options("folders") == [("/tmp/proj", "proj")])
    check("commands of a group", options("commands:chat")[0] == ("open", "Chat"))
    window.close()
    until(lambda: not p.bridge.windows)
    check("without VS Code the fixed ones stay", len(options("tasks")) == 2 and options("launches") == [])
    wait(p.teardown())


def test_texts():
    print("\n== Texts ==")
    de, en = (json.loads((PLUGIN_DIR / f"locales/{c}.json").read_text("utf-8")) for c in ("de", "en"))
    check("both languages have the same keys", de.keys() == en.keys())
    fields = lambda t: set(re.findall(r"{(\w+)}", t))
    check("and the same placeholders", all(fields(de[k]) == fields(en[k]) for k in de))
    source = (PLUGIN_DIR / "plugin.py").read_text("utf-8")
    used = set(re.findall(r'["\']((?:note|label|status|message)\.[a-z_]+)["\']', source))
    used |= {f"command.{g}.{n}" for g, names in module.COMMANDS.items() for n in names}
    groups = {"git": module.GIT, "dial": module.DIALS, "debug": [*module.DEBUG, "pause", "continue"],
              "task": ("build", "test"), "note": module.QUIET,
              "message": (*module.KNOWN, "failed", "not_installed", "not_set_up")}
    used |= {f"{group}.{name}" for group, names in groups.items() for name in names}
    check("every key used in the code exists", used <= de.keys(), str(used - de.keys() or ""))
    check("and none is left over", de.keys() <= used, str(de.keys() - used or ""))
    connector = (PLUGIN_DIR / "connector/extension.js").read_text("utf-8")
    reasons = set(re.findall(r'Refusal\("(\w+)"', connector)) - {"unknown"}
    check("every refusal of the connector has a text", reasons <= {*module.QUIET, *module.KNOWN}, str(reasons))
    check("no long dash in visible texts", "—" not in json.dumps([de, en, MANIFEST], ensure_ascii=False))
    icons = set(re.findall(r'"icon": "([\w-]+)"', source)) | set(module.DEBUG.values()) \
        | {i for names in module.COMMANDS.values() for _, i in names.values()} \
        | {i for _, i in module.GIT.values()} | {d[3] for d in module.DIALS.values()} \
        | {a["default_icon"] for a in MANIFEST["actions"]}
    missing = [i for i in icons if not (ICONS / f"{i}.svg").is_file()]
    check("every icon exists", not missing, str(missing or ""))

    print("\n== Manifest and profile ==")
    check("a first version has no changelog", MANIFEST["version"] == "1.0.0" and "changelog" not in MANIFEST)
    actions = {a["id"]: {f["key"]: f for f in a["settings_schema"]} for a in MANIFEST["actions"]}
    offered = lambda action, key: {o["value"] for o in actions[action][key]["options"]}
    check("the form offers what the code knows", offered("debug", "command") == set(module.DEBUG)
          and offered("git", "command") == set(module.GIT) and offered("dial", "function") == set(module.DIALS)
          and offered("command", "group") == {*module.COMMANDS, "own"}
          and all(actions["command"][g]["default"] in module.COMMANDS[g] for g in module.COMMANDS))
    store = ConfigStore()
    profile = backup.import_profile((PLUGIN_DIR / "profile/VS-Code.deckswitch-profile.zip").read_bytes(), store)
    slots = [s for page in profile.pages.values() for s in [*page.keys.values(), *page.dials.values()]]
    check("the profile can be imported", len(slots) == 24 and profile.auto_apps == ["Visual Studio Code"])
    check("and uses existing actions", all(s.action_id in actions for s in slots if s.plugin_id == "vscode"))


test_bridge()
test_setup()
test_plugin()
test_texts()
print(f"\n{'All good.' if not FAILS else 'FAILED: ' + ', '.join(FAILS)}")
sys.exit(bool(FAILS))
