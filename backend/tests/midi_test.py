"""Checks the MIDI plugin.

The logic runs against an imitated port. After that two ports of this test
talk to each other through the real ALSA sequencer, if there is one. Nobody
else gets a message.

Run:

    cd backend
    d=$(mktemp -d); env XDG_CONFIG_HOME=$d XDG_DATA_HOME=$d \\
        ../.venv/bin/python tests/midi_test.py
"""
import _wache
_wache.sichere_umgebung()

import asyncio
import json
import os
import pathlib
import sys
import time
from types import SimpleNamespace

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

PLUGIN_DIR = pathlib.Path(__file__).resolve().parents[2] / "plugin-sources" / "midi"
import _pluginlader  # noqa: E402
_pluginlader.ueberspringe_ohne(PLUGIN_DIR)

from deckswitch.config import Appearance, Slot, default_config  # noqa: E402
from deckswitch.plugins.base import Manifest, Services, SlotContext  # noqa: E402
from deckswitch.services.icons import IconService  # noqa: E402
from deckswitch.services.render import RenderService  # noqa: E402

from _pluginlader import lade, nachbar  # noqa: E402

module = lade(PLUGIN_DIR)
seq = nachbar(module, "sequencer")
notes = nachbar(module, "notes")
Message = seq.Message
FAILS = []


def check(name, condition, detail=""):
    print(("  ✔ " if condition else "  ✘ ") + name + (f"  ({detail})" if detail else ""))
    if not condition:
        FAILS.append(name)


class FakePort:
    """Takes the place of the sequencer and remembers what was sent."""

    def __init__(self):
        self.open, self.sent, self.wanted = True, [], set()
        self.ports = [seq.Port("Synth", 20, 0, True, True), seq.Port("Keys", 21, 0, True, False)]
        self.connected = 1

    def start(self):
        raise seq.MidiError("no_access")

    def stop(self):
        self.open = False

    def scan(self):
        return self.ports

    def present(self, name):
        return not name or any(p.name == name for p in self.ports)

    def listeners(self):
        return self.connected

    def _take(self, kind, device, *values):
        if not self.present(device):
            raise seq.MidiError("gone")
        self.sent.append((kind, device, *values))

    def __getattr__(self, kind):
        if kind not in ("note", "control", "program", "realtime", "sysex"):
            raise AttributeError(kind)
        return lambda device, *values: self._take(kind, device, *values)

    def take(self):
        sent, self.sent = self.sent, []
        return sent


manifest = Manifest.model_validate(json.loads((PLUGIN_DIR / "manifest.json").read_text()))
icons = IconService()
runtime = SimpleNamespace(request_redraw=lambda ctx=None: None, publish_plugin_status=lambda i: None,
                          notify=lambda *a, **k: None)
config = default_config()
services = Services(audio=None, icons=icons, render=RenderService(icons), runtime=runtime,
                    config=config, plugin_dir=PLUGIN_DIR)


def context(action, settings, kind="key"):
    slot = Slot(plugin_id="midi", action_id=action, settings=settings, appearance=Appearance())
    return SlotContext(action_id=action, settings=settings, appearance=slot.appearance,
                       input_type=kind, index=0, page_id="p", profile_id="p",
                       size=(120, 120) if kind == "key" else (200, 100), services=services, slot=slot)


