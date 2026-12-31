"""Systemwerte sammeln — für die Monitor-Kacheln.

Alles, was aus ``/proc`` und ``/sys`` kommt, ist praktisch umsonst (unter
0,1 ms gemessen) und wird bei jedem Aufruf frisch gelesen. Nur ``nvidia-smi``
ist ein Unterprozess und kostet gut 20 ms; der Wert wird deshalb
zwischengespeichert, sonst zahlten acht Kacheln denselben Preis achtmal pro
Sekunde.

Werte, die eine Rate sind (CPU-Auslastung, Netzdurchsatz), brauchen zwei
Messungen. Der letzte Stand bleibt deshalb hier liegen.
"""

from __future__ import annotations

import glob
import logging
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from deckswitch.plugins.base import plugin_text

log = logging.getLogger(__name__)

#: So lange gilt ein Wert von ``nvidia-smi`` als frisch.
GPU_TTL_S = 1.5
GPU_TIMEOUT_S = 4.0

#: Nach einem Fehlschlag von ``nvidia-smi`` wird so lange gewartet, bevor
#: es erneut gefragt wird. Die Pause verdoppelt sich bis zur Obergrenze;
#: ein einzelner Aussetzer (Treiber lädt noch, Zeitüberschreitung unter
#: Last) legt die Kachel so nicht für immer still.
GPU_RETRY_S = 10.0
GPU_RETRY_MAX_S = 300.0

#: So lange gilt „keine Temperatur gefunden", dann wird erneut gesucht.
#: Treiber wie ``nvme`` oder ``k10temp`` erscheinen manchmal erst nach dem
#: Start des Backends.
TEMP_REPROBE_S = 60.0

#: Mindestabstand zwischen zwei Messungen einer Rate. Tick, Zeichnen und
#: Beschriftung fragen kurz nacheinander; ohne Sperre käme beim zweiten
#: Aufruf eine Differenz über wenige Millisekunden heraus, also fast
#: immer null. Innerhalb dieses Abstands gilt der letzte Wert weiter.
RATE_MIN_S = 0.5

#: So lange gilt eine Messung des freien Platzes.
DISK_TTL_S = 2.0
#: So lange wartet die Kachel auf die allererste Messung.
DISK_FIRST_WAIT_S = 0.2
#: Antwortet ein Datenträger so lange nicht, gilt der letzte Wert nicht mehr.
DISK_HANG_S = 10.0

#: hwmon-Treiber, die die CPU-Temperatur liefern — in dieser Reihenfolge.
CPU_TEMP_DRIVERS = ("k10temp", "coretemp", "zenpower", "cpu_thermal")

DRM = Path("/sys/class/drm")
#: Hier steht je Karte ein Ordner, solange der NVIDIA-Treiber geladen ist.
NVIDIA_GPUS = Path("/proc/driver/nvidia/gpus")
AMD_VENDOR = "0x1002"
NET = Path("/sys/class/net")


#: Schnittstellen, deren Verkehr eine andere schon mitzählt: Tunnel laufen
#: über die Netzwerkkarte, Container über Brücken.
VIRTUAL_INTERFACES = ("lo", "veth", "br-", "docker", "virbr", "tun", "tap", "wg", "vnet",
                      "podman", "tailscale", "zt")


def _counts_twice(name: str) -> bool:
    # Brücke, Bündel, VLAN: Der Kernel verweist auf die Schnittstelle darunter.
    return name.startswith(VIRTUAL_INTERFACES) or any((NET / name).glob("lower_*"))


@dataclass
class Reading:
    """Ein Messwert samt Beschriftung."""

    value: float
    #: 0..1 für den Balken. ``None`` bei Werten ohne sinnvolle Obergrenze.
    fraction: float | None
    text: str
    available: bool = True


@dataclass
class _Disk:
    """Der letzte Stand eines Datenträgers und ob gerade gemessen wird."""

    reading: "Reading | None" = None
    at: float = 0.0
    running: bool = False
    started: float = 0.0
    lock: threading.Lock = field(default_factory=threading.Lock)
    done: threading.Event = field(default_factory=threading.Event)


