"""Checks the color picker plugin: notations, list, portal, clipboard, tiles.

The portal is a stand-in on a private session bus, and ``wl-copy`` is a script
in a throwaway folder. The real pointer and clipboard stay untouched.

Usage:

    cd backend
    d=$(mktemp -d); env XDG_CONFIG_HOME=$d XDG_DATA_HOME=$d \\
        ../.venv/bin/python tests/color_picker_test.py
"""
import _wache
_wache.sichere_umgebung()

import asyncio
import json
import os
import pathlib
import shutil
import sys
import tempfile
from types import SimpleNamespace

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

PLUGIN_DIR = pathlib.Path(__file__).resolve().parents[2] / "plugin-sources" / "color-picker"
import _pluginlader  # noqa: E402
_pluginlader.ueberspringe_ohne(PLUGIN_DIR)

# Restart on a private bus, before anything connects to the real one.
if os.environ.get("COLOR_PICKER_TEST_BUS") != "1":
    if shutil.which("dbus-run-session") is None:
        print("Skipped: dbus-run-session is missing.")
        sys.exit(0)
    os.environ["COLOR_PICKER_TEST_BUS"] = "1"
    # Without service folders the bus cannot start the desktop's own portal.
    config = pathlib.Path(os.environ["XDG_CONFIG_HOME"]) / "test-bus.conf"
    config.write_text("""<busconfig>
  <type>session</type>
  <listen>unix:tmpdir=/tmp</listen>
  <policy context="default">
    <allow send_destination="*" eavesdrop="true"/>
    <allow eavesdrop="true"/>
    <allow own="*"/>
  </policy>
</busconfig>""")
    os.execvp("dbus-run-session", ["dbus-run-session", f"--config-file={config}", "--",
                                   sys.executable, *sys.argv])

from dbus_fast import Message, MessageType, Variant  # noqa: E402
from dbus_fast.aio import MessageBus  # noqa: E402

from deckswitch import paths  # noqa: E402
from deckswitch.config import Appearance, Slot, default_config  # noqa: E402
from deckswitch.plugins.base import Manifest, Services, SlotContext  # noqa: E402
from deckswitch.services.icons import IconService  # noqa: E402
from deckswitch.services.render import RenderService  # noqa: E402

module = _pluginlader.lade(PLUGIN_DIR)
colors = _pluginlader.nachbar(module, "colors")
clipboard = _pluginlader.nachbar(module, "clipboard")

FAILS = []
BASE = pathlib.Path(tempfile.mkdtemp(prefix="color-picker-"))
paths.DATA_DIR = BASE / "data"
MANIFEST = Manifest.model_validate(json.loads((PLUGIN_DIR / "manifest.json").read_text()))
ICONS = IconService()
ICONSET = SimpleNamespace(is_iconset=True, icons_path=pathlib.Path(__file__).resolve().parents[1]
                          / "plugins" / "iconset-tabler" / "icons")
REGISTRY = SimpleNamespace(get={"iconset-tabler": ICONSET,
                                "color-picker": SimpleNamespace(manifest=MANIFEST)}.get)
ICONS.bind_registry(REGISTRY)
#: Filled whenever a tile asks for a symbol that does not exist.
MISSING = []
_placeholder = ICONS.placeholder
ICONS.placeholder = lambda *a, **k: (MISSING.append(a), _placeholder(*a, **k))[1]


def check(name, condition, detail=""):
    print(("  ✔ " if condition else "  ✘ ") + name + (f"  ({detail})" if detail else ""))
    if not condition:
        FAILS.append(name)


class FakeRuntime:
    registry = REGISTRY

    def __init__(self):
        self.redraws = 0
        self.errors = []

    def request_redraw(self, ctx=None):
        self.redraws += 1

    def notify(self, level, message, **extra):
        if level == "error":
            self.errors.append(str(message))


class FakePortal:
    """Answers ``PickColor`` the way the portal does: a handle, then a signal."""

    def __init__(self):
        self.code, self.color, self.calls = 0, [0.0, 0.0, 0.0], 0
        self.gate = asyncio.Event()
        self.gate.set()

    async def start(self):
        self.bus = await MessageBus().connect()
        self.bus.add_message_handler(self.handle)
        await self.bus.request_name("org.freedesktop.portal.Desktop")

    def handle(self, msg):
        if msg.message_type is not MessageType.METHOD_CALL or msg.member != "PickColor":
            return None
        self.calls += 1
        token = msg.body[1]["handle_token"].value
        path = ("/org/freedesktop/portal/desktop/request/"
                f"{msg.sender[1:].replace('.', '_')}/{token}")
        self.task = asyncio.create_task(self.respond(path))
        return Message.new_method_return(msg, "o", [path])

    async def respond(self, path):
        await self.gate.wait()
        result = {"color": Variant("(ddd)", self.color)} if self.code == 0 else {}
        await self.bus.send(Message.new_signal(
            path, "org.freedesktop.portal.Request", "Response", "ua{sv}", [self.code, result]))