def logic() -> None:
    plugin = module.MidiPlugin(manifest, services)
    port = plugin.midi = FakePort()

    def press(action, settings, ctx=None):
        ctx = ctx or context(action, settings)
        plugin.on_key_down(action, settings, ctx)
        down = port.take()
        plugin.on_key_up(action, settings, ctx)
        return down, port.take(), ctx

    print("== Note names ==")
    for text, number in (("60", 60), ("C4", 60), ("c#4", 61), ("Db4", 61), ("Bb3", 58), ("B3", 59),
                         ("H3", 59), ("A4", 69), ("C-1", 0), ("G9", 127), ("G#9", None),
                         ("128", None), ("X", None), ("", None)):
        check(f"{text!r} is {number}", notes.parse(text) == number, str(notes.parse(text)))
    check("the other way to count", notes.parse("C3", 3) == 60 and notes.name(60, 3) == "C3")
    check("every number has a name that leads back",
          all(notes.parse(notes.name(n, m), m) == n for n in range(128) for m in (3, 4)))

    print("\n== Notes ==")
    settings = {"note": "C4", "channel": 10, "velocity": 90}
    began = time.monotonic()
    down, up, ctx = press("note", settings)
    check("pressing starts, releasing ends it",
          (down, up) == ([("note", "", 9, 60, 90)], [("note", "", 9, 60, 0)]), f"{down} {up}")
    check("never too short to be heard", time.monotonic() - began >= module.SHORTEST_NOTE_S)
    ctx = context("note", settings)
    plugin.on_key_down("note", settings, ctx)
    port.take()
    check("the key shows it", plugin.get_state("note", settings, ctx) == "on")
    plugin.on_key_up("note", {**settings, "note": "D4"}, ctx)
    check("the note that sounds is ended, whatever was set meanwhile",
          port.take() == [("note", "", 9, 60, 0)])
    toggle = {"note": "36", "mode": "toggle", "device": "Synth"}
    first, second = press("note", toggle), press("note", toggle)
    check("toggle: on with one press, off with the next",
          first[:2] == ([("note", "Synth", 0, 36, 100)], []) and second[0] == [("note", "Synth", 0, 36, 0)],
          f"{first[:2]} {second[:2]}")
    down, _, ctx = press("note", {"note": "nonsense"})
    check("an unknown note is named and not sent",
          not down and plugin.get_label("note", {"note": "nonsense"}, ctx) == "Note unbekannt")

    print("\n== Controllers ==")
    switch = {"number": 64}
    sent = [press("control", switch)[0][0][-1] for _ in range(3)]
    check("a key toggles", sent == [127, 0, 127], str(sent))
    down, up, _ = press("control", {"number": 65, "press": "hold", "on": 100, "off": 20})
    check("or holds", (down[0][-1], up[0][-1]) == (100, 20))
    sent = [press("control", {"number": 66, "press": "set", "on": 5})[0][0][-1] for _ in range(2)]
    check("or always sends the same", sent == [5, 5])
    dial = {"number": 7, "initial": 100, "channel": 2}
    ctx = context("control", dial, "dial")
    plugin.on_dial_rotate("control", dial, 3, ctx)
    plugin.on_dial_rotate("control", dial, 50, ctx)
    plugin.on_dial_push("control", dial, ctx)
    sent = port.take()
    check("a dial starts at its value, stops at the end, a push resets",
          [s[-1] for s in sent] == [106, 127, 100] and sent[0][:4] == ("control", "", 1, 7), str(sent))
    relative = {"number": 8, "turn": "relative", "step": 1}
    for delta in (1, -1, -200):
        plugin.on_dial_rotate("control", relative, delta, ctx)
    sent = [s[-1] for s in port.take()]
    check("relative: 1 up, 127 down, within the limits", sent == [1, 127, 64], str(sent))

    print("\n== Feedback ==")
    plugin._received("Synth", Message(seq.CONTROLLER, 1, 7, 40))
    check("a moved fader is taken over", plugin._value(dial) == 40)
    check("also by tiles of that device", plugin._value({**dial, "device": "Synth"}) == 40)
    check("but not by others", plugin._value({**dial, "device": "Keys"}) == 100)
    for _ in range(3):
        plugin.on_dial_rotate("control", dial, 1, ctx)
    port.take()
    plugin._received("Synth", Message(seq.CONTROLLER, 1, 7, 42))
    check("a late echo does not turn the dial back", plugin._value(dial) == 46, str(plugin._value(dial)))
    plugin._received("Synth", Message(seq.CONTROLLER, 1, 7, 45))
    check("a corrected value is taken over at once", plugin._value(dial) == 45)
    plugin._received("Synth", Message(seq.NOTE_ON, 9, 60, 1))
    check("a note from outside lights the key",
          plugin.get_state("note", settings, context("note", settings)) == "on")
    plugin._received("Synth", Message(seq.NOTE_ON, 9, 60, 0))
    check("and ends", plugin.get_state("note", settings, context("note", settings)) == "off")

    print("\n== Programs and transport ==")
    settings = {"program": 5, "bank": "1", "bank_fine": "0"}
    check("bank first, then the program, counted from 1",
          press("program", settings)[0] == [("control", "", 0, 0, 1), ("control", "", 0, 32, 0),
                                            ("program", "", 0, 4)])
    plain = {"program": 5}
    ctx = context("program", plain, "dial")
    plugin.on_dial_rotate("program", plain, 1, ctx)
    plugin.on_dial_rotate("program", plain, -20, ctx)
    sent = port.take()
    check("a dial browses, without a bank", sent == [("program", "", 0, 5), ("program", "", 0, 0)], str(sent))
    both = [press("transport", {})[0][0][-1] for _ in range(2)]
    check("start and stop in turn", both == [seq.START, seq.STOP])
    plugin._received("Synth", Message(seq.START))
    check("started elsewhere, the next press stops", press("transport", {})[0][0][-1] == seq.STOP)
    check("MMC", press("transport", {"command": "mmc_record"})[0]
          == [("sysex", "", bytes.fromhex("f07f7f0606f7"))])

    print("\n== Trouble ==")
    press("note", {"mode": "toggle"})
    check("panic silences every channel", len(press("panic", {})[0]) == 32 and not plugin._own_notes)
    away = {"device": "Gone"}
    down, _, ctx = press("control", away)
    check("a missing device is named", not down and plugin.get_label("control", away, ctx) == "nicht da")
    port.connected = 0
    _, _, ctx = press("control", switch)
    check("nobody listens: the key says so", plugin.get_label("control", switch, ctx) == "nicht verbunden")
    ctx.scratch["message"] = ("nobody", 0.0)
    plugin.on_tick("control", switch, ctx)
    check("for a moment only", plugin.get_label("control", switch, ctx) == "CC 64")
    port.connected = 1
    check("only targets that receive are offered",
          [o["value"] for o in plugin.get_dynamic_options("devices")] == ["", "Synth"])
    plugin.on_tick("control", {"device": "Synth"}, ctx)
    check("a chosen device is listened to", port.wanted == {"Synth"})
    odd = {"number": "x", "channel": None, "on": "", "step": "nan"}
    check("odd settings do no harm", press("control", odd)[0] == [("control", "", 0, 1, 127)])

    print("\n== Drawing ==")
    for action in manifest.actions:
        for kind in action.inputs:
            for settings in ({}, away, {"turn": "relative"}):
                c = context(action.id, settings, kind)
                check(f"{action.id} as {kind} {settings or ''}",
                      plugin.render(action.id, settings, c).size == c.size)
    press("note", {"mode": "toggle", "note": "50"})
    asyncio.run(plugin.teardown())
    check("nothing keeps sounding at the end", port.take() == [("note", "", 0, 50, 0)])
    plugin._tried = float("-inf")
    _, _, ctx = press("note", {})
    check("no access is named", plugin.get_label("note", {}, ctx) == "kein Zugriff"
          and plugin.get_status() == {"connected": False, "detail": "kein Zugriff"})


