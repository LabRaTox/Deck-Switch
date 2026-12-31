"""Prüft das Systemmonitor-Plugin.

Die Messung läuft gegen nachgebaute ``/proc``- und ``/sys``-Bäume mit
bekannten Zählerständen und von Hand gestellter Uhr. Nur so lässt sich
nachrechnen, ob Raten und Anteile stimmen.

Aufruf:

    cd backend
    d=$(mktemp -d); env XDG_CONFIG_HOME=$d XDG_DATA_HOME=$d \\
        ../.venv/bin/python tests/system_monitor_test.py
"""
import _wache  # bricht ab, statt in die echte Config zu schreiben
_wache.sichere_umgebung()

import json
import pathlib
import re
import sys
import tempfile

PLUGIN_DIR = pathlib.Path(__file__).resolve().parents[2] / "plugin-sources" / "system-monitor"
import _pluginlader  # noqa: E402
_pluginlader.ueberspringe_ohne(PLUGIN_DIR)

from deckswitch import texte  # noqa: E402
from deckswitch.config import Slot, default_config  # noqa: E402
from deckswitch.plugins.base import Manifest, Services, SlotContext  # noqa: E402
from deckswitch.services.icons import IconService  # noqa: E402
from deckswitch.services.render import RenderService  # noqa: E402

module = _pluginlader.lade(PLUGIN_DIR)
gpu = _pluginlader.nachbar(module, "gpu")
sensors = _pluginlader.nachbar(module, "sensors")
history = _pluginlader.nachbar(module, "history")
drawing = _pluginlader.nachbar(module, "drawing")
language = ["de"]
texte.verbinde_sprache(lambda: language[0])

FAILS = []


def check(name, condition, detail=""):
    print(f"  {'✔' if condition else '✘'} {name}" + (f"  ({detail})" if detail else ""))
    if not condition:
        FAILS.append(name)


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


class Computer:
    """Ein nachgebauter Rechner mit AMD-Karte und einem Laufwerk."""

    def __init__(self):
        self.root = pathlib.Path(tempfile.mkdtemp())
        self.proc, self.sys = self.root / "proc", self.root / "sys"
        self.pci = self.sys / "bus/pci/devices"
        self.clock = Clock()
        self.cpu(0, 0)
        self.net(0, 0)
        self.disk(0, 0, 0)
        write(self.proc / "meminfo", "MemTotal: 1000 kB\nMemAvailable: 250 kB\n"
                                     "SwapTotal: 0 kB\nSwapFree: 0 kB\n")
        write(self.proc / "self/mounts",
              "/dev/sda1 / ext4 rw 0 0\n/dev/sda2 /mnt/My\\040Disk ext4 rw 0 0\n"
              "/dev/sda2 /mnt/My\\040Disk/deep ext4 rw 0 0\nproc /proc proc rw 0 0\n"
              "nas:/x /nas nfs4 rw 0 0\n")
        write(self.sys / "block/sda/device/model", "Disk Model\n")
        (self.sys / "block/loop0").mkdir(parents=True)
        hwmon = self.sys / "class/hwmon/hwmon3"
        write(hwmon / "name", "k10temp\n")
        write(hwmon / "temp1_input", "55000\n")
        write(hwmon / "temp1_label", "Tctl\n")
        write(hwmon / "fan1_input", "1200\n")
        write(hwmon / "power1_input", "65000000\n")
        card = self.pci / "0000:03:00.0"
        write(card / "vendor", "0x1002\n")
        write(card / "gpu_busy_percent", "42\n")
        write(card / "mem_info_vram_used", str(2 * 1024**3))
        write(card / "mem_info_vram_total", str(8 * 1024**3))
        write(card / "device", "0x744c\n")
        write(card / "revision", "0xc8\n")
        for name, text in {
            "temp1_input": 61000, "temp1_label": "edge", "temp2_input": 74000, "temp2_label": "junction",
            "temp3_input": 68000, "temp3_label": "mem", "power1_average": 210_000_000,
            "freq1_input": 2_400_000_000, "freq1_label": "sclk", "freq2_input": 1_250_000_000,
            "freq2_label": "mclk", "pwm1": 102, "pwm1_max": 255, "fan1_input": 1500,
        }.items():
            write(card / "hwmon/hwmon9" / name, f"{text}\n")
        write(self.root / "amdgpu.ids", "# List\n1.0.0\n744C,\tCC,\tAMD Radeon RX 7900 XT\n"
                                        "744C,\tC8,\tAMD Radeon RX 7900 XTX\n")
        (self.sys / "class/drm/card1").mkdir(parents=True)
        (self.sys / "class/drm/card1/device").symlink_to(card)

    def cpu(self, busy, idle):
        write(self.proc / "stat", f"cpu {busy} 0 0 {idle} 0 0 0 0 {busy} 0\n")

    def net(self, down, up):
        write(self.proc / "net/dev", "a\nb\n"
              f"  eth0: {down} 0 0 0 0 0 0 0 {up} 0 0 0 0 0 0 0\n"
              "    lo: 999999 0 0 0 0 0 0 0 999999 0 0 0 0 0 0 0\n"
              " veth1: 999999 0 0 0 0 0 0 0 999999 0 0 0 0 0 0 0\n")

    def disk(self, read, write_, busy_ms):
        write(self.proc / "diskstats",
              f" 8 0 sda 1 0 {read // 512} 0 1 0 {write_ // 512} 0 0 {busy_ms} 0\n"
              " 7 0 loop0 1 0 99999 0 1 0 99999 0 0 99999 0\n")

    def sensors(self):
        reader = gpu.GpuReader(self.sys / "class/drm", self.pci, self.root / "amdgpu.ids")
        return sensors.Sensors(self.proc, self.sys, reader, self.clock)


