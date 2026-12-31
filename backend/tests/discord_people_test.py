"""Checks "volume per person" of the Discord plugin against a fake client.

    cd backend
    ../.venv/bin/python tests/discord_people_test.py
"""
import _wache  # bricht ab, statt in die echte Config zu schreiben
_wache.sichere_umgebung()
import asyncio, io, json, pathlib, sys, urllib.request
PLUGIN_DIR = pathlib.Path(__file__).resolve().parents[2] / "plugin-sources" / "discord"
import _pluginlader  # noqa: E402
_pluginlader.ueberspringe_ohne(PLUGIN_DIR)
from PIL import Image, ImageDraw
from deckswitch import paths
from deckswitch.config import Appearance, Slot, default_config
from deckswitch.plugins.base import Manifest, Services, SlotContext
from deckswitch.plugins.loader import PluginRegistry
from deckswitch.services.icons import IconService
from deckswitch.services.render import RenderService
from _pluginlader import lade

dc = lade(PLUGIN_DIR)
OUT = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else None

FAILS = []
def check(name, ok, detail=""):
    print(("  ✔ " if ok else "  ✘ ") + name + (f"  ({detail})" if detail else ""))
    if not ok:
        FAILS.append(name)

class Runtime:
    registry = None
    _loop = None
    def request_redraw(self, ctx=None): pass
    def notify(self, *a, **k): pass

manifest = Manifest.model_validate(json.loads((PLUGIN_DIR / "manifest.json").read_text()))
runtime = Runtime()
icons = IconService()
services = Services(audio=None, icons=None, render=RenderService(icons),
                    runtime=runtime, config=default_config(), plugin_dir=PLUGIN_DIR)

# With the registry the pictures match those on the device.
registry = PluginRegistry()
registry.discover(lambda _: services,
                  search_paths=[(paths.BUILTIN_PLUGINS_DIR, True), (PLUGIN_DIR.parent, False)])
icons.bind_registry(registry)
runtime.registry = registry

def entry(uid, name, **more):
    return {"user": {"id": uid, "username": name.lower(), "global_name": name, "avatar": None},
            "nick": None, "mute": False, "voice_state": {}, **more,
            "volume": dc.to_amplitude(more.get("volume", 100))}

class FakeIpc:
    """Behaves like the client: knows channels, records what it is told."""
    connected = True
    user = {"id": "1"}
    def __init__(self):
        self.handlers, self.sent, self.subs = {}, [], set()
        self.channel, self.reject, self.gate, self.stuck = None, False, None, None
    def on_event(self, name, handler): self.handlers[name] = handler
    async def subscribe(self, event, args=None):
        self.subs.add((event, (args or {}).get("channel_id")))
    async def unsubscribe(self, event, args=None):
        self.subs.discard((event, (args or {}).get("channel_id")))
    async def close(self): pass
    async def command(self, cmd, args=None, **_):
        if cmd == "GET_SELECTED_VOICE_CHANNEL":
            return json.loads(json.dumps(self.channel)) if self.channel else {}
        self.sent.append((cmd, args))
        if self.gate is not None:
            await self.gate.wait()
        if self.reject:
            raise dc.DiscordRejected("no")
        if "volume" in args:
            return {**args, "volume": args["volume"] if self.stuck is None else self.stuck}
        return {}
    async def fire(self, event, data):
        result = self.handlers[event](data)
        if asyncio.iscoroutine(result):
            await result
        await settle()
    def watched(self):
        return {c for e, c in self.subs if e in dc.PERSON_EVENTS}

async def settle():
    for _ in range(30):
        await asyncio.sleep(0)

def ctx_for(settings, kind="dial", index=0, deck="A", appearance=None):
    slot = Slot(plugin_id="discord", action_id="user_volume", settings=settings,
                appearance=appearance or Appearance())
    return SlotContext(action_id="user_volume", settings=settings, appearance=slot.appearance,
                       input_type=kind, index=index, page_id="p", profile_id="pr",
                       size=(200, 100) if kind == "dial" else (120, 120),
                       services=services, slot=slot, deck_serial=deck)

async def connected(*people, channel="c1"):
    dc.PEOPLE_FILE.unlink(missing_ok=True)
    p = dc.DiscordPlugin(manifest, services)
    p.ipc, p.authenticated = FakeIpc(), True
    p.ipc.channel = {"id": channel, "voice_states": [entry("1", "Me"), *people]} if channel else None
    p._register_events(p.ipc)
    await p._refresh_people(p.ipc)
    await settle()
    return p, p.ipc

def names(p): return [x.name if x else None for x in p.people._places]