def new_plugin():
    services = Services(audio=None, icons=ICONS, render=RenderService(ICONS),
                        runtime=FakeRuntime(), config=default_config(), plugin_dir=PLUGIN_DIR)
    return module.ColorPickerPlugin(MANIFEST, services)


def ctx_for(plugin, action, settings=None, kind="key", index=0):
    slot = Slot(plugin_id="color-picker", action_id=action, settings=settings or {},
                appearance=Appearance())
    return SlotContext(action_id=action, settings=slot.settings, appearance=slot.appearance,
                       input_type=kind, index=index, page_id="p", profile_id="pr",
                       size=(120, 120) if kind == "key" else (200, 100),
                       services=plugin.services, slot=slot)


def draw(plugin, ctx):
    return plugin.render(ctx.action_id, ctx.settings, ctx)


async def press(plugin, ctx):
    hook = plugin.on_key_down if ctx.input_type == "key" else plugin.on_dial_push
    await hook(ctx.action_id, ctx.settings, ctx)
    if plugin._picking is not None:
        await plugin._picking


def notations():
    print("== Notations ==")
    blue = (30, 144, 255)
    for style, expected in {
        "hex": "#1e90ff", "hex_upper": "#1E90FF", "hex_plain": "1e90ff",
        "rgb": "rgb(30, 144, 255)", "rgb_plain": "30, 144, 255",
        "hsl": "hsl(210, 100%, 56%)", "unknown": "#1e90ff",
    }.items():
        check(style, colors.notation(blue, style) == expected, colors.notation(blue, style))
    for action in MANIFEST.actions:
        field = next(f for f in action.settings_schema if f.key == "format")
        for option in field.options:
            label = option["label"] if isinstance(option["label"], str) else option["label"]["de"]
            check(f"{action.id}: example for {option['value']} is right",
                  label.split(" (ohne")[0] == colors.notation(blue, option["value"]))
    check("hue never reads 360", colors.notation((255, 0, 1), "hsl").startswith("hsl(0,"))
    check("portal fractions are rounded and clamped",
          colors.from_portal([1.02, 0.5, -0.01]) == (255, 128, 0))
    check("black on yellow, white on navy",
          colors.is_light((255, 255, 0)) and not colors.is_light((0, 0, 128)))


def history():
    print("\n== Recent colors ==")
    file = BASE / "history" / "recent.json"
    first = colors.History(file)
    first.load()
    check("a missing file is an empty list", len(first) == 0)
    for i in range(12):
        first.add((i, i, i))
    check("ten are kept, newest first", len(first) == 10 and first.get(0) == (11, 11, 11))
    first.add((5, 5, 5))
    check("a known color moves to the front without a double",
          first.get(0) == (5, 5, 5) and first.get(1) == (11, 11, 11) and len(first) == 10)
    second = colors.History(file)
    second.load()
    check("they survive a restart", [second.get(i) for i in range(10)]
          == [first.get(i) for i in range(10)])
    check("no temporary file stays behind", [p.name for p in file.parent.iterdir()] == [file.name])
    for broken in ("{", '{"a": 1}', '["#12345", 7, "#zzzzzz"]'):
        file.write_text(broken)
        third = colors.History(file)
        third.load()
        check(f"broken file {broken} is an empty list", len(third) == 0)