def close(a, b):
    return abs(a - b) < 0.01


def test_sensors():
    print("\n== Sensors ==")
    pc = Computer()
    s = pc.sensors()
    first = {k: s.read(k) for k in ("cpu", "net:", "io:")}
    check("rates need two readings", all(not v.ok and v.reason == "starting" for v in first.values()))
    pc.clock.now += 2
    pc.cpu(50, 150)
    pc.net(4_000_000, 1_000_000)
    pc.disk(2_048_000, 1_024_000, 500)
    cpu = s.read("cpu")
    check("CPU usage, guest time not counted twice", close(cpu.value, 25), cpu.value)
    check("CPU brings its temperature", cpu.extra == {"temp": 55.0})
    dev = pc.proc / "net/dev"
    dev.write_text(dev.read_text() + "   br0: 999999 0 0 0 0 0 0 0 999999 0 0 0 0 0 0 0\n")
    (pc.sys / "class/net/br0/lower_eth0").mkdir(parents=True)
    net = s.read("net:")
    check("network per second, without lo and veth", close(net.value, 2e6) and close(net.extra["up"], 5e5))
    check("a bridge can still be chosen",
          "br0" in s.interfaces() and s.read("net:br0").reason == "starting")
    io = s.read("io:")
    check("disk activity and speed", close(io.value, 25) and close(io.extra["read"], 1_024_000)
          and close(io.extra["write"], 512_000), str(io))
    pc.clock.now += 1
    pc.net(0, 0)
    check("a counter that restarts gives no negative rate", s.read("net:").value == 0)
    check("memory counts what is not available", close(s.read("ram").value, 75))
    check("no swap means no reading", not s.read("swap").ok)
    check("mounts: local, once per device, spaces decoded", s.mounts() == ["/", "/mnt/My Disk"],
          str(s.mounts()))
    check("disks without loop devices", s.disks() == [("sda", "Disk Model")])
    check("unknown sources do not raise", not s.read("nonsense:x").ok and not s.read("disk:/gone").ok
          and not s.read("net:gone0").ok and not s.read("sensor:").ok)

    print("\n== GPU and sensors ==")
    s.begin_round()
    check("AMD usage and temperature", s.read("gpu:").value == 42 and s.read("gpu:").extra["temp"] == 61)
    check("AMD memory", close(s.read("vram:").value, 25))
    card = pc.pci / "0000:03:00.0"
    own = lambda name: s.read(f"sensor:gpu@0000:03:00.0/{name}")
    names = ("power", "fan", "clock", "hotspot", "vram_temp", "vram_clock")
    check("AMD single readings", [(own(n).value, own(n).unit) for n in names]
          == [(210, "watt"), (40, "percent"), (2400, "mhz"), (74, "temp"), (68, "temp"), (1250, "mhz")],
          str([own(n) for n in names]))
    check("all of them are offered", [k for k, _, _ in s.list_sensors() if k.startswith("gpu@")]
          == [f"gpu@0000:03:00.0/{n}" for n in names])
    check("the product name needs the right revision", s.gpus()[0].name == "AMD Radeon RX 7900 XTX",
          s.gpus()[0].name)
    write(card / "hwmon/hwmon9/fan1_input", "0\n")
    s.begin_round()
    check("a stopped fan is at 0 %", own("fan").value == 0)
    for name in ("pwm1", "pwm1_max", "fan1_input", "temp2_label", "temp3_label", "freq2_label", "power1_average"):
        (card / "hwmon/hwmon9" / name).unlink()
    write(card / "hwmon/hwmon9/power1_input", "20000000\n")
    write(card / "revision", "0xff\n")
    pc.clock.now += 60
    s.begin_round()
    check("graphics in the processor offer only what they have",
          s.gpus()[0].sensors == ("power", "clock") and own("power").value == 20 and not own("fan").ok)
    check("an unknown card goes by its address", s.gpus()[0].name == "AMD (0000:03:00.0)")
    write(card / "power/runtime_status", "suspended\n")
    s.begin_round()
    check("a sleeping card is left alone", s.read("gpu:").reason == "asleep")
    check("a card that is gone gives no reading", not s.read("gpu:0000:99:00.0").ok)
    keys = {k: label for k, _, label in s.list_sensors()}
    check("sensors with labels", keys.get("k10temp@/temp1") == "Tctl", str(keys))
    check("units", (s.read("sensor:k10temp@/fan1").value, s.read("sensor:k10temp@/power1").value)
          == (1200, 65))
    (pc.sys / "class/hwmon/hwmon3").rename(pc.sys / "class/hwmon/hwmon7")
    s.read("sensor:k10temp@/temp1")
    pc.clock.now += 60
    check("a sensor is found again under a new number", s.read("sensor:k10temp@/temp1").value == 55)
    s.read("cpu_temp")
    check("the CPU temperature too, one reading later", s.read("cpu_temp").value == 55)


