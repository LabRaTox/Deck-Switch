"""The port for network decks can be changed while the app is running.

    cd backend
    d=$(mktemp -d)
    env XDG_CONFIG_HOME=$d XDG_DATA_HOME=$d ../.venv/bin/python tests/network_port_test.py
"""
import _wache  # stops instead of writing to the real config

_wache.sichere_umgebung()

import asyncio
import json
import socket
import sys

from deckswitch.runtime import Runtime
from deckswitch.server import create_app

FAILS = []


def check(name, condition, detail=""):
    print(f"  {'✔' if condition else '✘'} {name}" + (f"  ({detail})" if detail else ""))
    if not condition:
        FAILS.append(name)


def free_port():
    with socket.socket() as sock:
        sock.bind(("0.0.0.0", 0))
        return sock.getsockname()[1]


def listening(port):
    with socket.socket() as sock:
        sock.settimeout(2)
        return sock.connect_ex(("127.0.0.1", port)) == 0


async def put(app, port):
    sent = []
    body = json.dumps({"port": port}).encode()
    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "PUT",
        "scheme": "http", "path": "/api/network/port", "raw_path": b"/api/network/port",
        "query_string": b"", "root_path": "",
        "headers": [(b"host", b"127.0.0.1:8770"), (b"content-type", b"application/json")],
        "client": ("127.0.0.1", 1), "server": ("127.0.0.1", 8770),
    }

    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(message):
        sent.append(message)

    await app(scope, receive, send)
    return sent[0]["status"], sent[1]["body"].decode()


async def main():
    rt = Runtime()
    rt._loop = asyncio.get_running_loop()
    app = create_app(rt, host="127.0.0.1", port=8770)
    first, second, third = free_port(), free_port(), free_port()
    rt.config.app.network_port = first

    print("\n== Without a deck on offer ==")
    status, _ = await put(app, second)
    check("the port is stored", status == 200 and rt.config.app.network_port == second)
    check("nothing listens", not rt.netz.running and not listening(second))
    with socket.socket() as other:
        other.bind(("0.0.0.0", third))
        other.listen()
        status, _ = await put(app, third)
        check("a taken port is refused", status == 409 and rt.config.app.network_port == second)

    print("\n== With a deck on offer ==")
    deck = rt.create_network_deck("Guest", columns=2, rows=1, dials=0)
    rt.netz.set_password(deck.key, "geheim")
    await rt.netz.sync()
    check("listens on the stored port", listening(second))
    status, _ = await put(app, first)
    check("moves to the new port", status == 200 and listening(first))
    check("the old port is closed", not listening(second))
    check("the address has the new port", all(f":{first}/" in u for u in rt.netz.urls(deck.key)))

    print("\n== The port is taken ==")
    with socket.socket() as other:
        other.bind(("0.0.0.0", third))
        other.listen()
        status, body = await put(app, third)
        check("is refused with a reason", status == 409 and str(third) in body, body)
        check("the old one keeps running", listening(first) and rt.config.app.network_port == first)

    print("\n== Limits ==")
    for port in (0, 80, 70000):
        status, _ = await put(app, port)
        check(f"{port} is refused", status == 422)

    status, _ = await put(app, first)
    check("the same port again is fine", status == 200 and listening(first))

    await rt.netz.stop()
    print()
    if FAILS:
        print(f"{len(FAILS)} failed: {', '.join(FAILS)}")
        return 1
    print("all green")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
