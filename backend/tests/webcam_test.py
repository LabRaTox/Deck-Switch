"""Checks the webcam plugin against an imitated camera driver.

The plugin makes its real kernel calls. They end in this file instead of a
driver, so no camera on this computer is touched.

Run:

    cd backend
    d=$(mktemp -d); env XDG_CONFIG_HOME=$d XDG_DATA_HOME=$d \\
        ../.venv/bin/python tests/webcam_test.py
"""
import _wache
_wache.sichere_umgebung()

import asyncio
import errno
import json
import os
import pathlib
import struct
import sys
import tempfile
from types import SimpleNamespace

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

PLUGIN_DIR = pathlib.Path(__file__).resolve().parents[2] / "plugin-sources" / "webcam"
import _pluginlader  # noqa: E402
_pluginlader.ueberspringe_ohne(PLUGIN_DIR)

from deckswitch.config import Appearance, Slot, default_config  # noqa: E402
from deckswitch.plugins.base import Manifest, Services, SlotContext  # noqa: E402
from deckswitch.services.icons import IconService  # noqa: E402
from deckswitch.services.render import RenderService  # noqa: E402

from _pluginlader import lade, nachbar  # noqa: E402

module = lade(PLUGIN_DIR)
cam = nachbar(module, "camera")
FAILS = []


def check(name, condition, detail=""):
    print(("  ✔ " if condition else "  ✘ ") + name + (f"  ({detail})" if detail else ""))
    if not condition:
        FAILS.append(name)


class FakeCamera:
    """``controls``: name -> [kind, min, max, step, default, flags, value]."""

    def __init__(self, card, controls, driver="uvcvideo", caps=0x1, menu=(0, 1, 2, 3)):
        self.card, self.controls, self.driver, self.caps, self.menu = card, controls, driver, caps, menu
        self.asleep = 0
        self.gone = False
        self.writes = []
        self.events = []


INT, BOOL, MENU = 1, 2, 3
FAKES: dict[str, FakeCamera] = {}


def fake_ioctl(fd, request, buffer):
    camera = FAKES[os.path.basename(os.readlink(f"/proc/self/fd/{fd}")).split(" ")[0]]
    if camera.gone:
        raise OSError(errno.ENODEV, "gone")
    if request == cam.QUERYCAP:
        struct.pack_into("=16s32s32s3I", buffer, 0, camera.driver.encode(), camera.card.encode(),
                         b"usb-1", 0, 0x80000001, camera.caps)
        return
    if request == cam.DQEVENT:
        if not camera.events:
            raise OSError(errno.ENOENT, "none")
        number, value = camera.events.pop(0)
        struct.pack_into("=I", buffer, 0, cam.EVENT_CTRL)
        struct.pack_into("=i", buffer, 16, value)
        struct.pack_into("=I", buffer, 96, number)
        return
    if camera.asleep:
        camera.asleep -= 1
        raise OSError(errno.EPIPE, "asleep")
    if request == cam.SUBSCRIBE_EVENT:
        return
    number = struct.unpack_from("=I", buffer)[0]
    name = next(n for n, i in cam.CONTROLS.items() if i == number)
    entry = camera.controls.get(name)
    if entry is None:
        raise OSError(errno.EINVAL, "unknown")
    kind, low, high, step, default, flags, value = entry
    if request == cam.QUERYCTRL:
        struct.pack_into("=II32siiiiI", buffer, 0, number, kind, b"x", low, high, step, default, flags)
    elif request == cam.QUERYMENU:
        if struct.unpack_from("=I", buffer, 4)[0] not in camera.menu:
            raise OSError(errno.EINVAL, "no entry")
    elif request == cam.G_CTRL:
        struct.pack_into("=i", buffer, 4, value)
    elif request == cam.S_CTRL:
        wanted = struct.unpack_from("=i", buffer, 4)[0]
        if kind == MENU and wanted not in camera.menu or not low <= wanted <= high:
            raise OSError(errno.EINVAL, "refused")
        auto = camera.controls.get(cam.AUTOMATICS.get(name, ""))
        if auto and (auto[6] != 1 if auto[0] == MENU else auto[6]):
            raise OSError(errno.EACCES, "automatic is on")
        entry[6] = wanted
        camera.writes.append((name, wanted))
    else:
        raise AssertionError(hex(request))


cam.fcntl = SimpleNamespace(ioctl=fake_ioctl)
cam.WAKE_PAUSE_S = 0.0
root = pathlib.Path(tempfile.mkdtemp())
cam.SYS, cam.DEV = root / "sys", root / "dev"
cam.SYS.mkdir()
(cam.DEV / "v4l" / "by-id").mkdir(parents=True)


def plug(node, camera, serial=""):
    FAKES[node] = camera
    (cam.SYS / node).touch()
    (cam.DEV / node).touch()
    if serial:
        (cam.DEV / "v4l" / "by-id" / f"usb-{serial}-video-index0").symlink_to(cam.DEV / node)


def unplug(node, serial=""):
    FAKES[node].gone = True
    (cam.SYS / node).unlink()
    (cam.DEV / node).unlink()
    if serial:
        (cam.DEV / "v4l" / "by-id" / f"usb-{serial}-video-index0").unlink()