def test_history():
    print("\n== History ==")
    pc = Computer()
    h = history.History(pc.sensors(), pc.clock)
    check("nothing visible, nothing measured", h.measure() == 0)
    for step in range(70):
        h.want("net:")
        pc.net(step * 1000, 0)
        h.measure()
        pc.clock.now += 1
    check("one minute is kept", len(h.snapshot("net:").values) == 60)
    pc.clock.now += 30
    check("measuring goes on for a while after paging", h.measure() == 1)
    pc.clock.now += 40
    check("then it stops", h.measure() == 0 and h.snapshot("net:").values == [])
    h.want("net:")
    h.measure()
    check("after a pause it starts fresh", h.snapshot("net:").sample.reason == "starting")


class Runtime:
    def __init__(self):
        self.redraws = 0

    def request_redraw(self, ctx=None):
        self.redraws += 1

    def notify(self, *args, **extra):
        pass


def make_plugin(pc):
    manifest = Manifest.model_validate(json.loads((PLUGIN_DIR / "manifest.json").read_text("utf-8")))
    icons = IconService(None)
    services = Services(audio=None, icons=icons, render=RenderService(icons), runtime=Runtime(),
                        config=default_config(), plugin_dir=PLUGIN_DIR)
    plugin = module.SystemMonitorPlugin(manifest, services)
    plugin.sensors = pc.sensors()
    plugin.history = history.History(plugin.sensors, pc.clock)
    return plugin


def context(plugin, action, settings, kind="key", index=0, size=None):
    profile = next(iter(plugin.services.config.profiles.values()))
    page = profile.root_page()
    slot = Slot(plugin_id="system-monitor", action_id=action, settings=settings)
    if kind == "dial":
        page.dials[index] = slot
    size = size or {"key": (120, 120), "dial": (200, 100), "infobar": (248, 58)}[kind]
    return SlotContext(action_id=action, settings=settings, appearance=slot.appearance,
                       input_type=kind, index=index, page_id=page.id, profile_id=profile.id,
                       size=size, services=plugin.services, slot=slot)