async def picking(portal, copied):
    print("\n== Picking ==")
    plugin = new_plugin()
    await plugin.setup()
    runtime = plugin.services.runtime
    key = ctx_for(plugin, "pick", {"format": "rgb"})
    recent = ctx_for(plugin, "recent", {"place": 2, "format": "hex_upper"}, index=1)
    dial = ctx_for(plugin, "dial", kind="dial")
    for ctx in (key, recent, dial):
        check(f"{ctx.action_id}: draws without any color", draw(plugin, ctx).size == ctx.size)
    await press(plugin, recent)
    check("an empty place copies nothing", not copied.exists() and not runtime.errors)

    portal.color = [30 / 255, 144 / 255, 1.0]
    portal.gate.clear()
    await plugin.on_key_down("pick", key.settings, key)
    await asyncio.sleep(0.2)
    await plugin.on_key_down("pick", key.settings, key)
    await asyncio.sleep(0.1)
    check("the hook returns at once, a second press starts no second pipette",
          plugin.picking and portal.calls == 1)
    check("the key says so", plugin._message("pick", key) == plugin.t("tile_picking"))
    portal.gate.set()
    await plugin._picking
    check("the value is on the clipboard", copied.read_text() == "rgb(30, 144, 255)",
          copied.read_text())
    check("the key shows the color", draw(plugin, key).getpixel((3, 3))[:3] == (30, 144, 255))
    check("and that it was copied", plugin._message("pick", key) == plugin.t("tile_copied"))

    draw(plugin, key)
    key.scratch["flash"] = ("copied", 0.0)
    before = runtime.redraws
    plugin.on_tick("pick", key.settings, key)
    draw(plugin, key)
    plugin.on_tick("pick", key.settings, key)
    check("the tick clears the message once", runtime.redraws == before + 1)

    portal.color = [1.0, 0.0, 0.0]
    await press(plugin, dial)
    check("a dial push picks too", copied.read_text() == "#ff0000")
    await press(plugin, recent)
    check("place 2 copies the color before", copied.read_text() == "#1E90FF")

    await plugin.on_dial_rotate("dial", dial.settings, 5, dial)
    check("turning stops at the end", draw(plugin, dial).getpixel((3, 3))[:3] == (30, 144, 255))
    await plugin.on_touch("dial", dial.settings, 0, 0, dial)
    check("a tap copies the one shown", copied.read_text() == "#1e90ff")
    portal.color = [0.0, 1.0, 0.0]
    await press(plugin, key)
    check("after a new pick the dial is back at the newest",
          draw(plugin, dial).getpixel((3, 3))[:3] == (0, 255, 0))

    check("every symbol was found", not MISSING, str(MISSING))

    print("\n== Canceled and failed ==")
    copied.unlink()
    portal.code = 1
    await press(plugin, key)
    check("canceling copies nothing and is no error",
          not copied.exists() and not runtime.errors and len(plugin.history) == 3)
    check("the key says canceled", plugin._message("pick", key) == plugin.t("tile_canceled"))
    portal.code = 2
    await press(plugin, key)
    check("a failure is reported", len(runtime.errors) == 1, str(runtime.errors))
    portal.code = 0

    os.environ["FAIL_COPY"] = "1"
    await press(plugin, key)
    check("a failed copy is reported, the color is kept",
          len(runtime.errors) == 2 and plugin.history.get(0) == (0, 255, 0))
    del os.environ["FAIL_COPY"]
    path, os.environ["PATH"] = os.environ["PATH"], str(BASE / "nothing")
    await press(plugin, recent)
    os.environ["PATH"] = path
    check("a missing wl-copy is named", "wl-copy" in runtime.errors[-1], runtime.errors[-1])

    portal.gate.clear()
    await plugin.on_key_down("pick", key.settings, key)
    await asyncio.sleep(0.1)
    await asyncio.wait_for(plugin.teardown(), 5)
    check("unloading ends a running pick", not plugin.picking)
    portal.gate.set()

    await portal.bus.release_name("org.freedesktop.portal.Desktop")
    errors = len(runtime.errors)
    await press(plugin, key)
    check("without a portal there is an error", len(runtime.errors) == errors + 1,
          runtime.errors[-1])


async def main():
    tools = BASE / "bin"
    tools.mkdir()
    copied = BASE / "copied.txt"
    script = tools / "wl-copy"
    script.write_text(f'#!/bin/sh\n[ -n "$FAIL_COPY" ] && exit 3\ncat > "{copied}"\n')
    script.chmod(0o755)
    os.environ["PATH"] = f"{tools}:{os.environ['PATH']}"
    os.environ["WAYLAND_DISPLAY"] = "wayland-test"

    notations()
    history()
    portal = FakePortal()
    await portal.start()
    await picking(portal, copied)


try:
    asyncio.run(main())
finally:
    shutil.rmtree(BASE, ignore_errors=True)
print(f"\n{len(FAILS)} failed: {FAILS}" if FAILS else "\nAll checks passed.")
sys.exit(1 if FAILS else 0)