@dataclass
class _Rate:
    """Merkt sich den letzten Zählerstand für Delta-Berechnungen."""

    last: float = 0.0
    at: float = 0.0
    ready: bool = False
    #: Zuletzt ausgerechneter Wert, gilt bis ``RATE_MIN_S`` vergangen ist.
    reading: "Reading | None" = None


class SystemInfo:
    #: Temperaturen in Fahrenheit statt Celsius ausgeben. Wird vom Plugin
    #: aus dessen Einstellungen gesetzt.
    fahrenheit: bool = False

    def __init__(self) -> None:
        self._cpu_prev: tuple[int, int] | None = None
        self._cpu_at = 0.0
        self._cpu_reading: Reading | None = None
        self._net: dict[str, _Rate] = {}
        self._disks: dict[str, _Disk] = {}
        self._gpu: dict[str, float] = {}
        self._gpu_at = 0.0
        #: Vor diesem Zeitpunkt (monotonic) wird ``nvidia-smi`` nicht gefragt.
        self._gpu_retry_at = 0.0
        self._gpu_pause = GPU_RETRY_S
        #: Treiber → (Pfad oder ``None``, wann gesucht).
        self._hwmon: dict[str, tuple[Path | None, float]] = {}

    # -- CPU ---------------------------------------------------------------

    def cpu_percent(self) -> Reading:
        """Auslastung seit dem letzten Aufruf.

        Der allererste Aufruf hat keine Vergleichsbasis und meldet 0 — nach
        einer Sekunde stimmt der Wert.
        """
        now = time.monotonic()
        if self._cpu_reading is not None and now - self._cpu_at < RATE_MIN_S:
            return self._cpu_reading
        try:
            fields = Path("/proc/stat").read_text().split("\n", 1)[0].split()[1:]
        except OSError:
            return Reading(0.0, None, "---", available=False)

        values = [int(v) for v in fields]
        idle = values[3] + (values[4] if len(values) > 4 else 0)
        total = sum(values)

        previous = self._cpu_prev
        self._cpu_prev = (idle, total)
        self._cpu_at = now
        if previous is None or total - previous[1] <= 0:
            reading = Reading(0.0, 0.0, "0 %")
        else:
            idle_delta = idle - previous[0]
            total_delta = total - previous[1]
            percent = max(0.0, min(100.0, (1 - idle_delta / total_delta) * 100))
            reading = Reading(percent, percent / 100, f"{percent:.0f} %")
        self._cpu_reading = reading
        return reading

    def cpu_temp(self) -> Reading:
        return self._temp(CPU_TEMP_DRIVERS, ceiling=95)

    # -- Speicher ----------------------------------------------------------

    def memory(self) -> Reading:
        info = self._meminfo()
        total = info.get("MemTotal", 0)
        available = info.get("MemAvailable", 0)
        if not total:
            return Reading(0.0, None, "---", available=False)
        used = total - available
        percent = used / total * 100
        return Reading(percent, percent / 100, f"{used / 1024 / 1024:.1f} GB")

    def swap(self) -> Reading:
        info = self._meminfo()
        total = info.get("SwapTotal", 0)
        if not total:
            return Reading(0.0, 0.0, _t("sysinfo.aus"))
        used = total - info.get("SwapFree", 0)
        percent = used / total * 100
        return Reading(percent, percent / 100, f"{used / 1024 / 1024:.1f} GB")

    def _meminfo(self) -> dict[str, int]:
        try:
            lines = Path("/proc/meminfo").read_text().splitlines()
        except OSError:
            return {}
        result = {}
        for line in lines:
            name, _, rest = line.partition(":")
            parts = rest.split()
            if parts:
                result[name] = int(parts[0])  # kB
        return result

    # -- GPU ---------------------------------------------------------------

    def gpu(self, field_name: str) -> Reading:
        """``utilization``, ``temperature`` oder ``memory`` der Grafikkarte."""
        values = self._gpu_values()
        if not values:
            return Reading(0.0, None, "---", available=False)

        # Jedes Feld zählt für sich. Meldet der Treiber für eines
        # ``[N/A]``, bleiben die anderen Kacheln trotzdem gefüllt.
        wanted = {
            "temperature": "temperature.gpu",
            "memory": "memory.used",
        }.get(field_name, "utilization.gpu")
        if wanted not in values:
            return Reading(0.0, None, "---", available=False)

        if field_name == "temperature":
            celsius = values.get("temperature.gpu", 0.0)
            # Der Balken rechnet weiter in Celsius — 90 °C sind 90 °C, egal
            # in welcher Einheit die Zahl daneben steht.
            return Reading(celsius, min(1.0, celsius / 95), self._temperature(celsius))
        if field_name == "memory":
            used = values.get("memory.used", 0.0)
            total = values.get("memory.total", 0.0)
            fraction = min(1.0, used / total) if total > 0 else None
            return Reading(used, fraction, f"{used / 1024:.1f} GB")
        value = values.get("utilization.gpu", 0.0)
        return Reading(value, value / 100, f"{value:.0f} %")

    def _gpu_values(self) -> dict[str, float]:
        now = time.monotonic()
        if self._gpu and now - self._gpu_at < GPU_TTL_S:
            return self._gpu

        # Mit geladenem NVIDIA-Treiber zählt nur dessen Karte. Sonst spränge
        # die Kachel bei einem Aussetzer von nvidia-smi auf die Grafik im
        # Prozessor um.
        if not any(NVIDIA_GPUS.glob("*")):
            card = find_amd_card()
            if card is not None:
                self._gpu = read_amd_card(card)
                self._gpu_at = now
                return self._gpu

        if now < self._gpu_retry_at:
            return {}

        query = "utilization.gpu,temperature.gpu,memory.used,memory.total"
        try:
            result = subprocess.run(
                ["nvidia-smi", f"--query-gpu={query}", "--format=csv,noheader,nounits"],
                capture_output=True,
                text=True,
                timeout=GPU_TIMEOUT_S,
            )
        except FileNotFoundError:
            # Kein nvidia-smi: Das ändert sich selten. Die längste Pause
            # gleich, statt jede Sekunde einen Unterprozess zu versuchen.
            return self._gpu_fehlschlag(now, GPU_RETRY_MAX_S)
        except (OSError, subprocess.SubprocessError):
            return self._gpu_fehlschlag(now)

        line = result.stdout.strip().splitlines()
        if result.returncode != 0 or not line:
            return self._gpu_fehlschlag(now)

        values = parse_gpu_line(query.split(","), line[0])
        if not values:
            return self._gpu_fehlschlag(now)
        self._gpu = values
        self._gpu_at = now
        self._gpu_retry_at = 0.0
        self._gpu_pause = GPU_RETRY_S
        return self._gpu

    def _gpu_fehlschlag(self, now: float, pause: float | None = None) -> dict[str, float]:
        """Merkt sich den Fehlschlag und wann es wieder versucht wird."""
        pause = self._gpu_pause if pause is None else pause
        self._gpu = {}
        self._gpu_retry_at = now + pause
        self._gpu_pause = min(max(pause, self._gpu_pause) * 2, GPU_RETRY_MAX_S)
        return {}

    # -- Datenträger und Netz ---------------------------------------------

    def nvme_temp(self) -> Reading:
        return self._temp(("nvme",), ceiling=80)

    def disk_usage(self, path: str = "/") -> Reading:
        """Freier Platz. Gemessen wird im Hintergrund, hier steht der letzte Stand.

        Ist der Server eines Netzlaufwerks weg, kehrt die Abfrage nicht
        zurück. Im Vordergrund hielte sie das ganze Deck an.
        """
        path = path or "/"
        disk = self._disks.setdefault(path, _Disk())
        now = time.monotonic()
        with disk.lock:
            if not disk.running and (disk.reading is None or now - disk.at >= DISK_TTL_S):
                disk.running, disk.started = True, now
                disk.done.clear()
                threading.Thread(target=self._measure_disk, args=(path, disk),
                                 name="disk-usage", daemon=True).start()
                first = disk.reading is None
            else:
                first = False
        if first:
            disk.done.wait(DISK_FIRST_WAIT_S)
        if disk.reading is None:
            return Reading(0.0, None, "…", available=False)
        if disk.running and now - disk.started > DISK_HANG_S:
            return Reading(0.0, None, "---", available=False)
        return disk.reading

    def _measure_disk(self, path: str, disk: "_Disk") -> None:
        try:
            reading = self._read_disk(path)
        except Exception:
            log.exception("Freier Platz von '%s' nicht lesbar", path)
            reading = Reading(0.0, None, "---", available=False)
        with disk.lock:
            disk.reading, disk.at, disk.running = reading, time.monotonic(), False
        disk.done.set()

    @staticmethod
    def _read_disk(path: str) -> Reading:
        try:
            usage = shutil.disk_usage(path)
        except OSError:
            return Reading(0.0, None, "---", available=False)
        # Pseudo-Dateisysteme wie /proc melden eine Größe von null.
        if usage.total <= 0:
            return Reading(0.0, None, "---", available=False)
        percent = usage.used / usage.total * 100
        return Reading(percent, percent / 100, _t("sysinfo.frei", wert=f"{usage.free / 1024**3:.0f}"))

    def network(self, interface: str, direction: str) -> Reading:
        """Durchsatz in Byte/s. ``interface`` leer = alle zusammen."""
        try:
            lines = Path("/proc/net/dev").read_text().splitlines()[2:]
        except OSError:
            return Reading(0.0, None, "---", available=False)

        key = f"{interface or '*'}:{direction}"
        rate = self._net.setdefault(key, _Rate())
        now = time.monotonic()
        if rate.reading is not None and now - rate.at < RATE_MIN_S:
            return rate.reading

        total = 0
        for line in lines:
            name, _, rest = line.partition(":")
            name = name.strip()
            if name != interface if interface else _counts_twice(name):
                continue
            fields = rest.split()
            if len(fields) < 9:
                continue
            total += int(fields[0] if direction == "down" else fields[8])

        elapsed = now - rate.at
        previous, rate.last, rate.at = rate.last, total, now

        if not rate.ready:
            rate.ready = True
            rate.reading = Reading(0.0, 0.0, _bytes_per_second(0))
            return rate.reading

        per_second = max(0.0, (total - previous) / elapsed) if elapsed > 0 else 0.0
        # Balken relativ zu 100 MB/s — reicht für Gigabit und darüber
        # verhält es sich wie ein Vollausschlag.
        rate.reading = Reading(per_second, min(1.0, per_second / 100e6),
                               _bytes_per_second(per_second))
        return rate.reading

    def interfaces(self) -> list[str]:
        """Echte Schnittstellen — ohne Loopback und Container-Beiwerk.

        Docker-Brücken und die ``veth``-Hälften laufender Container stehen
        sonst zu Dutzenden in der Auswahl und verdecken die zwei, die man
        wirklich meint.
        """
        try:
            lines = Path("/proc/net/dev").read_text().splitlines()[2:]
        except OSError:
            return []
        names = [line.partition(":")[0].strip() for line in lines]
        return [
            n
            for n in names
            if n
            and n != "lo"
            and not n.startswith(("veth", "br-", "docker", "virbr", "tun", "tap"))
        ]

    # -- Temperaturen ------------------------------------------------------

    def _temp(self, drivers: tuple[str, ...], ceiling: int) -> Reading:
        path = self._temp_path(drivers)
        reading = self._read_temp(path, ceiling=ceiling)
        if path is not None and not reading.available:
            # Der Sensor ist verschwunden (Treiber neu geladen, hwmon-Nummer
            # gewechselt). Beim nächsten Mal neu suchen.
            self._hwmon.pop(drivers[0], None)
        return reading

    def _temp_path(self, drivers: tuple[str, ...]) -> Path | None:
        key = drivers[0]
        cached = self._hwmon.get(key)
        if cached is not None:
            path, found_at = cached
            if path is not None or time.monotonic() - found_at < TEMP_REPROBE_S:
                return path

        for wanted in drivers:
            for name_file in sorted(glob.glob("/sys/class/hwmon/hwmon*/name")):
                try:
                    if Path(name_file).read_text().strip() != wanted:
                        continue
                except OSError:
                    continue
                for candidate in sorted(Path(name_file).parent.glob("temp*_input")):
                    self._hwmon[key] = (candidate, time.monotonic())
                    return candidate
        self._hwmon[key] = (None, time.monotonic())
        return None

    def _read_temp(self, path: Path | None, ceiling: int) -> Reading:
        if path is None:
            return Reading(0.0, None, "---", available=False)
        try:
            millidegrees = int(path.read_text().strip())
        except (OSError, ValueError):
            return Reading(0.0, None, "---", available=False)
        celsius = millidegrees / 1000
        return Reading(celsius, min(1.0, celsius / ceiling), self._temperature(celsius))


    def _temperature(self, celsius: float) -> str:
        if self.fahrenheit:
            return f"{celsius * 9 / 5 + 32:.0f} °F"
        return f"{celsius:.0f} °C"


