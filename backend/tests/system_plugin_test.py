"""Prüft, was das System-Plugin aus der Ausgabe fremder Programme liest.

``ddcutil``, ``nvidia-smi`` und ``pgrep`` laufen hier nicht: An ihrer Stelle
steht eine Attrappe mit Ausgaben, wie sie die echten Programme liefern. So
bleiben Monitorhelligkeit und Prozesse unberührt, und Fälle wie ein
ungültiger Monitor oder ein ``[N/A]`` lassen sich gezielt nachstellen.

Aufruf:

    cd backend
    d=$(mktemp -d)
    env XDG_CONFIG_HOME=$d XDG_DATA_HOME=$d ../.venv/bin/python tests/system_plugin_test.py
"""
import _wache  # bricht ab, statt in die echte Config zu schreiben
_wache.sichere_umgebung()

import asyncio
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins"))

from system import ddc, sysinfo  # noqa: E402
from system import plugin as system_plugin  # noqa: E402

FAILS = []


def check(n, c, d=""):
    print(("  ✔ " if c else "  ✘ ") + n + (f"  ({d})" if d else ""))
    if not c:
        FAILS.append(n)


def antwort(stdout="", returncode=0, stderr=""):
    return SimpleNamespace(stdout=stdout, stderr=stderr, returncode=returncode)


# ==========================================================================
print("ddcutil detect")
MIT_UNGUELTIGEM = """Invalid display
   I2C bus:          /dev/i2c-1
   DRM connector:    card0-eDP-1
   Monitor:          BOE:0x0BCA:

Display 1
   I2C bus:          /dev/i2c-3
   DRM connector:    card1-HDMI-A-1
   Monitor:          HKC:24E4:0000000000001

Display 2
   I2C bus:          /dev/i2c-6
   DRM connector:    card1-DP-3
   Monitor:          PHL:27M2N3200:UK02438038402
"""
monitore = ddc.parse_detect(MIT_UNGUELTIGEM)
check("nur gültige Monitore zählen", [m.number for m in monitore] == [1, 2], str(monitore))
check("die Namen rutschen nicht", [m.label for m in monitore] == ["24E4", "27M2N3200"],
      str([m.label for m in monitore]))

OHNE_NAMEN = """Display 1
   I2C bus:          /dev/i2c-3

Display 3
   I2C bus:          /dev/i2c-5
   Monitor:          DEL:U2720Q:ABC
"""
monitore = ddc.parse_detect(OHNE_NAMEN)
check("ein Block ohne Monitor-Zeile bekommt einen Ersatznamen",
      [(m.number, m.label) for m in monitore] == [(1, "Monitor 1"), (3, "U2720Q")], str(monitore))
check("leere Ausgabe ergibt keine Monitore", ddc.parse_detect("") == [])

regler = ddc.DdcController()
regler._available = True
with mock.patch.object(ddc.subprocess, "run", return_value=antwort(MIT_UNGUELTIGEM)):
    gefunden = regler.displays(refresh=True)
check("displays() nutzt dieselbe Auswertung", [m.label for m in gefunden] == ["24E4", "27M2N3200"])

print("\nddcutil getvcp")
for ausgabe, erwartet in (
    ("VCP 10 C 50 100", 50),
    ("VCP 10 ERR", None),
    ("VCP 10 SNC x80", None),
    ("", None),
):
    regler = ddc.DdcController()
    regler._available = True
    with mock.patch.object(ddc.subprocess, "run", return_value=antwort(ausgabe)):
        wert = regler.read_brightness(1)
    check(f"{ausgabe or 'leer'!r} ergibt {erwartet}", wert == erwartet, str(wert))
    if erwartet is None:
        check("  mit Fehlermeldung", bool(regler.last_error), str(regler.last_error))

# ==========================================================================
print("\nnvidia-smi")
uhr = [1000.0]
zeit = mock.patch.object(sysinfo.time, "monotonic", lambda: uhr[0])
zeit.start()

# Eigene Bäume, damit die Grafikkarten dieses Rechners nicht mitreden.
baum = Path(tempfile.mkdtemp())
sysinfo.DRM = baum / "drm"
sysinfo.NVIDIA_GPUS = baum / "nvidia"

