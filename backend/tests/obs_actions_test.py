"""Prüft alle OBS-Aktionen gegen einen simulierten obs-websocket-Server."""
import _wache  # bricht ab, statt in die echte Config zu schreiben
_wache.sichere_umgebung()
import asyncio, json, pathlib, sys
# Vom Ort dieser Datei aus, nicht von einem festen Pfad: Sonst läuft
# die Suite nur in genau einem Arbeitsverzeichnis eines einzigen
# Rechners.
# OBS ist kein eingebautes Plugin mehr, sondern eines zum Nachinstallieren:
# Die Quelle liegt seit 2026-08-23 unter ``plugin-sources/`` neben dem Backend.
PLUGIN_DIR = pathlib.Path(__file__).resolve().parents[2] / "plugin-sources" / "obs"
import _pluginlader  # noqa: E402
_pluginlader.ueberspringe_ohne(PLUGIN_DIR)
from deckswitch.plugins.base import Manifest, Services, SlotContext
from deckswitch.config import Appearance, Slot, default_config
from _pluginlader import lade

obsmod = lade(PLUGIN_DIR)

FAILS=[]
def check(n,c,d=""):
    print(("  ✔ " if c else "  ✘ ")+n+(f"  ({d})" if d else ""))
    if not c: FAILS.append(n)

RESPONSES = {
    "GetSceneItemId": {"sceneItemId": 7},
    "GetSceneItemEnabled": {"sceneItemEnabled": False},
    "ToggleInputMute": {"inputMuted": True},
    "GetSourceFilter": {"filterEnabled": False},
    "GetMediaInputStatus": {"mediaState": "OBS_MEDIA_STATE_PLAYING"},
    "SaveSourceScreenshot": {},
    "CreateRecordChapter": {},
}

class FakeRuntime:
    registry=None
    _loop=None
    def request_redraw(self, ctx=None): pass
    def notify(self, *a, **k): pass
    def publish_plugin_status(self, *a): pass

manifest = Manifest.model_validate(json.loads(
    (PLUGIN_DIR / "manifest.json").read_text()))

class Probe(obsmod.ObsPlugin):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.sent=[]
        self.connected=True
    async def _call(self, request, data=None):
        self.sent.append((request, data or {}))
        return RESPONSES.get(request, {})
    async def _connect(self): pass

services = Services(audio=None, icons=None, render=None, runtime=FakeRuntime(),
                    config=default_config(), plugin_dir=PLUGIN_DIR)

def ctx_for(action, settings):
    slot=Slot(plugin_id="obs", action_id=action, settings=settings, appearance=Appearance())
    return SlotContext(action_id=action, settings=settings, appearance=slot.appearance,
                       input_type="key", index=0, page_id="p", profile_id="pr",
                       size=(120,120), services=services, slot=slot)

CASES = [
    ("record",           {},                                        "ToggleRecord"),
    ("stream",           {"confirm": False},                        "ToggleStream"),
    ("replay_buffer",    {},                                        "ToggleReplayBuffer"),
    ("scene_collection", {"collection": "Gaming"},                  "SetCurrentSceneCollection"),
    ("scene",            {"scene": "Intro"},                        "SetCurrentProgramScene"),
    ("scene",            {"scene": "Intro", "preview": True},       "SetCurrentPreviewScene"),
    ("source",           {"scene": "Main", "source": "Cam"},        "SetSceneItemEnabled"),
    ("mute",             {"input": "Mic"},                          "ToggleInputMute"),
    ("media",            {"input": "Clip", "action": "restart"},    "TriggerMediaInputAction"),
    ("studio_mode",      {},                                        "SetStudioModeEnabled"),
    ("filter",           {"source": "Cam", "filter": "Chroma"},     "SetSourceFilterEnabled"),
    ("screenshot",       {"format": "png"},                         "SaveSourceScreenshot"),
    ("transition",       {"transition": "Fade"},                    "SetCurrentSceneTransition"),
    ("virtual_cam",      {},                                        "ToggleVirtualCam"),
]