def until(condition, seconds=5.0) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.01)
    return False


def real() -> None:
    print("\n== The real sequencer ==")
    if not os.access("/dev/snd/seq", os.R_OK | os.W_OK):
        print("  (no ALSA sequencer here, skipped)")
        return
    seq.SCAN_S = 0.1
    before = len(os.listdir("/proc/self/fd"))
    # Names of their own, so that a running DECK//SWITCH stays out of it.
    seq.CLIENT_NAME = own = f"Deck Test {os.getpid()}"
    plugin = module.MidiPlugin(manifest, services)
    asyncio.run(plugin.setup())
    heard = []
    seq.CLIENT_NAME = other = f"Synth Test {os.getpid()}"
    synth = seq.Sequencer(lambda name, message: heard.append(message), lambda: None)
    synth.start()
    target = f"{other}: MIDI"
    check("the other side appears", until(lambda: plugin.midi.present(target)))
    check("we do not list ourselves", not any(own in p.name for p in plugin.midi.ports))
    settings = {"device": target, "number": 7, "channel": 16}
    ctx = context("control", settings)
    plugin.on_tick("control", settings, ctx)
    plugin.on_key_down("control", settings, ctx)
    plugin.on_key_down("transport", {"device": target, "command": "continue"}, ctx)
    plugin.on_key_down("program", {"device": target, "program": 128}, ctx)
    plugin.on_key_down("transport", {"device": target, "command": "mmc_play"}, ctx)
    plugin.on_key_down("note", {"device": target, "note": "127"}, ctx)
    plugin.on_key_up("note", {}, ctx)
    wanted = [Message(seq.CONTROLLER, 15, 7, 127), Message(seq.CONTINUE),
              Message(seq.PROGRAM, 0, 127, 127), Message(seq.NOTE_ON, 0, 127, 100),
              Message(seq.NOTE_ON, 0, 127, 0)]
    check("everything arrives as it was meant", until(lambda: heard == wanted), str(heard))
    check("feedback is connected by itself", until(lambda: synth.listeners() == 1))
    synth.control("", 15, 7, 33)
    check("and arrives", until(lambda: plugin._value(settings) == 33))
    check("nobody is connected to our output", plugin.midi.listeners() == 0)
    synth.wanted = {f"{own}: MIDI"}
    check("until somebody does", until(lambda: plugin.midi.listeners() == 1))
    heard.clear()
    plugin.on_key_down("control", {"number": 9}, context("control", {"number": 9}))
    check("then messages without a target arrive", until(lambda: heard == [Message(seq.CONTROLLER, 0, 9, 127)]))
    synth.stop()
    check("a device that is unplugged is noticed", until(lambda: not plugin.midi.present(target)))
    synth.start()
    check("plugged in again, feedback returns", until(lambda: synth.listeners() == 1))
    synth.stop()
    asyncio.run(plugin.teardown())
    check("everything is closed", len(os.listdir("/proc/self/fd")) == before)


def texts() -> None:
    print("\n== Texts ==")
    found = [json.loads((PLUGIN_DIR / "locales" / f"{lang}.json").read_text()) for lang in ("de", "en")]
    check("the same texts in both languages", set(found[0]) == set(found[1]))
    check("every command has a name and a symbol",
          all(f"transport.{n}" in found[0] and n in module.ICONS for n in (*module.TRANSPORT, "start_stop")))
    check("no long dash in visible texts", "\u2014" not in (PLUGIN_DIR / "manifest.json").read_text()
          + json.dumps(found, ensure_ascii=False))


logic()
real()
texts()
print()
print(f"FAILED: {', '.join(FAILS)}" if FAILS else "All good")
sys.exit(1 if FAILS else 0)