async def main():
    runtime._loop = asyncio.get_running_loop()
    U = "user_volume"

    print("== Who is there ==")
    p, ipc = await connected(entry("3", "Cleo"), entry("2", "Anton"))
    check("own user is left out, sorted by name", names(p) == ["Anton", "Cleo"], str(names(p)))
    check("subscribed to this channel", ipc.watched() == {"c1"} and len(ipc.subs) >= 3)
    await ipc.fire("VOICE_STATE_CREATE", entry("4", "Ada"))
    check("newcomer does not move the others", names(p) == ["Anton", "Cleo", "Ada"], str(names(p)))
    await ipc.fire("VOICE_STATE_DELETE", entry("2", "Anton"))
    check("the others keep their place on leaving", names(p) == [None, "Cleo", "Ada"], str(names(p)))
    await ipc.fire("VOICE_STATE_CREATE", entry("5", "Zoe"))
    check("next one takes the free place", names(p) == ["Zoe", "Cleo", "Ada"], str(names(p)))
    await ipc.fire("VOICE_STATE_UPDATE", entry("1", "Me"))
    check("own update is ignored", p.people.get("1") is None)
    await ipc.fire("VOICE_STATE_UPDATE", entry("5", "Zoe", nick="Zed", mute=True, volume=70))
    zed = p.people.at(1)
    check("nick, volume and mute are taken over", (zed.name, zed.volume, zed.muted) == ("Zed", 70, True))

    print("\n== Changing the channel ==")
    ipc.channel = {"id": "c2", "voice_states": [entry("9", "Nora")]}
    await ipc.fire("VOICE_CHANNEL_SELECT", {"channel_id": "c2"})
    check("only the new channel is watched", ipc.watched() == {"c2"}, str(ipc.watched()))
    check("people of the new channel", names(p) == ["Nora"], str(names(p)))
    ipc.channel = None
    await ipc.fire("VOICE_CHANNEL_SELECT", {"channel_id": None})
    check("left: nobody, nothing watched", not p.people.present() and not ipc.watched())
    check("left: state away", p.get_state(U, {}, ctx_for({})) == "away")

    print("\n== Turning ==")
    p, ipc = await connected(entry("2", "Anton"), entry("3", "Cleo"))
    fixed = {"person": "3", "step": 5}
    ipc.gate = asyncio.Event()
    for _ in range(4):
        await p.on_dial_rotate(U, fixed, 1, ctx_for(fixed))
    await settle()
    check("shown at once", p.people.get("3").volume == 120, str(p.people.get("3").volume))
    await ipc.fire("VOICE_STATE_UPDATE", entry("3", "Cleo", volume=105))
    check("late echo does not turn back", p.people.get("3").volume == 120)
    ipc.gate.set(); await settle()
    vols = [dc.to_slider(a["volume"]) for c, a in ipc.sent]
    check("only first and newest value sent", vols == [105, 120], str(vols))
    check("right command and person",
          {(c, a["user_id"]) for c, a in ipc.sent} == {("SET_USER_VOICE_SETTINGS", "3")})
    await p.on_dial_rotate(U, fixed, 99, ctx_for(fixed)); await settle()
    check("stops at 200", dc.to_slider(ipc.sent[-1][1]["volume"]) == 200 and ipc.sent[-1][1]["volume"] <= 200)
    n = len(ipc.sent)
    await p.on_dial_rotate(U, fixed, 1, ctx_for(fixed)); await settle()
    check("nothing sent beyond that", len(ipc.sent) == n)
    await p.on_dial_rotate(U, fixed, -99, ctx_for(fixed)); await settle()
    check("stops at 0", ipc.sent[-1][1]["volume"] == 0)
    p._volume_sent["3"] -= dc.ECHO_S + 1
    await ipc.fire("VOICE_STATE_UPDATE", entry("3", "Cleo", volume=60))
    check("later change made in Discord is shown", p.people.get("3").volume == 60)
    ipc.reject = True
    ipc.channel["voice_states"][2]["volume"] = dc.to_amplitude(60)
    await p.on_dial_rotate(U, fixed, 1, ctx_for(fixed)); await settle()
    check("rejected: back to the real value", p.people.get("3").volume == 60, str(p.people.get("3").volume))

    p, ipc = await connected(entry("2", "Anton"))
    ipc.stuck = 100
    s = {"person": "2"}
    await p.on_dial_rotate(U, s, 3, ctx_for(s)); await settle()
    check("shows what Discord answers, not what was turned", p.people.get("2").volume == 100)

    print("\n== Scale ==")
    pairs = {0: 0, 50: 14.3587, 100: 100, 150: 141.2538, 200: 199.5262}
    check("same curve as Discord's slider",
          all(abs(dc.to_amplitude(k) - v) < 0.001 for k, v in pairs.items()),
          str({k: dc.to_amplitude(k) for k in pairs}))
    check("every step survives there and back",
          all(dc.to_slider(dc.to_amplitude(n)) == n for n in range(201)))

    print("\n== Pressing and tapping ==")
    p, ipc = await connected(entry("2", "Anton"), entry("3", "Cleo"))
    a, b = ctx_for({}), ctx_for({}, index=1)
    check("browse starts with the first", p._person_for({}, a).name == "Anton")
    await p.on_dial_push(U, {}, a)
    check("push moves on, only on this dial",
          (p._person_for({}, a).name, p._person_for({}, b).name) == ("Cleo", "Anton"))
    check("push sends nothing", not ipc.sent)
    p.on_touch(U, {}, 10, 10, a); await settle()
    check("tap mutes the shown person",
          ipc.sent == [("SET_USER_VOICE_SETTINGS", {"user_id": "3", "mute": True})], str(ipc.sent))
    check("state muted", p.get_state(U, {}, a) == "muted")
    await p.on_dial_push(U, {}, a)
    check("wraps around", p._person_for({}, a).name == "Anton")
    ipc.sent.clear()
    place = {"person": "place:1"}
    p.on_touch(U, place, 10, 10, ctx_for(place)); await settle()
    check("tap does nothing on a fixed place", not ipc.sent)
    await p.on_dial_push(U, place, ctx_for(place))
    check("push mutes on a fixed place", ipc.sent[-1][1] == {"user_id": "2", "mute": True})
    for press, expected in [("louder", 105), ("quieter", 100), ("louder", 105), ("reset", 100)]:
        s = {"person": "2", "press": press}
        await p.on_key_down(U, s, ctx_for(s, "key")); await settle()
        check(f"key {press}", dc.to_slider(ipc.sent[-1][1]["volume"]) == expected, str(ipc.sent[-1][1]))
    told = []
    p.notify_info = told.append
    s = {"person": "place:7"}
    await p.on_key_down(U, s, ctx_for(s, "key"))
    check("empty place says so", len(told) == 1, str(told))

    print("\n== Choice and memory ==")
    await ipc.fire("VOICE_STATE_DELETE", entry("3", "Cleo"))
    options = p.get_dynamic_options("people")
    check("browse, 8 places, present, known",
          len(options) == 11 and options[0]["value"] == "" and options[-1] == {"value": "3", "label": "Cleo"},
          str(options[-2:]))
    check("names survive a restart", dc.People(dc.PEOPLE_FILE).known == {"2": "Anton", "3": "Cleo"})
    check("file only readable by the user", dc.PEOPLE_FILE.stat().st_mode & 0o777 == 0o600)

    print("\n== Profile pictures ==")
    asked = []
    real, urllib.request.urlopen = urllib.request.urlopen, (
        lambda request, timeout: asked.append(request.full_url) or io.BytesIO(b"png"))
    try:
        for avatar in ("abc", "abc", "def"):
            who = entry("2", "Anton")
            who["user"]["avatar"] = avatar
            await p._load_avatars([dc.parse(who)])
        bad = dc.parse({"user": {"id": "../x", "username": "x", "avatar": "abc"}})
        await p._load_avatars([bad])
    finally:
        urllib.request.urlopen = real
    check("each picture is fetched once", [u.split("?")[0] for u in asked] ==
          [f"https://cdn.discordapp.com/avatars/2/{h}.png" for h in ("abc", "def")], str(asked))
    check("a new picture replaces the old one",
          [f.name for f in dc.AVATAR_DIR.iterdir()] == ["2-def.png"] and
          p.avatars == {"2": dc.AVATAR_DIR / "2-def.png"})

    print("\n== Losing the connection ==")
    await p.teardown()
    check("nobody left, offline", not p.people.present() and p.get_state(U, {}, a) == "offline")

    print("\n== Rendering ==")
    p, ipc = await connected(entry("2", "Person 1", volume=130), entry("3", "Person 2", mute=True),
                             entry("4", "Someone With A Rather Long Name"))
    face = pathlib.Path(dc.PEOPLE_FILE).with_name("face.png")
    Image.linear_gradient("L").convert("RGB").save(face)
    p.avatars["2"] = face
    tiles = []
    for kind in ("dial", "key"):
        for s in ({"person": "2"}, {"person": "3"}, {"person": "place:5"}, {"person": "4"}):
            tiles.append(p.render(U, s, ctx_for(s, kind)))
    p.authenticated = False
    tiles.append(p.render(U, {"person": "3"}, ctx_for({"person": "3"}, "key")))
    check("all states render in the right size",
          [t.size for t in tiles] == [(200, 100)] * 4 + [(120, 120)] * 5)
    c = ctx_for({"person": "4"}, "key")
    short = dc._one_line("Someone With A Rather Long Name", c)
    check("long name stays on one line", short.endswith("…") and
          len(services.render._wrap(ImageDraw.Draw(tiles[0]), short,
                                    dc.load_font(c.appearance.label_size), c.size[0] - 6)) == 1, short)
    if OUT:
        sheet = Image.new("RGB", (850, 250), "#555555")
        for i, tile in enumerate(tiles):
            pos = (i * 210 + 5, 5) if i < 4 else ((i - 4) * 130 + 5, 115)
            sheet.paste(tile.convert("RGB"), pos)
        sheet.resize((1700, 500)).save(OUT)

    print()
    if FAILS:
        print(f"FAILED: {len(FAILS)}: {', '.join(FAILS)}")
        return 1
    print("All checks passed.")
    return 0

sys.exit(asyncio.run(main()))
