"""Neue Fassungen der Anwendung finden und installieren.

Gesucht wird das neueste Release auf GitHub, installiert erst auf Wunsch. Wie
installiert wird, hängt davon ab, wie die App hergekommen ist:

``folder``
    Vom Einzeiler ``get.sh`` angelegt. Derselbe Weg aktualisiert sie auch.
``arch``
    Als Paket. Die Paketdatei des Releases geht an pacman, das Passwort
    fragt polkit ab.
``deb``
    Als Paket unter Debian oder Ubuntu, derselbe Weg mit apt.
``checkout``
    Ein Git-Checkout. Darin liegt womöglich eigene Arbeit, deshalb gibt es
    nur den Hinweis und nie eine Installation.
``other``
    Unbekannte Herkunft, ebenfalls nur ein Hinweis.

Die Installation startet das Backend neu und darf deshalb nicht dessen Kind
sein. Sie läuft als eigene systemd-Unit aus ``scripts/update.sh`` und hält
ihren Stand in ``state.json`` fest, wo ihn das neue Backend wiederfindet.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import http.client
import json
import logging
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .. import __version__, paths, texte
from ..events import EVT_UPDATE, EventBus
from .store import neuer_als

log = logging.getLogger(__name__)

RELEASE_URL = os.environ.get(
    "DECKSWITCH_UPDATE_URL",
    "https://api.github.com/repos/LabRaTox/Deck-Switch/releases/latest",
)
USER_AGENT = f"DeckSwitch/{__version__}"

FIRST_CHECK_S = 60
CHECK_INTERVAL_S = 12 * 3600
#: Die fertigen Dateien entstehen erst einige Minuten nach dem Release.
NOT_READY_INTERVAL_S = 15 * 60
TIMEOUT_S = 20
MAX_PACKAGE_BYTES = 200 * 1024 * 1024
#: So lange darf der Installer brauchen, bis er sich das erste Mal meldet.
START_GRACE_S = 20

UNIT = "deckswitch-update"
SERVICE = "deckswitch.service"

#: Nur solche Nummern kommen weiter: Sie landen in Dateinamen und Befehlen.
VERSION_PATTERN = re.compile(r"\d+\.\d+(?:\.\d+)?")

#: Fehler, die ``update.sh`` meldet, und ihr Text.
ERROR_TEXTS = {
    "apt": "update.error_apt",
    "backup": "update.error_backup",
    "install": "update.error_install",
    "interrupted": "update.error_interrupted",
    "pacman": "update.error_pacman",
    "rollback": "update.error_rollback",
    "start": "update.error_start",
    "start_arch": "update.error_start_arch",
}

#: Was die Unit aus unserer Umgebung braucht: die Anzeige für den
#: Passwortdialog, die Ordner und das Netz.
PASSED_ENV = (
    "PATH", "DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_CONFIG_HOME",
    "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_BIN_HOME", "DECKSWITCH_REPOSITORY",
    "http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "no_proxy", "NO_PROXY",
)


#: Herkunft, bei der die App sich selbst erneuern kann.
INSTALLABLE = ("folder", "arch", "deb")


class UpdateError(RuntimeError):
    """Suchen oder Installieren ging nicht, der Text ist für die Oberfläche."""


# --------------------------------------------------------------------------
# Herkunft
# --------------------------------------------------------------------------


def _output(*command: str) -> str:
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, timeout=10, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return result.stdout.strip() if result.returncode == 0 else ""


def install_kind() -> str:
    root = paths.REPO_ROOT
    if root is not None:
        if (root / ".git").exists():
            return "checkout"
        complete = (root / "scripts/get.sh").is_file() and (root / ".venv").is_dir()
        return "folder" if complete and os.access(root, os.W_OK) else "other"
    if (
        shutil.which("pacman")
        and shutil.which("pkexec")
        and _output("pacman", "-Qoq", str(paths.SHARE_DIR)) == "deckswitch"
    ):
        return "arch"
    if (
        shutil.which("dpkg-query")
        and shutil.which("pkexec")
        and _output("dpkg-query", "-S", str(paths.SHARE_DIR)).startswith("deckswitch:")
    ):
        return "deb"
    return "other"


def _asset_pattern(kind: str, version: str) -> re.Pattern[str]:
    number = re.escape(version)
    if kind == "arch":
        return re.compile(rf"deckswitch-{number}-\d+-x86_64\.pkg\.tar\.zst")
    if kind == "deb":
        return re.compile(rf"deckswitch_{number}_amd64\.deb")
    return re.compile(rf"deckswitch-{number}-x86_64-linux\.tar\.gz")


# --------------------------------------------------------------------------
# GitHub
# --------------------------------------------------------------------------


def _open(url: str, accept: str):
    request = urllib.request.Request(url, headers={"Accept": accept, "User-Agent": USER_AGENT})
    return urllib.request.urlopen(request, timeout=TIMEOUT_S)


def fetch_release() -> dict[str, Any]:
    """Das neueste Release. Entwürfe und Vorabfassungen nennt GitHub hier nicht."""
    try:
        with _open(RELEASE_URL, "application/vnd.github+json") as response:
            data = json.loads(response.read(4 * 1024 * 1024))
    except (OSError, ValueError, http.client.HTTPException) as exc:
        raise UpdateError(texte.t("update.check_failed", exc=exc)) from exc

    version = str(data.get("tag_name") or "").removeprefix("v") if isinstance(data, dict) else ""
    if not VERSION_PATTERN.fullmatch(version):
        raise UpdateError(texte.t("update.release_unreadable"))
    return {
        "version": version,
        "notes": str(data.get("body") or ""),
        "url": str(data.get("html_url") or ""),
        "published_at": data.get("published_at"),
        "assets": [
            {
                "name": str(asset.get("name") or ""),
                "url": str(asset.get("browser_download_url") or ""),
                "digest": str(asset.get("digest") or ""),
            }
            for asset in data.get("assets") or []
            if asset.get("state", "uploaded") == "uploaded"
        ],
    }


def _download_package(asset: dict[str, str], target: Path) -> None:
    """Lädt die Paketdatei und gibt nur eine mit passender Prüfsumme frei."""
    algorithm, _, expected = asset["digest"].partition(":")
    if algorithm != "sha256" or not expected:
        raise UpdateError(texte.t("update.no_checksum"))
    partial = target.with_name(target.name + ".part")
    digest = hashlib.sha256()
    size = 0
    try:
        with _open(asset["url"], "application/octet-stream") as response, partial.open("wb") as out:
            while block := response.read(1 << 16):
                size += len(block)
                if size > MAX_PACKAGE_BYTES:
                    raise UpdateError(texte.t("update.checksum_wrong"))
                digest.update(block)
                out.write(block)
        if digest.hexdigest() != expected.lower():
            raise UpdateError(texte.t("update.checksum_wrong"))
        partial.replace(target)
    except (OSError, http.client.HTTPException) as exc:
        raise UpdateError(texte.t("update.download_failed", exc=exc)) from exc
    finally:
        partial.unlink(missing_ok=True)


# --------------------------------------------------------------------------
# Dienst
# --------------------------------------------------------------------------


class UpdateService:
    def __init__(
        self,
        bus: EventBus,
        enabled: Callable[[], bool],
        on_offer: Callable[[str], None] | None = None,
        directory: Path | None = None,
    ) -> None:
        self.bus = bus
        self._enabled = enabled
        self._on_offer = on_offer
        self.dir = directory or paths.UPDATE_DIR
        self.state_file = self.dir / "state.json"
        self.log_file = self.dir / "update.log"
        #: Adresse des Servers, erst beim Anlegen der App bekannt.
        self.url = "http://127.0.0.1:8770"
        self.kind = "other"
        self.release: dict[str, Any] | None = None
        self.checked_at: float | None = None
        self._installing = threading.Lock()

    async def run(self) -> None:
        """Sucht kurz nach dem Start und danach zweimal am Tag."""
        self.kind = await asyncio.to_thread(install_kind)
        await asyncio.sleep(FIRST_CHECK_S)
        while True:
            pause = CHECK_INTERVAL_S
            if self._enabled():
                try:
                    await self.check()
                    version = self.claim_notification()
                    if version and self._on_offer is not None:
                        self._on_offer(version)
                except UpdateError as exc:
                    # Kein Netz ist kein Fehler, den jemand sehen müsste.
                    log.info("Update check failed: %s", exc)
                except Exception:
                    log.exception("Update check failed")
                if self._newer() and not self._ready():
                    pause = NOT_READY_INTERVAL_S
            await asyncio.sleep(pause)

    async def check(self) -> dict[str, Any]:
        self.kind = await asyncio.to_thread(install_kind)
        self.release = await asyncio.to_thread(fetch_release)
        self.checked_at = time.time()
        status = await asyncio.to_thread(self.status)
        if status["available"]:
            log.info("Version %s is available", status["available"]["version"])
        self.bus.publish(EVT_UPDATE, **status)
        return status

    # -- Zustand -----------------------------------------------------------

    def _newer(self) -> bool:
        return self.release is not None and neuer_als(self.release["version"], __version__)

    def _asset(self) -> dict[str, str] | None:
        if self.release is None:
            return None
        pattern = _asset_pattern(self.kind, self.release["version"])
        return next((a for a in self.release["assets"] if pattern.fullmatch(a["name"])), None)

    def _ready(self) -> bool:
        """Liegt schon bereit, was diese Installation bräuchte?"""
        return self.kind not in INSTALLABLE or self._asset() is not None

    def available(self) -> dict[str, Any] | None:
        if not self._newer() or not self._ready():
            return None
        return {key: self.release[key] for key in ("version", "notes", "url", "published_at")}

    def status(self) -> dict[str, Any]:
        return {
            "current": __version__,
            "kind": self.kind,
            "installable": self.kind in INSTALLABLE,
            "available": self.available(),
            "checked_at": self.checked_at,
            "job": self.job(),
        }

    def job(self) -> dict[str, Any] | None:
        """Laufende oder zuletzt beendete Installation, ``None`` ohne eine."""
        try:
            state = json.loads(self.state_file.read_text(encoding="utf-8"))
            changed = self.state_file.stat().st_mtime
        except (OSError, ValueError):
            return None
        if not isinstance(state, dict):
            return None
        phase, error = str(state.get("phase")), str(state.get("error") or "")
        if phase == "running" and not self._alive(state.get("pid"), changed):
            phase, error = "failed", "interrupted"
        return {
            "phase": phase,
            "from": str(state.get("from") or ""),
            "to": str(state.get("to") or ""),
            "error": texte.t(ERROR_TEXTS.get(error, ERROR_TEXTS["install"])) if phase == "failed" else "",
            "log": str(self.log_file),
            # Läuft das Backend nicht als Dienst, startet es niemand neu.
            "restart_needed": phase == "done" and state.get("to") != __version__,
        }

    @staticmethod
    def _alive(pid: Any, changed: float) -> bool:
        if isinstance(pid, int) and pid > 0:
            return Path(f"/proc/{pid}").exists()
        return time.time() - changed < START_GRACE_S

    def dismiss(self) -> None:
        """Räumt das Ergebnis der letzten Installation weg."""
        job = self.job()
        if job is not None and job["phase"] != "running":
            self.state_file.unlink(missing_ok=True)

    # -- Installieren ------------------------------------------------------

    def install(self, version: str) -> None:
        """Startet die Installation der angebotenen Fassung und kehrt zurück.

        Blockiert, solange die Paketdatei lädt.
        """
        if not self._installing.acquire(blocking=False):
            raise UpdateError(texte.t("update.already_running"))
        try:
            job = self.job()
            if job is not None and job["phase"] == "running":
                raise UpdateError(texte.t("update.already_running"))
            offered = self.available()
            if offered is None or offered["version"] != version:
                raise UpdateError(texte.t("update.not_offered"))
            if self.kind not in INSTALLABLE:
                raise UpdateError(texte.t("update.not_installable"))
            self._launch(version)
        finally:
            self._installing.release()

    def _launch(self, version: str) -> None:
        as_service = _output(
            "systemctl", "--user", "show", "-p", "MainPID", "--value", SERVICE
        ) == str(os.getpid())
        env = {
            "UPDATE_KIND": self.kind,
            "UPDATE_FROM": __version__,
            "UPDATE_TO": version,
            "UPDATE_DIR": str(self.dir),
            "UPDATE_URL": self.url,
            "UPDATE_SERVICE": "1" if as_service else "0",
            "UPDATE_ENABLED": "1"
            if _output("systemctl", "--user", "is-enabled", SERVICE) == "enabled"
            else "0",
        }
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            script = self.dir / "update.sh"
            shutil.copyfile(paths.UPDATE_SCRIPT, script)
            if self.kind == "folder":
                shutil.copyfile(paths.REPO_ROOT / "scripts/get.sh", self.dir / "get.sh")
                env["UPDATE_TARGET"] = str(paths.REPO_ROOT)
            else:
                asset = self._asset()
                package = self.dir / asset["name"]
                _download_package(asset, package)
                env["UPDATE_PACKAGE"] = str(package)
            self.state_file.write_text(
                json.dumps({"phase": "running", "from": __version__, "to": version, "pid": 0}),
                encoding="utf-8",
            )
            self._start(script, env, as_service)
        except (OSError, subprocess.SubprocessError) as exc:
            self.state_file.unlink(missing_ok=True)
            raise UpdateError(texte.t("update.start_failed", exc=exc)) from exc
        log.info("Installing version %s, log in %s", version, self.log_file)

    def _start(self, script: Path, env: dict[str, str], as_service: bool) -> None:
        if not as_service:
            with self.log_file.open("wb") as out:
                subprocess.Popen(
                    ["bash", str(script)], env={**os.environ, **env}, cwd=self.dir,
                    stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                    start_new_session=True,
                )
            return
        passed = {name: os.environ[name] for name in PASSED_ENV if os.environ.get(name)}
        self.log_file.write_bytes(b"")
        result = subprocess.run(
            [
                "systemd-run", "--user", "--collect", "--quiet", f"--unit={UNIT}",
                "--description=DECK//SWITCH update",
                f"--property=StandardOutput=append:{self.log_file}",
                f"--property=StandardError=append:{self.log_file}",
                *(f"--setenv={name}={value}" for name, value in {**passed, **env}.items()),
                "bash", str(script),
            ],
            capture_output=True, text=True, timeout=15, check=False,
        )
        if result.returncode != 0:
            raise OSError(result.stderr.strip() or "systemd-run failed")

    # -- Benachrichtigung --------------------------------------------------

    def claim_notification(self) -> str | None:
        """Die Version, für die noch keine Benachrichtigung kam, genau einmal."""
        offered = self.available()
        if offered is None:
            return None
        marker = self.dir / "notified"
        with contextlib.suppress(OSError):
            if marker.read_text(encoding="utf-8") == offered["version"]:
                return None
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            marker.write_text(offered["version"], encoding="utf-8")
        except OSError as exc:
            # Ohne Merkzettel käme sie bei jedem Start wieder.
            log.warning("Cannot remember the update notification: %s", exc)
            return None
        return offered["version"]
