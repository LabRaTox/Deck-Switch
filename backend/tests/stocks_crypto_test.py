"""Checks the stocks and crypto plugin against a local stand-in for CoinGecko.

The answers have the shape the real interface sends. No request leaves the
computer.

Usage:

    cd backend
    d=$(mktemp -d); env XDG_CONFIG_HOME=$d XDG_DATA_HOME=$d \\
        ../.venv/bin/python tests/stocks_crypto_test.py
"""
import _wache
_wache.sichere_umgebung()

import asyncio
import json
import pathlib
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
PLUGIN_DIR = pathlib.Path(__file__).resolve().parents[2] / "plugin-sources" / "stocks-crypto"
import _pluginlader  # noqa: E402
_pluginlader.ueberspringe_ohne(PLUGIN_DIR)

from deckswitch.config import Appearance, Slot, default_config  # noqa: E402
from deckswitch.plugins.base import Manifest, Services, SlotContext  # noqa: E402
from deckswitch.services.icons import IconService  # noqa: E402
from deckswitch.services.render import RenderService  # noqa: E402

module = _pluginlader.lade(PLUGIN_DIR)
gecko = _pluginlader.nachbar(module, "coingecko")
quotes = _pluginlader.nachbar(module, "quotes")
MANIFEST = Manifest.model_validate(json.loads((PLUGIN_DIR / "manifest.json").read_text()))
FAILS = []


def check(name, condition, detail=""):
    print(("  ✔ " if condition else "  ✘ ") + name + (f"  ({detail})" if detail else ""))
    if not condition:
        FAILS.append(name)


class Server(BaseHTTPRequestHandler):
    calls, keys, mode = [], [], "ok"

    def log_message(self, *args):
        pass

    def do_GET(self):
        url = urlparse(self.path)
        query = {key: value[0] for key, value in parse_qs(url.query).items()}
        Server.calls.append((url.path, query))
        Server.keys.append(self.headers.get("x-cg-demo-api-key"))
        status = {"http": 503, "limit": 429}.get(Server.mode, 200)
        if Server.mode == "key" and Server.keys[-1]:
            status = 401
        known = {"bitcoin": ("btc", "Bitcoin", 100.0, 10.0), "dogecoin": ("doge", "Dogecoin", 0.05, -2.0),
                 "btc": ("fake", "Copycat", 1.0, 0.0), "fake-bitcoin": ("btc", "Bitcoin Fake", 2.0, 0.0),
                 "odd": ("odd", "Odd", None, None)}
        # "btc" exists as an id, but is too small for the list.
        ids = query["ids"].split(",") if "ids" in query else ["bitcoin", "dogecoin", "fake-bitcoin"]
        body = [{"id": i, "symbol": known[i][0], "name": known[i][1], "current_price": known[i][2],
                 "price_change_percentage_24h": known[i][3], "high_24h": 90.0, "low_24h": 80.0,
                 "sparkline_in_7d": {"price": [float(n) for n in range(168)]}}
                for i in ids if i in known]
        data = b"<html>" if Server.mode == "garbage" else json.dumps(body).encode()
        self.send_response(status)
        self.end_headers()
        self.wfile.write(data)


class FakeRuntime:
    def __init__(self):
        self.redraws, self.messages = 0, []

    def request_redraw(self, ctx=None):
        self.redraws += 1

    def notify(self, level, message, **extra):
        self.messages.append((level, message))


def new_plugin():
    icons = IconService()
    return module.StocksCryptoPlugin(MANIFEST, Services(
        audio=None, icons=icons, render=RenderService(icons), runtime=FakeRuntime(),
        config=default_config(), plugin_dir=PLUGIN_DIR))


def ctx_for(plugin, settings, kind="key", size=None):
    slot = Slot(plugin_id="stocks-crypto", action_id="crypto", settings=settings,
                appearance=Appearance())
    return SlotContext(action_id="crypto", settings=settings, appearance=slot.appearance,
                       input_type=kind, index=0, page_id="p", profile_id="pr",
                       size=size or ((120, 120) if kind == "key" else (200, 100)),
                       services=plugin.services, slot=slot)


