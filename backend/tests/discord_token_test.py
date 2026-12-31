"""Prüft die Ablage und Erneuerung des Discord-Tokens.

Discord stellt das Token für 7 Tage aus und gibt bei jeder Erneuerung ein
neues ``refresh_token`` heraus; das alte ist danach ungültig (gemessen am
2026-10-24). Diese Suite spielt das ohne Netz nach: Die Erneuerung wird
durch eine Attrappe ersetzt, die sich genauso verhält.

Aufruf:

    cd backend
    d=$(mktemp -d); env XDG_CONFIG_HOME=$d XDG_DATA_HOME=$d \\
        ../.venv/bin/python tests/discord_token_test.py
"""
import _wache  # bricht ab, statt in die echte Config zu schreiben
_wache.sichere_umgebung()
import asyncio, json, pathlib, stat, sys, threading, time

PLUGIN_DIR = pathlib.Path(__file__).resolve().parents[2] / "plugin-sources" / "discord"
import _pluginlader  # noqa: E402
_pluginlader.ueberspringe_ohne(PLUGIN_DIR)
from deckswitch.plugins.base import Manifest, Services
from deckswitch.config import default_config
from _pluginlader import lade

dcmod = lade(PLUGIN_DIR)
ipcmod = sys.modules[dcmod.DiscordIpc.__module__]

FAILS = []
def check(n, c, d=""):
    print(("  ✔ " if c else "  ✘ ") + n + (f"  ({d})" if d else ""))
    if not c: FAILS.append(n)

TAG = 7 * 24 * 3600

class Discord:
    """Verhält sich wie Discords Token-Endpunkt: jedes refresh_token gilt einmal."""
    def __init__(self):
        self.gueltig = {"r1"}
        self.aufrufe = 0
        self.zaehler = 1
        self.sperre = threading.Lock()
    def erneuere(self, client_id, secret, refresh):
        with self.sperre:
            self.aufrufe += 1
            time.sleep(0.05)
            if refresh not in self.gueltig:
                raise ipcmod.DiscordIpcError("invalid_grant")
            self.gueltig.discard(refresh)
            self.zaehler += 1
            neu = f"r{self.zaehler}"
            self.gueltig.add(neu)
            return {"access_token": f"a{self.zaehler}", "refresh_token": neu,
                    "expires_in": TAG, "token_type": "Bearer", "scope": "rpc"}

config = default_config()
config.plugin_settings["discord"] = {"client_id": "123", "client_secret": "geheim"}
services = Services(audio=None, icons=None, render=None, runtime=None,
                    config=config, plugin_dir=PLUGIN_DIR)
manifest = Manifest.model_validate(json.loads((PLUGIN_DIR / "manifest.json").read_text()))

def lege_ab(**felder):
    dcmod.TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    dcmod.TOKEN_FILE.write_text(json.dumps({"client_id": "123", **felder}))


async def main():
    plugin = dcmod.DiscordPlugin(manifest, services)

    print("== Ablage ==")
    token = dcmod._store_token("123", {"access_token": "a1", "refresh_token": "r1", "expires_in": TAG})
    gelesen = dcmod._load_token("123")
    check("die ganze Antwort wird gespeichert",
          gelesen["access_token"] == "a1" and gelesen["refresh_token"] == "r1", str(gelesen))
    check("mit Ablaufzeit statt Dauer", abs(gelesen["expires_at"] - (time.time() + TAG)) < 5)
    check("die Datei ist nur für den Besitzer lesbar",
          stat.S_IMODE(dcmod.TOKEN_FILE.stat().st_mode) == 0o600,
          oct(stat.S_IMODE(dcmod.TOKEN_FILE.stat().st_mode)))
    check("eine fremde Application-ID gilt nicht", dcmod._load_token("999") is None)

    lege_ab(access_token="alt")
    alt = dcmod._load_token("123")
    check("eine alte Datei ohne refresh_token wird gelesen",
          alt == {"access_token": "alt", "refresh_token": "", "expires_at": 0.0}, str(alt))

    print("\n== Erneuerung ==")
    discord = Discord()
    dcmod.refresh_token = discord.erneuere

    dcmod._store_token("123", {"access_token": "a1", "refresh_token": "r1", "expires_in": TAG})
    frisch = await plugin._fresh_token("123")
    check("weit vor Ablauf wird nicht erneuert",
          frisch["access_token"] == "a1" and discord.aufrufe == 0)

    lege_ab(access_token="a1", refresh_token="r1", expires_at=time.time() + 3600)
    frisch = await plugin._fresh_token("123")
    check("eine Stunde vor Ablauf wird erneuert", frisch["access_token"] == "a2", str(frisch))
    check("das neue refresh_token steht sofort in der Datei",
          dcmod._load_token("123")["refresh_token"] == "r2")

    lege_ab(access_token="a2", refresh_token="r2", expires_at=time.time() + 60)
    discord.aufrufe = 0
    ergebnisse = await asyncio.gather(*(plugin._fresh_token("123") for _ in range(4)))
    check("vier gleichzeitige Anfragen erneuern nur einmal", discord.aufrufe == 1,
          f"{discord.aufrufe} Aufrufe")
    check("und alle bekommen dasselbe gültige Token",
          {e["access_token"] for e in ergebnisse} == {"a3"},
          str({e["access_token"] for e in ergebnisse}))

    lege_ab(access_token="a3", refresh_token="verbraucht", expires_at=time.time() + 60)
    frisch = await plugin._fresh_token("123")
    check("lehnt Discord ab, bleibt das alte Token stehen",
          frisch is not None and frisch["access_token"] == "a3")
    check("erzwungen gibt es dann keines", await plugin._fresh_token("123", force=True) is None)

    lege_ab(access_token="alt")
    discord.aufrufe = 0
    frisch = await plugin._fresh_token("123", force=True)
    check("ohne refresh_token wird nichts versucht",
          frisch["access_token"] == "alt" and discord.aufrufe == 0)

    config.plugin_settings["discord"]["client_secret"] = ""
    lege_ab(access_token="a3", refresh_token=sorted(discord.gueltig)[0], expires_at=time.time() + 60)
    frisch = await plugin._fresh_token("123")
    check("ohne Client-Secret bleibt es beim gespeicherten Token",
          frisch["access_token"] == "a3" and discord.aufrufe == 0)