info = sysinfo.SystemInfo()
with mock.patch.object(sysinfo.subprocess, "run",
                       side_effect=subprocess.TimeoutExpired("nvidia-smi", 4)):
    check("eine Zeitüberschreitung zeigt ---", info.gpu("temperature").text == "---")
aufrufe = []


def gut(*_a, **_k):
    aufrufe.append(1)
    return antwort("11, 50, 1741, 16376\n")


with mock.patch.object(sysinfo.subprocess, "run", side_effect=gut):
    uhr[0] += 2
    check("kurz danach wird nicht gleich wieder gefragt",
          info.gpu("temperature").text == "---" and not aufrufe, str(len(aufrufe)))
    uhr[0] += sysinfo.GPU_RETRY_S
    check("nach der Pause kommt der Wert wieder", info.gpu("temperature").text == "50 °C",
          info.gpu("temperature").text)
    check("Auslastung", info.gpu("utilization").text == "11 %")
    check("Speicher", info.gpu("memory").text == "1.7 GB", info.gpu("memory").text)

info = sysinfo.SystemInfo()
with mock.patch.object(sysinfo.subprocess, "run", return_value=antwort("[N/A], 45, 300, 4096")):
    check("ein [N/A] lässt die anderen Felder stehen", info.gpu("temperature").text == "45 °C",
          info.gpu("temperature").text)
    check("das [N/A]-Feld selbst zeigt ---", info.gpu("utilization").text == "---")
check("parse_gpu_line überspringt Unlesbares",
      sysinfo.parse_gpu_line(["a", "b", "c"], "1, [Not Supported], 3") == {"a": 1.0, "c": 3.0})

info = sysinfo.SystemInfo()
with mock.patch.object(sysinfo.subprocess, "run", return_value=antwort("", returncode=9)):
    check("ein Fehlercode zeigt ---", info.gpu("temperature").text == "---")
with mock.patch.object(sysinfo.subprocess, "run", return_value=antwort("1, 60, 1, 2")):
    uhr[0] += sysinfo.GPU_RETRY_S + 1
    check("und erholt sich danach", info.gpu("temperature").text == "60 °C")

info = sysinfo.SystemInfo()
with mock.patch.object(sysinfo.subprocess, "run", side_effect=FileNotFoundError("nvidia-smi")):
    info.gpu("temperature")
check("ohne nvidia-smi gilt die lange Pause",
      info._gpu_retry_at - uhr[0] >= sysinfo.GPU_RETRY_MAX_S, str(info._gpu_retry_at - uhr[0]))

print("\nAMD graphics")