def test_plugin():
    print("\n== Tiles ==")
    pc = Computer()
    p = make_plugin(pc)
    manifest = p.manifest
    cases = {"disk": {"mount": "/"}, "sensor": {"sensor": "k10temp@/temp1"}}
    for step in range(3):
        for action in manifest.actions:
            settings = cases.get(action.id, {})
            p.render(action.id, settings, context(p, action.id, settings))
        pc.cpu(step * 95, step * 5)
        pc.net(step * 3_000_000, step * 1000)
        p.history.measure()
        pc.clock.now += 1
    broken = []
    for action in manifest.actions:
        for look in drawing.LOOKS:
            for kind, size in (("key", None), ("dial", None), ("infobar", None), ("key", (48, 48)),
                               ("key", (72, 72)), ("dial", (90, 45))):
                settings = {**cases.get(action.id, {}), "look": look, "flash": True}
                ctx = context(p, action.id, settings, kind, 0, size)
                image = p.render(action.id, settings, ctx)
                if image.size != ctx.size:
                    broken.append((action.id, look, kind, image.size))
    check("every action in every look and size", not broken, str(broken))

    def tile(action, **settings):
        return p.tiles(action, settings, context(p, action, settings))[0]

    check("CPU at 95 % is critical", tile("cpu").level == drawing.CRITICAL, tile("cpu").value)
    check("own thresholds win", tile("cpu", warn=0, critical=0).level == drawing.OK
          and tile("cpu", warn=90, critical=99).level == drawing.WARN)
    check("no flashing unless asked for", not tile("cpu").lit)
    check("download in MB/s with a comma", (tile("network").value, tile("network").unit) == ("3,0", "MB/s"),
          tile("network").value)
    check("line speed sets full scale", close(tile("network", line_speed=48).fraction, 0.5))
    p.plugin_config.update(rate_unit="bits", temperature_unit="fahrenheit", look="ring", color="lime")
    language[0] = "en"
    check("bits, Fahrenheit and English", (tile("network").value, tile("network").unit) == ("24.0", "Mbit/s")
          and tile("sensor", sensor="k10temp@/temp1").unit == "°F")
    check("look and color for all tiles", p.look({}) == "ring" and tile("gpu").color == module.COLORS["lime"])
    check("a tile can differ", p.look({"look": "solid"}) == "solid"
          and tile("gpu", color="auto").color == module.COLORS["pink"])
    language[0] = "de"
    p.plugin_config.clear()
    check("999.6 kB/s becomes 1 MB/s", p.rate(999_600) == ("1,0", "MB/s"), str(p.rate(999_600)))
    check("a missing reading says so", tile("sensor", sensor="gone@/temp1").value == "--")

    print("\n== Input ==")
    settings = {"mount": "/"}
    ctx = context(p, "disk", settings)
    p.on_key_down("disk", settings, ctx)
    check("a press shows the next drive", p.source("disk", settings, ctx) == "disk:/mnt/My Disk")
    p.on_key_down("disk", settings, ctx)
    check("and comes round again", p.source("disk", settings, ctx) == "disk:/")
    opened = []
    p._open_monitor = lambda: opened.append(1)
    p.on_key_down("cpu", {}, context(p, "cpu", {}))
    p.on_key_down("cpu", {"press": "none"}, context(p, "cpu", {"press": "none"}))
    check("a press opens the system monitor, unless turned off", opened == [1])
    ctx = context(p, "cpu", {}, "dial")
    seen = [p.source("cpu", {}, ctx)]
    for _ in range(len(p._overview("cpu"))):
        p.on_dial_rotate("cpu", {}, 1, ctx)
        seen.append(p.source("cpu", {}, ctx))
    check("turning runs through all readings and back", seen[0] == seen[-1] == "cpu"
          and len(set(seen)) == len(seen) - 1, str(seen))
    p.on_dial_rotate("cpu", {}, -1, ctx)
    check("the other way as well", p.source("cpu", {}, ctx) == seen[-2])

    print("\n== Joined dials ==")
    p._chosen.clear()
    joined = {"join": True}
    dials = [context(p, "cpu", dict(joined), "dial", i) for i in range(3)]
    context(p, "gpu", dict(joined), "dial", 3)
    check("three equal neighbors belong together",
          [p._group("cpu", joined, c) for c in dials] == [(0, 3)] * 3)
    p.on_dial_rotate("cpu", joined, 1, dials[2])
    check("turning one turns all", len({p.source("cpu", joined, c) for c in dials}) == 1
          and p.source("cpu", joined, dials[0]) != "cpu")
    parts = [p.render("cpu", joined, c) for c in dials]
    check("each dial keeps its own size", {i.size for i in parts} == {(200, 100)})

    print("\n== Redraw ==")
    settings = {"look": "ring"}
    ctx = context(p, "memory", settings)
    before = p.services.runtime.redraws
    for _ in range(5):
        ctx.scratch["drawn_at"] = 0
        p.on_tick("memory", settings, ctx)
    check("an unchanged tile is drawn once", p.services.runtime.redraws == before + 1)


def test_texts():
    print("\n== Texts ==")
    de, en = (json.loads((PLUGIN_DIR / f"locales/{c}.json").read_text("utf-8")) for c in ("de", "en"))
    check("both languages have the same keys", de.keys() == en.keys())
    fields = lambda t: set(re.findall(r"{(\w+)}", t))
    check("and the same placeholders", all(fields(de[k]) == fields(en[k]) for k in de))
    source = (PLUGIN_DIR / "plugin.py").read_text("utf-8")
    used = set(re.findall(r'self\.t\("([\w.]+)"', source))
    check("every key used in the code exists", used <= de.keys(), str(used - de.keys()))
    check("no long dash in visible texts", "—" not in json.dumps([de, en], ensure_ascii=False)
          + (PLUGIN_DIR / "manifest.json").read_text("utf-8"))


test_sensors()
test_history()
test_plugin()
test_texts()
print(f"\n{len(FAILS)} failed" if FAILS else "\nAll good")
sys.exit(1 if FAILS else 0)