async def verbindung_abbauen():
    print("\n== Abbau der IPC-Verbindung ==")
    import os, tempfile
    ordner = tempfile.mkdtemp()
    alt = os.environ.get("XDG_RUNTIME_DIR")
    os.environ["XDG_RUNTIME_DIR"] = ordner

    async def stumm(_r, _w):
        await asyncio.sleep(3600)

    server = await asyncio.start_unix_server(stumm, path=os.path.join(ordner, "discord-ipc-0"))
    try:
        def lesende():
            return [t for t in asyncio.all_tasks() if t.get_name() == "discord-ipc" and not t.done()]

        ipc = ipcmod.DiscordIpc("123")
        aufbau = asyncio.create_task(ipc.connect())
        await asyncio.sleep(0.3)
        aufbau.cancel()
        try:
            await aufbau
        except asyncio.CancelledError:
            pass
        check("Abbruch mitten im Handshake lässt keine Leseschleife zurück", not lesende(),
              str(lesende()))

        ipc = ipcmod.DiscordIpc("123")
        ipc.reader, ipc.writer = await asyncio.open_unix_connection(os.path.join(ordner, "discord-ipc-0"))
        ipc._reader_task = asyncio.create_task(ipc._read_loop(), name="discord-ipc")
        await ipc.close()
        check("close() wartet, bis die Leseschleife beendet ist", not lesende(), str(lesende()))
    finally:
        server.close()
        if alt is None:
            os.environ.pop("XDG_RUNTIME_DIR", None)
        else:
            os.environ["XDG_RUNTIME_DIR"] = alt


async def abbau_waehrend_anmeldung():
    print("\n== Abbau während der Anmeldung ==")

    class HaengendeAnmeldung:
        geschlossen = False

        def __init__(self, client_id):
            self.client_id = client_id

        async def connect(self):
            pass

        async def authenticate(self, token):
            await asyncio.sleep(3600)

        async def close(self):
            HaengendeAnmeldung.geschlossen = True

    echt = dcmod.DiscordIpc
    dcmod.DiscordIpc = HaengendeAnmeldung
    try:
        config.plugin_settings["discord"] = {"client_id": "123", "client_secret": "geheim"}
        dcmod._store_token("123", {"access_token": "a", "refresh_token": "r", "expires_in": TAG})
        plugin = dcmod.DiscordPlugin(manifest, services)
        aufbau = asyncio.create_task(plugin._connect())
        await asyncio.sleep(0.1)
        aufbau.cancel()
        try:
            await aufbau
        except asyncio.CancelledError:
            pass
        check("eine halb angemeldete Verbindung wird beim Abbau geschlossen",
              HaengendeAnmeldung.geschlossen)
        check("und gilt nicht als verbunden", plugin.ipc is None and not plugin.authenticated)
    finally:
        dcmod.DiscordIpc = echt


class Laufzeit:
    _loop = None
    def request_redraw(self, ctx=None): pass
    def notify(self, *a, **k): pass
    def publish_plugin_status(self, *a): pass