def _t(schluessel: str, **werte) -> str:
    return plugin_text(Path(__file__).resolve().parent, "system", schluessel, werte)


def _read_int(path: Path) -> int | None:
    try:
        return int(path.read_text().strip())
    except (OSError, ValueError):
        return None


def find_amd_card() -> Path | None:
    """Die AMD-Karte mit dem meisten Speicher, gemessen über ``amdgpu``."""
    cards = []
    for vendor in DRM.glob("card*/device/vendor"):
        device = vendor.parent
        try:
            if vendor.read_text().strip() != AMD_VENDOR:
                continue
        except OSError:
            continue
        if (device / "gpu_busy_percent").exists():
            cards.append((_read_int(device / "mem_info_vram_total") or 0, device))
    return max(cards, default=(0, None))[1]


def read_amd_card(device: Path) -> dict[str, float]:
    """Messwerte unter denselben Namen wie bei ``nvidia-smi``, Speicher in MiB."""
    try:
        # Schläft die Karte (Laptop mit zwei Grafikchips), würde das Lesen
        # sie wecken.
        if (device / "power" / "runtime_status").read_text().strip() == "suspended":
            return {}
    except OSError:
        pass
    raw = {
        "utilization.gpu": (_read_int(device / "gpu_busy_percent"), 1),
        "memory.used": (_read_int(device / "mem_info_vram_used"), 1024**2),
        "memory.total": (_read_int(device / "mem_info_vram_total"), 1024**2),
    }
    for path in device.glob("hwmon/hwmon*/temp1_input"):
        raw["temperature.gpu"] = (_read_int(path), 1000)
    return {name: value / divisor for name, (value, divisor) in raw.items() if value is not None}


def parse_gpu_line(fields: list[str], line: str) -> dict[str, float]:
    """Eine Zeile von ``nvidia-smi --format=csv,noheader,nounits``.

    Felder, die keine Zahl sind (``[N/A]``, ``[Not Supported]``), fehlen im
    Ergebnis. Die übrigen bleiben nutzbar.
    """
    values: dict[str, float] = {}
    for name, raw in zip(fields, (p.strip() for p in line.split(","))):
        try:
            values[name] = float(raw)
        except ValueError:
            continue
    return values


def _bytes_per_second(value: float) -> str:
    for unit, factor in (("GB/s", 1e9), ("MB/s", 1e6), ("kB/s", 1e3)):
        if value >= factor:
            return f"{value / factor:.1f} {unit}"
    return f"{value:.0f} B/s"