manifest = Manifest.model_validate(json.loads((PLUGIN_DIR / "manifest.json").read_text()))
icons = IconService()
errors = []
runtime = SimpleNamespace(request_redraw=lambda ctx=None: None, publish_plugin_status=lambda i: None,
                          notify=lambda level, text, **k: errors.append(text))
services = Services(audio=None, icons=icons, render=RenderService(icons), runtime=runtime,
                    config=default_config(), plugin_dir=PLUGIN_DIR)


def context(action, settings, kind="key"):
    slot = Slot(plugin_id="webcam", action_id=action, settings=settings, appearance=Appearance())
    return SlotContext(action_id=action, settings=settings, appearance=slot.appearance,
                       input_type=kind, index=0, page_id="p", profile_id="p",
                       size=(120, 120) if kind == "key" else (200, 100), services=services, slot=slot)


def fixed_focus():
    """Like a camera without focus and manual exposure, with odd flags."""
    return FakeCamera("Brand Cam: Brand Cam", {
        "zoom": [INT, 1, 31, 1, 5, 0, 1], "contrast": [INT, 0, 10, 1, 3, 1, 5],
        "white_balance": [INT, 2800, 12500, 100, 5000, 0x10, 5000],
        "white_balance_auto": [BOOL, 0, 1, 1, 1, 1, 1],
        "exposure": [INT, 1, 2500, 1, 156, 0x10, 156], "exposure_auto": [MENU, 0, 3, 1, 0, 0, 0],
    }, menu=(0, 2))


def full():
    return FakeCamera("Other Cam", {
        "focus": [INT, 0, 250, 5, 0, 0x10, 40], "focus_auto": [BOOL, 0, 1, 1, 1, 0, 1],
        "exposure": [INT, 3, 2047, 1, 250, 0x10, 300], "exposure_auto": [MENU, 0, 3, 1, 3, 0, 3],
        "brightness": [INT, -64, 64, 1, 0, 0, 0],
    }, menu=(1, 3))


