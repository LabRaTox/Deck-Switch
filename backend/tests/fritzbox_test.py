"""Prüft das FRITZ!Box-Plugin gegen eine nachgebaute Box.

Die Box ist ein kleiner HTTP-Server mit Digest-Anmeldung, der dieselben
Aktionen kennt wie das Original und mitschreibt, was bei ihm ankommt. So
lassen sich auch die Befehle prüfen, die an einer echten Box das Internet
trennen würden.

Aufruf:

    cd backend
    d=$(mktemp -d); env XDG_CONFIG_HOME=$d XDG_DATA_HOME=$d \\
        ../.venv/bin/python tests/fritzbox_test.py
"""
import _wache  # bricht ab, statt in die echte Config zu schreiben
_wache.sichere_umgebung()

import asyncio
import hashlib
import json
import pathlib
import re
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from xml.sax.saxutils import escape

PLUGIN_DIR = pathlib.Path(__file__).resolve().parents[2] / "plugin-sources" / "fritzbox"
import _pluginlader  # noqa: E402
_pluginlader.ueberspringe_ohne(PLUGIN_DIR)

from deckswitch import texte  # noqa: E402
from deckswitch.config import Slot, default_config  # noqa: E402
from deckswitch.plugins.base import Manifest, Services, SlotContext  # noqa: E402
from deckswitch.services.icons import IconService  # noqa: E402
from deckswitch.services.render import RenderService  # noqa: E402

module = _pluginlader.lade(PLUGIN_DIR)
client = _pluginlader.nachbar(module, "client")
topics = _pluginlader.nachbar(module, "topics")
drawing = _pluginlader.nachbar(module, "drawing")
language = ["de"]
texte.verbinde_sprache(lambda: language[0])

FAILS = []
GIB = 1024**3


def check(name, condition, detail=""):
    print(f"  {'✔' if condition else '✘'} {name}" + (f"  ({detail})" if detail != "" else ""))
    if not condition:
        FAILS.append(name)


def md5(text):
    return hashlib.md5(text.encode()).hexdigest()


