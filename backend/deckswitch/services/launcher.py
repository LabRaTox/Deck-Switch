"""Programme starten, die einen Neustart des Backends überleben.

Eine eigene Sitzung allein reicht dafür nicht: systemd beendet beim Neustart
des Dienstes alles, was in dessen cgroup läuft. ``systemd-run --scope`` gibt
dem Programm eine eigene Einheit, führt es aber weiter mit unserer Umgebung
und unserem Arbeitsverzeichnis aus.
"""

from __future__ import annotations

import functools
import os
import re
import shutil
import subprocess
from pathlib import Path


def has_user_manager() -> bool:
    """Läuft ein systemd für diesen Benutzer, das eine Einheit anlegen kann?"""
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    return bool(runtime) and Path(runtime, "systemd", "private").exists()


@functools.cache
def _scope() -> list[str]:
    command = ["systemd-run", "--user", "--scope", "--quiet", "--collect"]
    # Ab systemd 254 ersetzt systemd-run ``$NAME`` in den Angaben. Ein Skript
    # käme dadurch verändert an. Ältere Fassungen kennen den Schalter nicht.
    try:
        answer = subprocess.run(["systemd-run", "--version"], capture_output=True, text=True,
                                timeout=5, check=False).stdout
    except (OSError, subprocess.SubprocessError):
        answer = ""
    version = re.match(r"systemd (\d+)", answer)
    if version and int(version.group(1)) >= 254:
        command.append("--expand-environment=no")
    return [*command, "--"]


def detached_command(command: list[str]) -> list[str]:
    """Derselbe Befehl in einer eigenen Einheit, wo das geht."""
    # Was sich nicht finden lässt, wird direkt gestartet. Dann meldet Popen den
    # Grund, statt dass systemd-run ihn für sich behält.
    if shutil.which(command[0]) and shutil.which("systemd-run") and has_user_manager():
        return [*_scope(), *command]
    return command


def start_detached(command: list[str], cwd: str | None = None) -> subprocess.Popen:
    return subprocess.Popen(
        detached_command(command),
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
