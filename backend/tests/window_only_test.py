"""The interface opens in its own window only, and a missing window is reported.

    .venv/bin/python backend/tests/window_only_test.py
"""

import asyncio
import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from deckswitch import texte, tray
from deckswitch.runtime import Runtime
from deckswitch.server import create_app

FAILS = []


def check(name, condition, detail=""):
    print(f"  {'✔' if condition else '✘'} {name}" + (f"  ({detail})" if detail else ""))
    if not condition:
        FAILS.append(name)


async def status(app, path):
    sent = []
    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET",
        "scheme": "http", "path": path, "raw_path": path.encode(), "query_string": b"",
        "root_path": "", "headers": [(b"host", b"127.0.0.1:8770")],
        "client": ("127.0.0.1", 1), "server": ("127.0.0.1", 8770),
    }

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        sent.append(message)

    await app(scope, receive, send)
    return sent[0]["status"]


async def main():
    print("\n== No interface in the browser ==")
    app = create_app(Runtime(), host="127.0.0.1", port=8770)
    for path in ("/", "/index.html"):
        check(f"{path} is not there", await status(app, path) == 404)
    check("the API still answers", await status(app, "/api/device") == 200)

    print("\n== Opening the window ==")
    with mock.patch.object(tray.paths, "gui_command", lambda: ["window"]), \
            mock.patch.object(tray.subprocess, "Popen") as popen:
        tray.open_gui()
    check("starts it", popen.call_args.args[0] == ["window"])

    shown = []

    async def notify(title, body, action, on_click):
        shown.append((title, body, action))
        on_click()
        return True

    with mock.patch.object(tray.paths, "gui_command", lambda: None), \
            mock.patch.object(tray.notification, "notify", notify), \
            mock.patch.object(tray.webbrowser, "open") as opened:
        tray.open_gui()
        await asyncio.sleep(0.05)
    check("without a window there is a message", shown and shown[0][0] == texte.t("tray.no_window"))
    check("a click opens the guide", opened.call_args and "setup.md" in opened.call_args.args[0])

    print()
    if FAILS:
        print(f"FAILED ({len(FAILS)}): " + ", ".join(FAILS))
        sys.exit(1)
    print("All good")


asyncio.run(main())