def draw(plugin, ctx):
    return plugin.render("crypto", ctx.settings, ctx).convert("RGB")


def has(image, color):
    wanted = tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))
    return wanted in {color for _, color in image.getcolors(1 << 20)}


async def until(condition, seconds=3.0):
    end = time.monotonic() + seconds
    while not condition() and time.monotonic() < end:
        await asyncio.sleep(0.02)
    return condition()


def texts():
    print("== Numbers ==")
    for value, de, en in ((47122.6, "47.123", "47,123"), (1538.73, "1.538,73", "1,538.73"),
                          (1.0, "1,00", "1.00"), (0.0443677, "0,04437", "0.04437"),
                          (0.000002889, "0,000002889", "0.000002889"), (0.0, "0,00", "0.00")):
        got = quotes.price_text(value, "de"), quotes.price_text(value, "en")
        check(str(value), got == (de, en), str(got))
    check("signs", [quotes.change_text(v, "de") for v in (1.5, -2.219, 0.001, -0.001)]
          == ["+1,50 %", "−2,22 %", "0,00 %", "0,00 %"])
    for currency, de, en in (("EUR", "1.538,73 €", "€1,538.73"), ("USD", "1.538,73 $", "$1,538.73"),
                             ("CHF", "1.538,73 CHF", "1,538.73 CHF"), ("SEK", "1.538,73 kr", "1,538.73 kr")):
        got = tuple(quotes.money_text(1538.73, currency, lang) for lang in ("de", "en"))
        check(f"price in {currency}", got == (de, en), str(got))
    limiter = gecko.Limiter(3)
    for now in (0.0, 1.0, 2.0):
        check(f"request at {now:.0f} s is free", limiter.wait_s(now) == 0)
        limiter.used(now)
    check("the fourth one waits for the minute to pass", limiter.wait_s(10.0) == 50.0)