async def stoerungen():
    print("\n== Störungen beenden das Plugin nicht ==")
    config.plugin_settings["discord"] = {"client_id": "123", "client_secret": "geheim"}
    dienste = Services(audio=None, icons=None, render=None, runtime=Laufzeit(),
                       config=config, plugin_dir=PLUGIN_DIR)

    class Schreiber:
        geschlossen = False
        fehler = None
        def write(self, daten): pass
        async def drain(self):
            if self.fehler: raise self.fehler
        def close(self): self.geschlossen = True
        async def wait_closed(self): pass

    def verbunden():
        plugin = dcmod.DiscordPlugin(manifest, dienste)
        ipc = ipcmod.DiscordIpc("123")
        ipc.writer, ipc.connected = Schreiber(), True
        plugin.ipc, plugin.authenticated = ipc, True
        return plugin, ipc, ipc.writer

    async def antworte(ipc, **antwort):
        while not ipc._pending: await asyncio.sleep(0)
        ipc._dispatch({"nonce": next(iter(ipc._pending)), **antwort})

    plugin, ipc, schreiber = verbunden()
    await asyncio.gather(
        plugin._command("SELECT_VOICE_CHANNEL", {}),
        antworte(ipc, evt="ERROR", data={"message": "Invalid permissions"}))
    check("ein abgelehnter Befehl trennt nicht",
          plugin.authenticated and plugin.ipc is ipc and not schreiber.geschlossen)

    plugin, ipc, schreiber = verbunden()
    schreiber.fehler = ConnectionResetError()
    await plugin._command("SELECT_VOICE_CHANNEL", {})
    check("eine tote Verbindung wird geschlossen",
          not plugin.authenticated and schreiber.geschlossen)

    plugin = dcmod.DiscordPlugin(manifest, dienste)
    versuche = []
    async def wirft(**k):
        versuche.append(1)
        raise ConnectionResetError()
    plugin._connect = wirft
    takt, dcmod.RECONNECT_INTERVAL_S = dcmod.RECONNECT_INTERVAL_S, 0.01
    await plugin.setup()
    await asyncio.sleep(0.1)
    check("die Verbindungsschleife überlebt einen Fehler", len(versuche) > 1, str(len(versuche)))
    await plugin.teardown()

    async def scheitert(**k): return False
    plugin._connect = scheitert
    await plugin.connect_interactive()
    check("nach einem gescheiterten Verbinden läuft die Schleife weiter",
          plugin._task is not None and not plugin._task.done())
    await plugin.teardown()
    dcmod.RECONNECT_INTERVAL_S = takt

    aufrufe = []
    def abgelehnt(*a):
        aufrufe.append(1)
        raise ipcmod.DiscordIpcError("invalid_grant")
    dcmod.refresh_token = abgelehnt
    lege_ab(access_token="a", refresh_token="r", expires_at=time.time() + 60)
    plugin = dcmod.DiscordPlugin(manifest, dienste)
    for _ in range(5): await plugin._fresh_token("123")
    check("eine abgelehnte Erneuerung wird nicht sofort wiederholt", len(aufrufe) == 1,
          f"{len(aufrufe)} Aufrufe")

    import urllib.request
    def haengt(*a, **k): raise TimeoutError("read timed out")
    echt, urllib.request.urlopen = urllib.request.urlopen, haengt
    try:
        ipcmod.refresh_token("123", "geheim", "r")
        check("ein Zeitlimit beim Lesen wird zum Discord-Fehler", False)
    except Exception as exc:
        check("ein Zeitlimit beim Lesen wird zum Discord-Fehler",
              isinstance(exc, ipcmod.DiscordIpcError), repr(exc))
    finally:
        urllib.request.urlopen = echt


async def speichern_beim_verbinden():
    print("\n== Verbinden speichert ==")
    gespeichert = []
    laufzeit = Laufzeit()
    laufzeit.save_config = lambda: gespeichert.append(dict(plugin.plugin_config))
    plugin = dcmod.DiscordPlugin(manifest, Services(
        audio=None, icons=None, render=None, runtime=laufzeit, config=config, plugin_dir=PLUGIN_DIR))
    gesehen = []

    async def verbinde():
        gesehen.append(plugin.plugin_config.get("client_id"))
        return {"connected": False, "error": None, "user": None}
    plugin.connect_interactive = verbinde
    plugin.plugin_config.update({"client_id": "alt", "client_secret": "s"})
    antwort = await plugin.gui_command("connect", {"config": {"client_id": "neu"}})
    check("Verbinden speichert erst die Formularwerte", gesehen == ["neu"] and len(gespeichert) == 1
          and gespeichert[0].get("client_secret") == "s" and antwort["saved"] is True, f"{gesehen} {antwort}")
    antwort = await plugin.gui_command("connect", {})
    check("ohne Formularwerte gilt das Gespeicherte", gesehen[-1] == "neu"
          and len(gespeichert) == 1 and antwort["saved"] is False, str(antwort))


asyncio.run(main())
asyncio.run(verbindung_abbauen())
asyncio.run(abbau_waehrend_anmeldung())
asyncio.run(stoerungen())
asyncio.run(speichern_beim_verbinden())
print()
if FAILS:
    print(f"FEHLGESCHLAGEN ({len(FAILS)}): " + ", ".join(FAILS)); sys.exit(1)
print("Alle Prüfungen bestanden.")