async def falsches_passwort():
    """Ein echter Websocket, der die Anmeldung wie OBS mit 4009 ablehnt."""
    import msgpack, websockets
    async def ablehnen(ws):
        await ws.send(msgpack.packb({"op": 0, "d": {"rpcVersion": 1, "authentication": {
            "salt": "salz", "challenge": "frage"}}}))
        await ws.recv()
        await ws.close(4009, "Authentication failed.")
    echt=obsmod.simpleobsws.WebSocketClient.wait_until_identified
    async def kurz(self, timeout=10): return await echt(self, timeout=0.5)
    obsmod.simpleobsws.WebSocketClient.wait_until_identified=kurz
    server=await websockets.serve(ablehnen, "127.0.0.1", 0, subprotocols=["obswebsocket.msgpack"])
    for passwort in ("falsch", ""):
        p=obsmod.ObsPlugin(manifest, services)
        p.plugin_config.update(host="127.0.0.1", port=server.sockets[0].getsockname()[1],
                               password=passwort)
        meldungen=[]; p.notify_error=meldungen.append
        await p._connect(); await p._connect()
        check(f"{'mit falschem' if passwort else 'ohne'} Passwort: einmal gemeldet, Karte sagt es",
              len(meldungen)==1 and "Passwort" in p.get_status()["detail"],
              f"{meldungen} {p.get_status()}")
    server.close(); await server.wait_closed()
    obsmod.simpleobsws.WebSocketClient.wait_until_identified=echt