class FakeBox:
    """Benutzer „deck“, Passwort „geh&eim"ü“. ``faults`` erzwingt Fehler je Aktion."""

    USER, PASSWORD = "deck", 'geh&eim"ü'

    def __init__(self):
        self.nonce, self.count = "first", 0
        self.log, self.logins, self.anonymous = [], 0, 0
        self.faults, self.http_faults = {}, {}
        self.upnp = True
        self.dsl = False
        self.online = True
        self.wlan = {1: True, 2: True, 3: False}
        self.tam, self.new_messages = True, 2
        self.plug = "OFF"
        self.calls = [("9", "2", "Anna", "030123", 1), ("8", "1", "Bert", "030124", 2),
                      ("7", "2", "", "", 26), ("6", "2", "Alt", "030125", 24 * 20)]
        box = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                box.get(self)

            def do_POST(self):
                box.post(self)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def client(self, user=USER, password=PASSWORD):
        return client.Box("127.0.0.1", user, password, https=True, port=self.port,
                          web_port=self.port)

    @staticmethod
    def send(handler, status, body=b"", **headers):
        body = body.encode() if isinstance(body, str) else body
        handler.send_response(status)
        for key, value in headers.items():
            handler.send_header(key.replace("_", "-"), value)
        handler.send_header("Content-Length", str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)

    def authorized(self, handler, method):
        header = handler.headers.get("Authorization", "")
        fields = {k: a or b for k, a, b in re.findall(r'(\w+)=(?:"((?:[^"\\]|\\.)*)"|([^\s,]+))', header)}
        if not header:
            self.anonymous += 1
        else:
            self.logins += 1
        if fields.get("nonce") == self.nonce:
            ha1 = md5(f"{self.USER}:HTTPS Access:{self.PASSWORD}")
            ha2 = md5(f"{method}:{handler.path}")
            wanted = md5(f"{ha1}:{self.nonce}:{fields['nc']}:{fields['cnonce']}:auth:{ha2}")
            if fields["response"] == wanted and int(fields["nc"], 16) > self.count:
                self.count = int(fields["nc"], 16)
                return True
        self.send(handler, 401, "", WWW_Authenticate=f'Digest realm="HTTPS Access", nonce="{self.nonce}", '
                                                     'algorithm=MD5, qop="auth"')
        return False

    def post(self, handler):
        body = handler.rfile.read(int(handler.headers["Content-Length"])).decode()
        if handler.path == "/nas/api/data.lua":
            ok = "sid=0123456789abcdef&" in body
            return self.send(handler, 200, json.dumps({"free": 3 * GIB, "total": 4 * GIB})) if ok \
                else self.send(handler, 303)
        action = handler.headers["SoapAction"].rsplit("#", 1)[1]
        arguments = dict(re.findall(r"<New([^>]+)>([^<]*)</New", body))
        anonymous = handler.path.startswith("/igdupnp/") or action == "GetSecurityPort"
        if not anonymous and not self.authorized(handler, "POST"):
            return None
        name = handler.path.rsplit("/", 1)[1]
        self.log.append((name, action, arguments))
        code = self.faults.get(action)
        answer = None if code else self.answer(name, action, arguments)
        if handler.path.startswith("/igdupnp/") and not self.upnp:
            answer, code = None, "401"
        if isinstance(answer, str):
            answer, code = None, answer
        if answer is None:
            return self.send(handler, 500, '<s:Envelope xmlns:s="x"><s:Body><s:Fault><detail><UPnPError '
                             f'xmlns="y"><errorCode>{code or 401}</errorCode><errorDescription>Nope'
                             '</errorDescription></UPnPError></detail></s:Fault></s:Body></s:Envelope>')
        content = "".join(f"<New{k}>{escape(str(v))}</New{k}>" for k, v in answer.items())
        return self.send(handler, 200, f'<s:Envelope xmlns:s="x"><s:Body><u:{action}Response xmlns:u="y">'
                         f"{content}</u:{action}Response></s:Body></s:Envelope>")

    def answer(self, name, action, a):
        if name in ("WANIPConn1", "wanipconnection1", "wanpppconn1"):
            info = {"ConnectionStatus": "Connected" if self.online else "Disconnected",
                    "Uptime": 93784, "ExternalIPAddress": "192.0.2.17"}
            return {"GetStatusInfo": info, "GetInfo": info, "ForceTermination": {},
                    "GetExternalIPAddress": info,
                    "X_AVM_DE_GetExternalIPv6Address": {"ExternalIPv6Address": "2001:db8:1a2b:3c4d:5e6f:7a8b:9c0d:1e2f"}}.get(action)
        if name in ("WANCommonIFC1", "wancommonifconfig1"):
            return {"GetAddonInfos": {"ByteReceiveRate": 1_550_000, "ByteSendRate": 25_000,
                                      "X_AVM_DE_Layer1DownstreamMaxBitRate64": 1_150_000_000,
                                      "X_AVM_DE_Layer1UpstreamMaxBitRate64": 56_710_000},
                    "GetCommonLinkProperties": {"Layer1DownstreamMaxBitRate": 100_000_000,
                                                "Layer1UpstreamMaxBitRate": 40_000_000},
                    "X_AVM-DE_GetOnlineMonitor": {"ds_current_bps": "2000,1,1",
                                                  "us_current_bps": "1000,1,1"}}.get(action)
        if name.startswith("wlanconfig"):
            number = int(name[-1])
            if number not in self.wlan:
                return None
            if action == "SetEnable":
                self.wlan[number] = a["Enable"] == "1"
                return {}
            return {"GetInfo": {"Enable": int(self.wlan[number]), "SSID": f"Netz <{number}>",
                                "X_AVM-DE_FrequencyBand": ("2400", "5000", "2400")[number - 1]},
                    "X_AVM-DE_GetWLANExtInfo": {
                        "X_AVM-DE_APType": "guest" if number == 3 else "normal"}}.get(action)
        if name == "wandslifconfig1" and self.dsl:
            return {"DownstreamNoiseMargin": 65, "UpstreamNoiseMargin": 80,
                    "DownstreamAttenuation": 155, "UpstreamAttenuation": 90}
        if name == "x_tam":
            if action == "SetEnable":
                self.tam = a["Enable"] == "1"
            return {"SetEnable": {}, "GetInfo": {"Enable": int(self.tam), "Name": "AB 1"},
                    "GetMessageList": {"URL": f"http://192.0.2.99:1/tam.lua?sid=1&tamindex={a.get('Index')}"},
                    "GetList": {"TAMList": "<List><Item><Index>0</Index><Display>1</Display><Name>AB 1"
                                           "</Name></Item><Item><Index>1</Index><Display>0</Display>"
                                           "</Item></List>"}}.get(action)
        if name == "x_homeauto":
            if action == "SetSwitch":
                self.plug = "OFF" if self.plug == "ON" else "ON"
                return {}
            if action == "GetGenericDeviceInfos" and a["Index"] != "0":
                return "713"
            return {"AIN": "0 1", "DeviceName": "Lampe", "ProductName": "DECT 200", "Present": "CONNECTED",
                    "SwitchIsEnabled": "ENABLED", "SwitchState": self.plug,
                    "MultimeterIsEnabled": "ENABLED", "MultimeterIsValid": "VALID",
                    "MultimeterPower": 4250, "MultimeterEnergy": 12345,
                    "TemperatureIsEnabled": "ENABLED", "TemperatureIsValid": "VALID",
                    "TemperatureCelsius": 215, "HkrIsEnabled": "DISABLED"}
        return {"GetSecurityPort": {"SecurityPort": 0},
                "GetDefaultConnectionService": {"DefaultConnectionService": "1.WANPPPConnection.1"},
                "X_AVM-DE_CreateUrlSID": {"X_AVM-DE_UrlSID": "sid=0123456789abcdef"},
                "Reboot": {}, "X_AVM-DE_WakeOnLANByMACAddress": {},
                "X_AVM-DE_GetHostListPath": {"X_AVM-DE_HostListPath": "/hosts.lua?sid=1"},
                "GetCallList": {"CallListURL": "http://192.0.2.99:1/calls.lua?sid=1"}}.get(action)

    def get(self, handler):
        self.log.append(("GET", handler.path, {}))
        def items(tag, entries):
            return "<root>" + "".join(f"<{tag}>" + "".join(f"<{k}>{escape(str(v))}</{k}>" for k, v in e.items())
                                      + f"</{tag}>" for e in entries) + "</root>"
        path = handler.path.split("?")[0]
        if path == "/hosts.lua":
            rows = [("aa:bb", "Handy", 1, "802.11", 0), ("CC:DD", "NAS", 1, "Ethernet", 0),
                    ("EE:FF", "Gast", 1, "802.11", 1), ("11:22", "Alt", 0, "", 0)]
            return self.send(handler, 200, items("Item", [
                {"MACAddress": m, "HostName": n, "Active": a, "InterfaceType": i, "X_AVM-DE_Guest": g,
                 "IPAddress": "192.0.2.5"} for m, n, a, i, g in rows]))
        if path == "/calls.lua":
            now = time.time()
            return self.send(handler, 200, items("Call", [
                {"Id": i, "Type": t, "Name": n, "Caller": c,
                 "Date": time.strftime("%d.%m.%y %H:%M", time.localtime(now - h * 3600))}
                for i, t, n, c, h in self.calls]))
        if path == "/tam.lua":
            return self.send(handler, 200, items("Message", [{"New": 1}] * self.new_messages + [{"New": 0}]))
        return self.send(handler, 404)