def main() -> int:
    plug("video0", fixed_focus(), "Brand_1")
    plug("video1", FakeCamera("Brand Cam", {}, caps=0x00A00000), "")
    plug("video2", FakeCamera("Virtual", {}, driver="v4l2 loopback"))
    plug("video10", full(), "Other_2")
    plugin = module.WebcamPlugin(manifest, services)
    first, other = FAKES["video0"], FAKES["video10"]
    first.asleep = 4

    print("== Finding cameras ==")
    options = plugin.get_dynamic_options("cameras", {})
    check("real cameras only, with short names",
          [o["label"] for o in options] == ["Erste gefundene", "Brand Cam", "Other Cam"], str(options))
    check("a stable id", options[1]["value"] == "usb-Brand_1")
    names = [o["value"] for o in plugin.get_dynamic_options("controls", {})]
    check("a sleeping camera is woken, controls marked disabled are kept",
          names == ["zoom", "contrast", "white_balance"], str(names))
    check("no automatic without a manual mode",
          [o["value"] for o in plugin.get_dynamic_options("automatics", {})] == ["white_balance"])
    there = {"camera": "usb-Other_2"}
    check("another camera has others",
          [o["value"] for o in plugin.get_dynamic_options("automatics", there)] == ["focus", "exposure"])

    print("\n== Changing values ==")
    zoom = {"control": "zoom", "step": 10}
    dial = context("adjust", zoom, "dial")
    plugin.on_dial_rotate("adjust", zoom, 2, dial)
    check("turning changes the value", first.controls["zoom"][6] == 7, str(first.writes))
    plugin.on_dial_rotate("adjust", zoom, 90, dial)
    check("up to the limit", first.controls["zoom"][6] == 31)
    plugin.on_dial_push("adjust", zoom, dial)
    check("a push goes back to the default", first.controls["zoom"][6] == 5)
    contrast = {"control": "contrast", "step": 1}
    plugin.on_key_down("adjust", contrast, context("adjust", contrast))
    check("at least one step of the camera", first.controls["contrast"][6] == 6)
    plugin.on_key_down("adjust", {**contrast, "press": "down"}, context("adjust", contrast))
    check("and down again", first.controls["contrast"][6] == 5)
    fixed = {"control": "zoom", "press": "set", "value": 100}
    plugin.on_key_down("adjust", fixed, context("adjust", fixed))
    check("a fixed value", first.controls["zoom"][6] == 31)
    plugin.on_key_down("adjust", {**fixed, "value": 0}, context("adjust", fixed))
    check("zero is a value too", first.controls["zoom"][6] == 1)

    print("\n== Automatics ==")
    focus = {**there, "control": "focus", "step": 2}
    dial = context("adjust", focus, "dial")
    plugin.on_dial_rotate("adjust", focus, 1, dial)
    check("turning switches the automatic off first",
          other.writes == [("focus_auto", 0), ("focus", 45)], str(other.writes))
    plugin.on_dial_push("adjust", focus, dial)
    check("a push switches it on again", other.controls["focus_auto"][6] == 1)
    exposure = {**there, "control": "exposure"}
    key = context("automatic", exposure)
    check("automatic exposure is on", plugin.get_state("automatic", exposure, key) == "on")
    plugin.on_key_down("automatic", exposure, key)
    check("off means manual", other.controls["exposure_auto"][6] == 1
          and plugin.get_state("automatic", exposure, key) == "off")
    plugin.on_key_down("automatic", exposure, key)
    check("on means the camera's own mode", other.controls["exposure_auto"][6] == 3)
    missing = {"control": "focus"}
    key = context("adjust", missing)
    plugin.on_key_down("adjust", missing, key)
    check("a control that is missing is named", plugin._current_note(key) == "nicht vorhanden")

    print("\n== Changes from other programs ==")
    first.events = [(cam.CONTROLS["zoom"], 20)]
    writes = len(first.writes)
    tile = context("adjust", zoom)
    plugin.on_tick("adjust", zoom, tile)
    check("they show up without asking the camera",
          plugin._shown(zoom).controls["zoom"].value == 20 and len(first.writes) == writes)

    print("\n== Presets ==")
    preset = {"name": " Abend "}
    key = context("preset", preset)
    first.controls["zoom"][6] = 20
    check("empty at first", plugin.get_state("preset", preset, key) == "empty")
    plugin.on_key_down("preset", preset, key)
    check("the first press saves", plugin.get_state("preset", preset, key) == "saved"
          and plugin.get_label("preset", preset, key) == "gespeichert")
    balance = {"control": "white_balance", "press": "set", "value": 0}
    plugin.on_key_down("adjust", balance, context("adjust", balance))
    plugin.on_dial_push("adjust", zoom, context("adjust", zoom, "dial"))
    plugin.on_key_down("preset", preset, key)
    check("the next one restores everything",
          first.controls["zoom"][6] == 20 and first.controls["white_balance_auto"][6] == 1
          and plugin.get_label("preset", preset, key) == "eingestellt", str(first.writes))
    plugin.on_key_down("adjust", balance, context("adjust", balance))
    plugin.on_key_down("preset", {**preset, "press": "save"}, key)
    plugin._shown({}).set_automatic("white_balance", True)
    plugin.on_key_down("preset", preset, key)
    check("saving overwrites, manual values return after their automatic",
          first.controls["white_balance_auto"][6] == 0 and first.controls["white_balance"][6] == 2800)
    check("they survive a restart, one list per camera",
          module.WebcamPlugin(manifest, services)._presets == plugin._presets
          and set(plugin._presets) == {"usb-Brand_1"} and "Abend" in plugin._presets["usb-Brand_1"])

    print("\n== Drawing ==")
    for action, settings in (("adjust", zoom), ("adjust", balance), ("adjust", missing),
                             ("automatic", {"control": "white_balance"}), ("preset", preset)):
        for kind in ("key", "dial") if action == "adjust" else ("key",):
            c = context(action, settings, kind)
            check(f"{action} {settings.get('control', '')} as {kind}",
                  plugin.render(action, settings, c).size == c.size)

    print("\n== Unplugging ==")
    unplug("video0", "Brand_1")
    wanted = {**zoom, "camera": "usb-Brand_1"}
    c = context("adjust", wanted)
    plugin.on_tick("adjust", wanted, c)
    check("the tile says so", plugin._why(wanted) == "keine Kamera" and plugin._shown(wanted) is None)
    plugin.on_key_down("adjust", wanted, c)
    check("a press does no harm", plugin._current_note(c) == "keine Kamera" and not errors, str(errors))
    plug("video5", fixed_focus(), "Brand_1")
    plugin._searched = float("-inf")
    plugin.on_tick("adjust", wanted, c)
    check("plugged in elsewhere it is found again", plugin._shown(wanted) is not None)
    plugin._used = {k: -1e6 for k in plugin._used}
    plugin._close_unused()
    check("without a visible tile the camera is closed", not plugin._open)
    plugin.on_tick("adjust", wanted, c)
    asyncio.run(plugin.teardown())
    left = [os.readlink(f"/proc/self/fd/{fd}") for fd in os.listdir("/proc/self/fd")
            if os.path.lexists(f"/proc/self/fd/{fd}")]
    check("nothing stays open", not [p for p in left if str(root) in p], str(left))

    print("\n== Texts ==")
    texts = [json.loads((PLUGIN_DIR / "locales" / f"{lang}.json").read_text()) for lang in ("de", "en")]
    check("the same texts in both languages", set(texts[0]) == set(texts[1]))
    check("every control has a name", all(f"control.{n}" in texts[0] for n in cam.ADJUSTABLE)
          and all(f"auto.{n}" in texts[0] for n in cam.AUTOMATICS))
    check("no long dash in visible texts", "\u2014" not in (PLUGIN_DIR / "manifest.json").read_text()
          + json.dumps(texts, ensure_ascii=False))

    print()
    print(f"FAILED: {', '.join(FAILS)}" if FAILS else "All good")
    return 1 if FAILS else 0


sys.exit(main())