def put(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{text}\n")


def amd_card(name, busy, used, total, temp):
    device = sysinfo.DRM / name / "device"
    put(device / "vendor", "0x1002")
    put(device / "gpu_busy_percent", busy)
    put(device / "mem_info_vram_used", used * 1024**2)
    put(device / "mem_info_vram_total", total * 1024**2)
    put(device / "hwmon/hwmon4/temp1_input", temp * 1000)
    return device


amd_card("card0", 3, 100, 512, 40)
big = amd_card("card1", 42, 2048, 8192, 61)
(sysinfo.DRM / "card1-DP-1").mkdir()
with mock.patch.object(sysinfo.subprocess, "run", side_effect=FileNotFoundError("nvidia-smi")) as run:
    info = sysinfo.SystemInfo()
    got = [info.gpu(f).text for f in ("utilization", "temperature", "memory")]
    check("the card with the most memory counts", got == ["42 %", "61 °C", "2.0 GB"], str(got))
    check("the memory bar", info.gpu("memory").fraction == 0.25)
    check("nvidia-smi is not asked", not run.called)
    (big / "gpu_busy_percent").write_text("")
    uhr[0] += sysinfo.GPU_TTL_S + 1
    check("one unreadable value leaves the others", info.gpu("utilization").text == "---"
          and info.gpu("temperature").text == "61 °C")
    put(big / "power/runtime_status", "suspended")
    uhr[0] += sysinfo.GPU_TTL_S + 1
    check("a sleeping card is left alone", info.gpu("temperature").text == "---")
    put(big / "power/runtime_status", "active")
(sysinfo.NVIDIA_GPUS / "0000:01:00.0").mkdir(parents=True)
with mock.patch.object(sysinfo.subprocess, "run", return_value=antwort("7, 50, 1024, 4096")):
    check("with the NVIDIA driver its card counts", sysinfo.SystemInfo().gpu("utilization").text == "7 %")
with mock.patch.object(sysinfo.subprocess, "run", side_effect=subprocess.TimeoutExpired("nvidia-smi", 4)):
    check("also while nvidia-smi fails", sysinfo.SystemInfo().gpu("temperature").text == "---")

print("\nDatenträger")
info = sysinfo.SystemInfo()
with mock.patch("shutil.disk_usage", return_value=SimpleNamespace(total=0, used=0, free=0)):
    try:
        lesung = info.disk_usage("/proc")
        check("Größe null ergibt --- statt Absturz", lesung.text == "---" and not lesung.available)
    except ZeroDivisionError:
        check("Größe null ergibt --- statt Absturz", False, "ZeroDivisionError")

haengt = threading.Event()
with mock.patch("shutil.disk_usage", side_effect=lambda _p: haengt.wait(5) or 1 / 0):
    begonnen = time.perf_counter()
    texte = [info.disk_usage("/mnt/weg").text for _ in range(5)]
    dauer = time.perf_counter() - begonnen
    uhr[0] += sysinfo.DISK_HANG_S + 1
    haengt.set()
check("ein totes Netzlaufwerk hält nichts an", dauer < 1 and texte == ["…"] * 5, f"{dauer:.2f} s")

print("\nNetz")
netz = baum / "net"
(netz / "br0" / "lower_eth0").mkdir(parents=True)
zeile = "{}: {} 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0"


def dev(eth, rest):
    return "\n\n" + "\n".join(zeile.format(n, eth if n == "eth0" else rest)
                              for n in ("lo", "eth0", "br0", "wg0", "docker0"))


info = sysinfo.SystemInfo()
with mock.patch.object(sysinfo, "NET", netz), \
     mock.patch.object(sysinfo.Path, "read_text", side_effect=[dev(0, 0), dev(3_000_000, 9_000_000)]):
    info.network("", "down")
    uhr[0] += 1
    summe = info.network("", "down").value
check("alle Schnittstellen zählen nichts doppelt", summe == 3_000_000, str(summe))

print("\nTemperaturfühler")
info = sysinfo.SystemInfo()
with mock.patch.object(sysinfo.glob, "glob", return_value=[]):
    check("ohne Fühler ---", info.nvme_temp().text == "---")
gesucht = []


def glob_mit_fuehler(muster):
    gesucht.append(muster)
    return []


with mock.patch.object(sysinfo.glob, "glob", side_effect=glob_mit_fuehler):
    uhr[0] += 1
    info.nvme_temp()
    check("kurz danach wird nicht neu gesucht", not gesucht)
    uhr[0] += sysinfo.TEMP_REPROBE_S
    info.nvme_temp()
    check("nach einer Weile wird neu gesucht", bool(gesucht))

zeit.stop()

# ==========================================================================
print("\npgrep")
befehle = []


def pgrep(befehl, **_k):
    befehle.append(befehl)
    return antwort("", returncode=0)


with mock.patch.object(system_plugin.shutil, "which", return_value="/usr/bin/pgrep"), \
     mock.patch.object(system_plugin.subprocess, "run", side_effect=pgrep):
    system_plugin._is_running("signal-desktop-beta")
    system_plugin._is_running("c++filt")
check("lange Namen werden auf 15 Zeichen gekürzt", befehle[0][-1] == "signal-desktop-",
      str(befehle[0]))
check("Sonderzeichen werden wörtlich gesucht", befehle[1][-1] == r"c\+\+filt", str(befehle[1]))
check("weiter mit -x", all("-x" in b for b in befehle))

# ==========================================================================
print("\nTasten")
zeit.stop()
gesendet, fehler, spieler = [], [], {}


async def refresh(player=""):
    return spieler[player]


dienste = SimpleNamespace(
    runtime=SimpleNamespace(_loop=None, request_redraw=lambda *a: None,
                            publish_plugin_status=lambda *a: None,
                            notify=lambda *a, **k: fehler.append(a)),
    input=SimpleNamespace(send_combo=gesendet.append),
    media=SimpleNamespace(refresh=refresh))
system = system_plugin.SystemPlugin(SimpleNamespace(id="system"), dienste)


def belegung():
    return SimpleNamespace(scratch={}, key="p:key:0", deck_serial="D", request_redraw=lambda: None,
                           appearance=SimpleNamespace(label_text=""), setting=lambda n, d=None: d)


umschalter = {"combo_a": "ctrl+a", "combo_b": "ctrl+b"}
for _ in range(3):
    # Ein neuer Kontext, wie nach einem Seitenwechsel.
    system._switch_hotkey(umschalter, belegung())
check("der Umschalter merkt sich seinen Stand über einen Seitenwechsel",
      gesendet == ["ctrl+b", "ctrl+a", "ctrl+b"], str(gesendet))

from deckswitch.services.media import MediaState  # noqa: E402

spieler.update(a=MediaState(playing=True, title="A"), b=MediaState(title="B"))
for name in spieler:
    asyncio.run(system._refresh_media({"player": name}, belegung()))
check("zwei Player, zwei Zustände",
      [system.get_state("multimedia", {"player": n}, belegung()) for n in "ab"] == ["playing", "paused"]
      and system.get_label("multimedia", {"player": "a", "show_title": True}, belegung()) == "A")

system.ddc._available = True
ausgaben = [antwort(""), antwort(MIT_UNGUELTIGEM), antwort("VCP 10 C 40 100"), antwort("VCP 10 C 60 100")]
with mock.patch.object(ddc.subprocess, "run", side_effect=ausgaben):
    asyncio.run(system._prime_displays())
    leer = system.ddc.known_displays()
    asyncio.run(system._prime_displays(2))
check("ein Monitor, der später kommt, wird gefunden",
      leer == [] and system.ddc.brightness(2) == 60, str(system.ddc.brightness(2)))
gesucht = []
system.run_async = lambda coro: gesucht.append(coro) or coro.close()
kontext = belegung()
system._display_retry_at = 0
system.on_tick("display_brightness", {"display": "7"}, kontext)
system._display_retry_at = time.monotonic() + 60
system.on_tick("display_brightness", {"display": "7"}, kontext)
check("gesucht wird von selbst, aber nicht dauernd", len(gesucht) == 1)

print("\nProgramme starten")
from deckswitch.services import launcher  # noqa: E402

heim = Path(tempfile.mkdtemp())
werkzeug = heim / "bin" / "tool"
werkzeug.parent.mkdir()
werkzeug.write_text('#!/bin/sh\nprintf "%s|%s" "$PWD" "$1" > "$HOME/out"\n')
werkzeug.chmod(0o755)
with mock.patch.dict("os.environ", {"HOME": str(heim)}):
    system._launch({"command": "~/bin/tool '$HOME %n'", "working_dir": "~/bin"})
    for _ in range(100):
        if (heim / "out").exists() and (heim / "out").read_text():
            break
        time.sleep(0.05)
check("~ im Programmpfad, Ordner und Angaben kommen unverändert an",
      (heim / "out").exists() and (heim / "out").read_text() == f"{heim}/bin|$HOME %n",
      (heim / "out").read_text() if (heim / "out").exists() else "nicht gestartet")
with mock.patch.object(launcher.shutil, "which", lambda n: f"/usr/bin/{n}"), \
     mock.patch.object(launcher, "has_user_manager", return_value=True):
    check("mit systemd in einer eigenen Einheit",
          launcher.detached_command(["foo", "-x"])[:3] == ["systemd-run", "--user", "--scope"]
          and launcher.detached_command(["foo", "-x"])[-3:] == ["--", "foo", "-x"])
with mock.patch.object(launcher, "has_user_manager", return_value=False):
    check("ohne systemd direkt", launcher.detached_command(["sh"]) == ["sh"])
nur_lesbar = heim / "kein-programm"
nur_lesbar.write_text("x")
system._activate("launch", {"command": str(nur_lesbar)}, belegung())
check("ein Startfehler wird gemeldet", fehler and fehler[-1][0] == "error", str(fehler))

print()
if FAILS:
    print(f"FEHLGESCHLAGEN ({len(FAILS)}): " + ", ".join(FAILS))
    sys.exit(1)
print("Alle Prüfungen bestanden.")