async def main():
    print("== Jede Aktion sendet den richtigen Request ==")
    for action, settings, expected in CASES:
        p=Probe(manifest, services)
        p.current_scene="Main"; p.replay_active=True; p.recording=True; p.studio_mode=False
        p.plugin_config["screenshot_dir"]="/tmp/sd-shots"
        await p._activate(action, settings, ctx_for(action, settings))
        names=[r for r,_ in p.sent]
        label=f"{action}" + (" (Vorschau)" if settings.get("preview") else "")
        check(f"{label:<22} → {expected}", expected in names, str(names))

    print("\n== Zustandsabhängige Aktionen ==")
    p=Probe(manifest, services); p.recording=True; p.record_paused=False
    await p._activate("record_pause", {}, ctx_for("record_pause", {}))
    check("Pause nur bei laufender Aufnahme", "ToggleRecordPause" in [r for r,_ in p.sent])

    p=Probe(manifest, services); p.recording=False
    await p._activate("record_pause", {}, ctx_for("record_pause", {}))
    check("ohne Aufnahme keine Pause", p.sent==[], str(p.sent))

    p=Probe(manifest, services); p.replay_active=False
    await p._activate("save_replay", {}, ctx_for("save_replay", {}))
    check("Replay nur bei aktivem Puffer", p.sent==[], str(p.sent))

    p=Probe(manifest, services); p.replay_active=True
    await p._activate("save_replay", {}, ctx_for("save_replay", {}))
    check("mit Puffer wird gespeichert", "SaveReplayBuffer" in [r for r,_ in p.sent])

    p=Probe(manifest, services); p.studio_mode=False
    await p._activate("preview_scene", {}, ctx_for("preview_scene", {}))
    check("ohne Studio-Modus kein Übergang", p.sent==[], str(p.sent))

    p=Probe(manifest, services); p.studio_mode=True
    await p._activate("preview_scene", {}, ctx_for("preview_scene", {}))
    check("mit Studio-Modus wird umgeschaltet",
          "TriggerStudioModeTransition" in [r for r,_ in p.sent])

    p=Probe(manifest, services); p.recording=False
    await p._activate("chapter_marker", {}, ctx_for("chapter_marker", {}))
    check("Kapitelmarke nur während Aufnahme", p.sent==[], str(p.sent))

    p=Probe(manifest, services); p.recording=True
    await p._activate("chapter_marker", {"name":"Boss"}, ctx_for("chapter_marker", {"name":"Boss"}))
    sent=dict((r,d) for r,d in p.sent)
    check("Kapitelmarke mit Namen", sent.get("CreateRecordChapter")=={"chapterName":"Boss"}, str(p.sent))

    print("\n== Push-to-Talk ==")
    p=Probe(manifest, services)
    c=ctx_for("mute", {"input":"Mic","mode":"push_to_talk"})
    await p.on_key_down("mute", c.settings, c)
    await p.on_key_up("mute", c.settings, c)
    muted=[d.get("inputMuted") for r,d in p.sent if r=="SetInputMute"]
    check("Drücken öffnet, Loslassen schließt", muted==[False,True], str(muted))

    print("\n== Medien: Abspielen/Pause wechselt ==")
    p=Probe(manifest, services); p._media_states["Clip"]="OBS_MEDIA_STATE_PLAYING"
    await p._activate("media", {"input":"Clip","action":"play_pause"},
                      ctx_for("media", {"input":"Clip","action":"play_pause"}))
    act=[d.get("mediaAction") for r,d in p.sent if r=="TriggerMediaInputAction"]
    check("läuft → Pause", act==["OBS_WEBSOCKET_MEDIA_INPUT_ACTION_PAUSE"], str(act))
    p=Probe(manifest, services); p._media_states["Clip"]="OBS_MEDIA_STATE_PAUSED"
    await p._activate("media", {"input":"Clip","action":"play_pause"},
                      ctx_for("media", {"input":"Clip","action":"play_pause"}))
    act=[d.get("mediaAction") for r,d in p.sent if r=="TriggerMediaInputAction"]
    check("pausiert → Abspielen", act==["OBS_WEBSOCKET_MEDIA_INPUT_ACTION_PLAY"], str(act))

    print("\n== Bestätigung beim Stoppen ==")
    p=Probe(manifest, services); p.streaming=True
    c=ctx_for("stream", {"confirm":True})
    await p._activate("stream", c.settings, c)
    check("erster Druck stoppt nicht", p.sent==[], str(p.sent))
    await p._activate("stream", c.settings, c)
    check("zweiter Druck stoppt", "ToggleStream" in [r for r,_ in p.sent])

    print("\n== Zustände ==")
    p=Probe(manifest, services)
    p.recording=True; p.record_paused=True
    check("Aufnahme pausiert", p.get_state("record", {}, ctx_for("record", {}))=="paused")
    p.connected=False
    check("ohne Verbindung 'offline'", p.get_state("scene", {}, ctx_for("scene", {}))=="offline")

    print("\n== Pause und Neuverbindung sind nicht aus ==")
    # OBS meldet in beiden Zuständen outputActive=false.
    class Client:
        def __init__(self): self.events = {}
        def register_event_callback(self, callback, event): self.events[event] = callback
    p=Probe(manifest, services); c=Client(); p._register_events(c)
    async def melde(event, zustand, aktiv):
        await c.events[event]({"outputActive": aktiv, "outputState": "OBS_WEBSOCKET_OUTPUT_"+zustand})
    await melde("RecordStateChanged", "STARTED", True)
    await melde("RecordStateChanged", "PAUSED", False)
    check("eine pausierte Aufnahme steht auf Pause",
          p.get_state("record", {}, ctx_for("record", {}))=="paused")
    await p._activate("record_pause", {}, ctx_for("record_pause", {}))
    check("und lässt sich fortsetzen", "ToggleRecordPause" in [r for r,_ in p.sent])
    await melde("RecordStateChanged", "STOPPED", False)
    check("gestoppt ist aus", p.get_state("record", {}, ctx_for("record", {}))=="off")

    await melde("StreamStateChanged", "STARTED", True)
    start=p.stream_started_at=p.stream_started_at-100
    await melde("StreamStateChanged", "RECONNECTING", False)
    check("beim Neuverbinden bleibt der Stream an", p.streaming)
    p.sent.clear(); s=ctx_for("stream", {"confirm":True})
    await p._activate("stream", s.settings, s)
    check("und das Stoppen fragt weiter nach", p.sent==[], str(p.sent))
    await melde("StreamStateChanged", "RECONNECTED", True)
    check("die Laufzeit zählt durch", p.stream_started_at==start)
    await melde("StreamStateChanged", "STOPPED", False)
    check("gestoppt ist aus", not p.streaming and p.stream_started_at is None)

    print("\n== Restzeit einer Medienquelle ==")
    p=Probe(manifest, services); s=ctx_for("media", {"input":"Clip","show_time":True})
    RESPONSES["GetMediaInputStatus"]={"mediaState":"OBS_MEDIA_STATE_PLAYING",
                                      "mediaDuration":200000,"mediaCursor":75000}
    await p.on_tick("media", s.settings, s)
    check("steht auf der Taste", p.get_label("media", s.settings, s)=="02:05",
          str(p.get_label("media", s.settings, s)))
    aus=ctx_for("media", {"input":"Clip"})
    check("nur wenn gewünscht", p.get_label("media", aus.settings, aus)=="Clip")
    RESPONSES["GetMediaInputStatus"]={"mediaState":"OBS_MEDIA_STATE_PLAYING",
                                      "mediaDuration":None,"mediaCursor":None}
    await p.on_tick("media", s.settings, s)
    check("ohne bekannte Dauer steht der Name da", p.get_label("media", s.settings, s)=="Clip")

    print("\n== Alte Zustände überleben den Wechsel der Sammlung nicht ==")
    p=Probe(manifest, services); c=Client(); p._register_events(c)
    p._filter_states[("Cam","Chroma")]=True; p._item_states[("Main","Cam")]=True
    p._mute_states["Mic"]=True
    await c.events["CurrentSceneCollectionChanged"]({"sceneCollectionName":"Neu"})
    check("alle Merker sind leer",
          not (p._filter_states or p._item_states or p._mute_states))

    print("\n== Falsches Passwort ==")
    await falsches_passwort()

    print()
    print("FEHLGESCHLAGEN: "+", ".join(FAILS) if FAILS else "Alle Prüfungen bestanden.")
    sys.exit(1 if FAILS else 0)

asyncio.run(main())
