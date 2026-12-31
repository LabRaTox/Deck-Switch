"""A brightness change reaches the device, the config and the window.

    .venv/bin/python backend/tests/brightness_test.py
"""

import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins" / "streamdeck"))

from deckswitch import __main__ as app
from deckswitch import tray
from deckswitch.deck import DeckView
from deckswitch.runtime import Runtime

FAILS = []


def check(name, condition, detail=""):
    print(f"  {'✔' if condition else '✘'} {name}" + (f"  ({detail})" if detail else ""))
    if not condition:
        FAILS.append(name)


async def main():
    from plugin import StreamdeckPlugin

    runtime = Runtime()
    deck = runtime.primary
    deck.settings.brightness = 50
    sent = []
    set_device = mock.Mock()
    events = []
    with mock.patch.object(deck.device, "set_brightness", set_device), \
            mock.patch.object(runtime.bus, "publish", lambda type_, **data: events.append((type_, data))), \
            mock.patch.object(runtime, "save_config", lambda: sent.append(deck.settings.brightness)):

        def expect(name, value):
            check(f"{name}: device", set_device.call_args.args == (value,), str(set_device.call_args))
            check(f"{name}: saved", sent[-1:] == [value], str(sent))
            check(f"{name}: window is told", events[-1:] == [("config_changed", {
                "reason": "brightness", "deck": deck.key, "brightness": value})], str(events[-1:]))

        print("\n== Scrolling over the tray icon ==")
        made = {}

        class FakeTray:
            def __init__(self, **callbacks):
                made.update(callbacks)

            async def start(self):
                return False

        with mock.patch.object(tray, "SystemTray", FakeTray):
            await app._start_tray(runtime, "", asyncio.Event())
        made["on_brightness"](5)
        expect("up", 55)
        deck.settings.brightness = 98
        made["on_brightness"](5)
        expect("stops at 100", 100)
        deck.settings.brightness = 6
        made["on_brightness"](-5)
        expect("stops at 5", 5)

        print("\n== The brightness action ==")
        ctx = SimpleNamespace(services=SimpleNamespace(runtime=DeckView(deck)))
        plugin = StreamdeckPlugin.__new__(StreamdeckPlugin)
        deck.settings.brightness = 50
        plugin._change_brightness(ctx, 10)
        expect("dial", 60)
        plugin._toggle_brightness(ctx)
        expect("key", 30)

    print()
    if FAILS:
        print(f"{len(FAILS)} failed: {', '.join(FAILS)}")
        return 1
    print("all green")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