async def plugin_checks():
    print("\n== Fetching ==")
    plugin = new_plugin()
    await plugin.setup()
    a = ctx_for(plugin, {"coin": "BTC", "currency": "EUR"})
    others = [ctx_for(plugin, {"coin": c}) for c in ("bitcoin", "Bitcoin", "doge", "NOPE", "odd")]
    for ctx in (a, *others):
        draw(plugin, ctx)
    entry = plugin._entries["BTC", "EUR"]
    check("a price arrives", await until(lambda: entry.quote))
    await asyncio.sleep(0.3)
    check("six tiles cost one request, plus one for the list", len(Server.calls) == 2,
          str([q for _, q in Server.calls]))
    check("no key is sent without one", Server.keys == [None, None])
    q = entry.quote
    check("symbol, name and id mean the same coin, not the copycat",
          all(plugin._entries[c, "EUR"].quote == q for c in ("bitcoin", "Bitcoin"))
          and q.price == 100.0)
    check("high and low include the price", (q.high, q.low) == (100.0, 80.0))
    check("the course covers 24 hours", q.course[0] == 143.0 and len(q.course) == 25)
    check("unknown and priceless coins are marked",
          all(plugin._entries[c, "EUR"].problem == "unknown" for c in ("NOPE", "odd")))
    check("a rise is green", has(draw(plugin, a), module.GREEN))
    check("a fall is red", has(draw(plugin, others[2]), module.RED))
    written = []
    plugin._text = lambda image, text, *args, **kwargs: written.append(text)
    draw(plugin, a)
    on_key = module.CREDIT in written
    draw(plugin, ctx_for(plugin, a.settings, "dial"))
    check("the credit is on the dial, not on the key", not on_key and module.CREDIT in written)
    check("the key shows the name and the sign", "Bitcoin" in written and "100,00 €" in written,
          str(written))
    del plugin._text
    plugin.on_tick("crypto", a.settings, a)
    await asyncio.sleep(0.2)
    check("nothing is fetched before the time is up", len(Server.calls) == 2)
    chart = draw(plugin, a)
    plugin.on_key_down("crypto", a.settings, a)
    check("a press shows high and low", draw(plugin, a).tobytes() != chart.tobytes())
    plugin.on_key_down("crypto", a.settings, a)
    check("another one the chart again", draw(plugin, a).tobytes() == chart.tobytes())
    check("the other key is unaffected", not others[0].scratch.get("range"))

    for other in plugin._entries.values():
        other.next_at, other.seen = 0.0, time.monotonic() - 60
    plugin._wake.set()
    await asyncio.sleep(0.2)
    check("invisible prices are not fetched", len(Server.calls) == 2)
    draw(plugin, a)
    draw(plugin, ctx_for(plugin, {"coin": "BTC", "currency": "usd"}))
    check("a second currency is a second request",
          await until(lambda: len(Server.calls) == 4) and await until(
              lambda: plugin._entries["BTC", "USD"].quote))
    check("and doubles the pause", entry.next_at - time.monotonic() > module.INTERVAL_S * 1.9)
    plugin._entries["BTC", "USD"].seen = 0.0

    print("\n== Trouble ==")
    q = entry.quote
    for mode in ("http", "limit", "garbage"):
        Server.mode, entry.next_at, before = mode, 0.0, entry.failures
        plugin._watch(("BTC", "EUR"))
        check(f"{mode}: counted, the old price stays",
              await until(lambda: entry.failures == before + 1) and entry.quote is q)
    pause = entry.next_at - time.monotonic()
    check("the pauses get longer", 1100 < pause <= 1200, f"{pause:.0f} s")
    entry.at = time.time() - module.STALE_S - 1
    image = draw(plugin, a)
    check("an old price is gray", not has(image, module.GREEN) and not has(image, module.RED))
    Server.mode = "key"
    plugin.plugin_config["api_key"] = " CG-secret "
    plugin.on_plugin_config_changed(plugin.plugin_config)
    plugin._watch(("BTC", "EUR"))
    check("a rejected key is named", await until(lambda: entry.problem == "key")
          and Server.keys[-1] == "CG-secret")
    Server.mode = "ok"
    plugin.on_plugin_config_changed(plugin.plugin_config)
    plugin._watch(("BTC", "EUR"))
    check("it recovers", await until(lambda: entry.quote is not q) and not entry.problem
          and not entry.stale())

    for settings in ({"coin": "NOPE"}, {"coin": ""}, {"coin": "a&b=1"}, {"coin": None}, {}):
        for kind, size in (("key", (120, 120)), ("key", (72, 72)), ("dial", (200, 100))):
            draw(plugin, ctx_for(plugin, settings, kind, size))
    check("odd settings and sizes draw", True)
    check("no message bothers the user", not plugin.services.runtime.messages)
    calls = len(Server.calls)
    options = plugin.get_dynamic_options("coins", {})
    check("suggestions come from memory", options[0] == {"value": "bitcoin", "label": "Bitcoin (BTC)"}
          and len(Server.calls) == calls)
    await asyncio.wait_for(plugin.teardown(), 5)

    print("\n== Without a list ==")
    Server.mode = "http"
    fresh = new_plugin()
    await fresh.setup()
    calls = len(Server.calls)
    fresh._watch(("BTC", "EUR"))
    await until(lambda: fresh._entries["BTC", "EUR"].failures)
    check("no price is asked for, BTC could be the wrong coin", len(Server.calls) == calls + 1)
    await fresh.teardown()


server = ThreadingHTTPServer(("127.0.0.1", 0), Server)
threading.Thread(target=server.serve_forever, daemon=True).start()
gecko.URL = f"http://127.0.0.1:{server.server_port}"
module.COLLECT_S = 0.05
gecko.PER_MINUTE = 1000
texts()
asyncio.run(plugin_checks())
print(f"\n{len(FAILS)} failed: {FAILS}" if FAILS else "\nAll checks passed.")
sys.exit(1 if FAILS else 0)