def error_of(function, *args):
    try:
        function(*args)
    except client.FritzError as exc:
        return exc.kind
    return ""


def test_client():
    print("\n== Client ==")
    fake = FakeBox()
    b = fake.client()
    status = topics.read_status(b)
    check("status without a login", status.online and status.uptime == 93784
          and status.max_down == 1_150_000_000 and fake.logins == 0)
    check("traffic without a login", topics.read_traffic(fake.client("", "")) == (1_550_000, 25_000))
    check("everything else asks for a login first", error_of(topics.read_wifi, fake.client("", "")) == "setup"
          and fake.anonymous == 0)
    nets = topics.read_wifi(b)
    check("login works, special characters included", [n.on for n in nets] == [True, True, False])
    check("one unauthenticated request in total", fake.anonymous == 1, fake.anonymous)
    check("names, bands, guest network", (nets[0].ssid, nets[1].band, nets[2].guest) == ("Netz <1>", "5", True))
    fake.nonce, fake.count = "second", 0
    check("an expired nonce is renewed", len(topics.read_wifi(b)) == 3 and not b.rejected)

    fake.logins = 0
    wrong = fake.client(password="wrong")
    results = []
    threads = [threading.Thread(target=lambda: results.append(error_of(topics.read_wifi, wrong)))
               for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    check("a wrong password is sent once, even in parallel", results == ["login"] * 8 and fake.logins == 1,
          f"{fake.logins} tries")

    print("\n== A login that worked before ==")
    fake.nonce, fake.count = "third", 0
    good = fake.client()
    topics.read_wifi(good)
    password, fake.PASSWORD = fake.PASSWORD, "changed"
    check("a sudden rejection is reported", error_of(topics.read_wifi, good) == "login" and good.rejected)
    fake.logins = 0
    check("then it rests", error_of(topics.read_wifi, good) == "login" and fake.logins == 0)
    fake.PASSWORD = password
    good._retry_at = 0.0
    check("and recovers after the pause", len(topics.read_wifi(good)) == 3 and not good.rejected)
    fake.PASSWORD = "changed"
    error_of(topics.read_wifi, good)
    good._retry_at = 0.0
    error_of(topics.read_wifi, good)
    fake.logins = 0
    check("a second rejection is final", good._retry_at is None
          and error_of(topics.read_wifi, good) == "login" and fake.logins == 0)
    fake.PASSWORD = password
    fake.nonce, fake.count = "fourth", 0
    digest = client.Digest("a", "b")
    digest.challenge('Digest realm="r", nonce="n", qop="auth"')
    digest.header("POST", "/")
    digest.challenge('Digest realm="r", nonce="n", qop="auth"')
    check("the counter goes on for the same nonce", "nc=00000002" in digest.header("POST", "/"))

    for code, kind in (("606", "rights"), ("866", "second_factor"), ("713", "not_found"), ("820", "failed")):
        fake.faults["Reboot"] = code
        check(f"error {code} means {kind}", error_of(b.call, "config", "Reboot") == kind)
    fake.faults.clear()
    check("no DSL is not a failure of the login", error_of(topics.read_dsl, b) == "unsupported" and not b.rejected)
    fake.dsl = True
    check("DSL values in dB", topics.read_dsl(b) == topics.Dsl(6.5, 8.0, 15.5, 9.0))

    hosts = topics.read_hosts(b)
    check("hosts", [(h.mac, h.active, h.wifi, h.guest) for h in hosts][:3]
          == [("AA:BB", True, True, False), ("CC:DD", True, False, False), ("EE:FF", True, True, True)])
    calls = topics.read_calls(b)
    check("lists come from the configured host, whatever the address says", len(calls) == 4)
    now = time.time()
    check("missed calls of the last days", [c.name for c in topics.new_missed(calls, "", 7, now)] == ["Anna", ""])
    check("only calls after the one ticked off", [c.name for c in topics.new_missed(calls, calls[1].key, 7, now)] == ["Anna"]
          and not topics.new_missed(calls, calls[0].key, 7, now))
    check("answering machine", topics.read_tam(b, "") == topics.Tam(True, "AB 1", 2))
    check("hidden answering machines stay hidden", topics.list_tams(b) == [("0", "AB 1")])
    check("smart home list ends at 713", [d.name for d in topics.list_home(b)] == ["Lampe"])
    plug = topics.read_home(b, "0 1")
    check("plug", (plug.switch, plug.power, plug.temperature, plug.target) == (False, 42.5, 21.5, None))
    check("storage", b.nas_storage() == {"free": 3 * GIB, "total": 4 * GIB})

    fake.upnp = False
    check("without UPnP the login steps in", topics.read_status(b).max_down == 100_000_000
          and topics.read_traffic(b) == (2000, 1000))
    check("without UPnP and login it says so", error_of(topics.read_status, fake.client("", "")) == "unsupported")
    fake.close()
    check("a box that is gone", error_of(topics.read_status, b) == "unreachable")

    print("\n== Address ==")
    for text, host in (("fritz.box", "fritz.box"), (" http://192.168.1.1/x ", "192.168.1.1"),
                       ("192.168.1.1:80", "192.168.1.1"), ("[fd00::1]", "fd00::1"), ("", "")):
        check(f"address {text!r}", client.parse_host(text) == host)
    route = pathlib.Path(tempfile.mkdtemp()) / "route"
    route.write_text("Iface Destination Gateway Flags RefCnt Use Metric Mask\n"
                     "wlan0 00000000 0100A8C0 0003 0 0 600 0\neth0 00000000 01B2A8C0 0003 0 0 100 0\n")
    check("the router with the lowest metric", client.default_gateway(route) == "192.168.178.1")
    check("no router", client.default_gateway(route.parent / "gone") == "")


def test_poller():
    print("\n== Poller ==")
    fake, now = FakeBox(), [1000.0]
    p = topics.Poller(fake.client(), lambda: now[0])

    def round_():
        for topic in p.due():
            p.poll(topic)

    check("nothing visible, nothing asked", p.due() == [])
    p.want("status", "traffic")
    round_()
    check("values arrive", p.get("status")[0].online and p.get("traffic")[0].down == 1_550_000)
    check("nothing is due right after", p.due() == [])
    for _ in range(70):
        now[0] += 5
        p.want("traffic")
        round_()
    check("the graph keeps 60 values", len(p.get("traffic")[0].down_values) == 60)
    check("status is dropped when nobody shows it", p.get("status") == (None, ""))
    p.want("status")
    due = p.due()
    p.refresh("status")
    [p.poll(t) for t in due]
    check("a refresh during a query is not lost", p.due() == ["status"])
    p.poll("status")
    fake.close()
    now[0] += 11
    p.want("status")
    round_()
    check("a lost connection clears the old value", p.get("status") == (None, "unreachable"))
    pauses = []
    for _ in range(6):
        start = now[0]
        while not (due := p.due()):
            now[0] += 1
            p.want("status")
        pauses.append(int(now[0] - start))
        [p.poll(t) for t in due]
    check("pauses grow up to a minute", pauses == [5, 10, 20, 40, 60, 60], pauses)


class Runtime:
    def __init__(self):
        self.redraws, self.messages, self.saves = 0, [], 0

    def request_redraw(self, ctx=None):
        self.redraws += 1

    def notify(self, level, message, **extra):
        self.messages.append(message)

    def save_config(self):
        self.saves += 1


def make_plugin(box):
    manifest = Manifest.model_validate(json.loads((PLUGIN_DIR / "manifest.json").read_text("utf-8")))
    icons = IconService(None)
    services = Services(audio=None, icons=icons, render=RenderService(icons), runtime=Runtime(),
                        config=default_config(), plugin_dir=PLUGIN_DIR)
    plugin = module.FritzBoxPlugin(manifest, services)
    plugin.poller = topics.Poller(box)
    return plugin


def context(plugin, action, settings, kind="key", size=None):
    slot = Slot(plugin_id="fritzbox", action_id=action, settings=settings)
    size = size or {"key": (120, 120), "dial": (200, 100), "infobar": (248, 58)}[kind]
    return SlotContext(action_id=action, settings=settings, appearance=slot.appearance, input_type=kind,
                       index=0, page_id="p", profile_id="x", size=size, services=plugin.services, slot=slot)


CASES = [("internet", {"view": v}) for v in module.INTERNET_VIEWS] \
    + [("traffic", {"direction": v}) for v in module.TRAFFIC_VIEWS] \
    + [("wifi", {"network": v}) for v in ("main", "guest", "2", "9")] \
    + [("presence", {"device": v}) for v in ("AA:BB", "11:22", "00:00", "")] \
    + [("devices", {"which": v}) for v in ("all", "wifi", "lan", "guest")] \
    + [("calls", {"view": v}) for v in ("count", "last")] + [("answering_machine", {})] \
    + [("smart_home", {"device": "0 1", "show": v}) for v in ("auto", "power", "energy", "temperature")] \
    + [("smart_home", {}), ("nas", {}), ("reconnect", {}), ("reboot", {})] \
    + [("overview", {"start": v}) for v in module.OVERVIEW]


def test_plugin():
    fake = FakeBox()
    fake.dsl = True
    p = make_plugin(fake.client())
    log = lambda *names: [e for e in fake.log if e[1] in names]

    def update():
        p.poller.refresh_all()
        for topic in p.poller.due():
            p.poller.poll(topic)

    def tile(action, ctx=None, **settings):
        ctx = ctx or context(p, action, settings)
        p.on_tick(action, settings, ctx)
        return p.tile(action, settings, ctx)

    print("\n== Drawing ==")
    broken = []
    for state in ("waiting", "filled", "empty"):
        for action, settings in CASES:
            for kind, size in (("key", None), ("key", (48, 48)), ("dial", None), ("dial", (120, 60)),
                               ("infobar", None)):
                ctx = context(p, action, settings, kind, size)
                p.on_tick(action, settings, ctx)
                if p.render(action, settings, ctx).size != ctx.size:
                    broken.append((action, settings, kind))
        if state == "waiting":
            check("before the first answer", tile("wifi").value == "…")
        update()
    check("every display in every size", not broken, broken)

    print("\n== Values ==")
    check("online", (tile("internet").value, tile("internet").detail) == ("Online", "1 T 2 Std"))
    check("line speed", tile("internet", view="speed").lines == ("↓ 1,15 Gbit/s", "↑ 56,7 Mbit/s"),
          tile("internet", view="speed").lines)
    check("addresses are split without loss", tile("internet", view="ip").lines == ("192.0.", "2.17")
          and tile("internet", view="ipv6").lines == ("2001:db8:1a2b:3c4d:", "5e6f:7a8b:9c0d:1e2f"))
    check("traffic in bits", tile("traffic").lines == ("↓ 12,4 M", "↑ 200 k"), tile("traffic").lines)
    p.plugin_config["rate_unit"] = "bytes"
    check("and in bytes", tile("traffic").lines == ("↓ 1,6 M", "↑ 25 k"), tile("traffic").lines)
    p.plugin_config.clear()
    language[0] = "en"
    check("English", tile("internet", view="speed").lines[0] == "↓ 1.15 Gbit/s"
          and tile("presence", device="AA:BB").value == "Home")
    language[0] = "de"
    check("presence", (tile("presence", device="AA:BB").value, tile("presence", device="11:22").value)
          == ("Da", "Weg") and tile("presence", device="AA:BB").title == "Handy")
    check("devices", [tile("devices", which=w).value for w in ("all", "wifi", "lan", "guest")] == ["3", "2", "1", "1"])
    check("new messages", (tile("answering_machine").value, tile("answering_machine").state) == ("2", module.BAD))
    check("storage", (tile("nas").value, tile("nas").detail) == ("25", "3,0 GB frei"), tile("nas"))
    check("plug", (tile("smart_home", device="0 1").value, tile("smart_home", device="0 1").detail) == ("Aus", "42,5 W"))
    check("nothing chosen", tile("smart_home").detail == "Gerät wählen")

    print("\n== Switching ==")
    settings = {}
    ctx = context(p, "wifi", settings)
    p.on_key_down("wifi", settings, ctx)
    check("the first press only asks", tile("wifi", ctx).value == "Sicher?" and not log("SetEnable"))
    p.on_key_down("wifi", settings, ctx)
    check("the second one turns off all own networks", fake.wlan == {1: False, 2: False, 3: False}
          and len(log("SetEnable")) == 2)
    check("waiting until the box reports it", tile("wifi", ctx).value == "…")
    update()
    check("then it is off", tile("wifi", ctx).value == "Aus")
    p.on_key_down("wifi", settings, ctx)
    ctx.scratch["armed_until"] = 1.0
    p.on_key_down("wifi", settings, ctx)
    check("a late second press asks again", not any(fake.wlan.values()) and tile("wifi", ctx).value == "Sicher?")
    guest = {"network": "guest", "confirm": False}
    p.on_key_down("wifi", guest, context(p, "wifi", guest))
    check("guest network alone, without asking", fake.wlan == {1: False, 2: False, 3: True})
    p.on_key_down("answering_machine", {}, context(p, "answering_machine", {}))
    check("answering machine off", fake.tam is False)
    plug = {"device": "0 1"}
    p.on_key_down("smart_home", plug, context(p, "smart_home", plug))
    update()
    check("plug on", tile("smart_home", **plug).value == "An")
    for action, call in (("reconnect", "ForceTermination"), ("reboot", "Reboot")):
        ctx = context(p, action, {})
        p.on_key_down(action, {}, ctx)
        first = len(log(call))
        p.on_key_down(action, {}, ctx)
        check(f"{action} needs two presses", first == 0 and len(log(call)) == 1
              and tile(action, ctx).value == "Gesendet")
    check("reconnect uses the service in charge", log("ForceTermination")[0][0] == "wanpppconn1")
    wake = {"device": "CC:DD", "press": "wake"}
    p.on_key_down("presence", wake, context(p, "presence", wake))
    check("wake on LAN", log("X_AVM-DE_WakeOnLANByMACAddress")[0][2] == {"MACAddress": "CC:DD"})
    fake.faults["SetEnable"] = "866"
    ctx = context(p, "answering_machine", {})
    p.on_key_down("answering_machine", {}, ctx)
    check("a refusal shows on the key and in the app", tile("answering_machine", ctx).value == "Fehler"
          and "Bestätigung am Gerät" in p.services.runtime.messages[-1])
    fake.faults.clear()

    print("\n== Calls and browsing ==")
    check("two missed calls", (tile("calls").value, tile("calls").detail) == ("2", "Anna"))
    p.on_key_down("calls", {}, context(p, "calls", {}))
    check("ticked off and saved", tile("calls").value == "0" and p.services.runtime.saves == 1)
    ctx = context(p, "overview", {}, "dial")
    seen = [p.view("overview", {}, ctx)]
    for _ in module.OVERVIEW:
        p.on_dial_rotate("overview", {}, 1, ctx)
        seen.append(p.view("overview", {}, ctx))
    check("the dial runs through everything and back", tuple(seen[:-1]) == module.OVERVIEW and seen[-1] == seen[0])
    options = {s: p.get_dynamic_options(s) for s in ("networks", "hosts", "machines", "home", "nonsense")}
    check("lists for the settings", [len(v) for v in options.values()] == [5, 4, 1, 1, 0], options["networks"])

    print("\n== Problems ==")
    fake.online = False
    update()
    check("offline", (tile("internet").value, tile("internet").state) == ("Offline", module.BAD))
    p.poller = topics.Poller(fake.client("", ""))
    tile("wifi")
    update()
    p.get_status()
    update()
    check("no login", tile("wifi").detail == "Anmeldung fehlt" and p.get_status()["connected"])
    check("the overview then only offers what works", len(p.views("overview")) == 3)
    p.poller = topics.Poller(fake.client(password="wrong"))
    tile("wifi")
    update()
    tries = fake.logins
    for _ in range(3):
        update()
        p.get_dynamic_options("hosts")
    check("a rejected login is not repeated", tile("wifi").detail == "Login abgelehnt" and fake.logins == tries
          and not p.get_status()["connected"])
    p.poller = topics.Poller(fake.client())
    ctx = context(p, "internet", {})
    p.on_tick("internet", {}, ctx)
    update()
    p.on_tick("internet", {}, ctx)
    before = p.services.runtime.redraws
    for _ in range(5):
        p.on_tick("internet", {}, ctx)
    check("an unchanged tile is not drawn again", p.services.runtime.redraws == before)

    async def life():
        p.plugin_config.update(host="127.0.0.1", user="deck", password="x")
        await p.setup()
        p.poller.get = lambda topic: ([topics.Call("9", True, "", "", "")], "")
        p._mark_calls_seen(context(p, "calls", {}))
        seen = p.plugin_config["calls_seen"]
        # The form still holds the settings from before the calls were ticked off.
        p.services.config.plugin_settings["fritzbox"] = {"host": "127.0.0.1", "user": "deck",
                                                         "password": "x"}
        p.on_plugin_config_changed(p.plugin_config)
        await asyncio.sleep(0.05)
        check("saving the settings keeps ticked off calls", seen
              and p.plugin_config.get("calls_seen") == seen)
        first = p._task
        await p._restart()
        check("a changed configuration starts afresh", first.done() and p.box.has_login and not p._task.done())
        await p.teardown()
        check("teardown stops the polling", p._task is None)

    asyncio.run(life())
    fake.close()


def test_texts():
    print("\n== Texts ==")
    de, en = (json.loads((PLUGIN_DIR / f"locales/{c}.json").read_text("utf-8")) for c in ("de", "en"))
    check("both languages have the same keys", de.keys() == en.keys())
    fields = lambda t: set(re.findall(r"{(\w+)}", t))
    check("and the same placeholders", all(fields(de[k]) == fields(en[k]) for k in de))
    source = (PLUGIN_DIR / "plugin.py").read_text("utf-8")
    used = set(re.findall(r'self\.t\("([\w.]+)"', source))
    kinds = "setup login unreachable rights second_factor unsupported not_found choose failed".split()
    used |= {f"{group}.{kind}" for group in ("error", "message") for kind in kinds}
    check("every key used in the code exists", used <= de.keys(), str(used - de.keys() or ""))
    check("no long dash in visible texts", "—" not in json.dumps([de, en], ensure_ascii=False)
          + (PLUGIN_DIR / "manifest.json").read_text("utf-8"))


test_client()
test_poller()
test_plugin()
test_texts()
print(f"\n{len(FAILS)} failed" if FAILS else "\nAll good")
sys.exit(1 if FAILS else 0)
