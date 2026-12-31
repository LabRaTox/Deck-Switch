"""Soundboard: Klänge abspielen, gezielt auf ein Ausgabegerät.

Abgespielt wird mit ``pw-play`` aus PipeWire. Das kann als einziges der
üblichen Werkzeuge das Ziel pro Wiedergabe angeben — genau darum geht es
beim Soundboard: Der Jingle soll in den Stream, aber nicht zwingend in die
eigenen Kopfhörer.

Jede laufende Wiedergabe gehört einer Belegung. Damit kann dieselbe Taste
den Klang wieder stoppen, und beim Wechsel der Seite verstummt nichts, was
noch laufen soll.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from .. import texte

log = logging.getLogger(__name__)

#: Was sich abspielen lässt. WAV und FLAC kann pw-play direkt, den Rest über
#: libsndfile; MP3 kann es je nach Aufbau nicht — dann greift der Umweg.
PLAYABLE_SUFFIXES = {".wav", ".flac", ".ogg", ".oga", ".opus", ".mp3", ".m4a", ".aac"}

#: Zweitweg für Formate, die pw-play nicht kennt.
FALLBACK_PLAYERS = (["mpv", "--no-video", "--really-quiet"], ["ffplay", "-nodisp", "-autoexit"])

#: Kürzester Abstand zwischen zwei Durchläufen einer Schleife. Eine leere
#: oder winzige Datei wäre sonst in Millisekunden durch und startete den
#: Player viele Male pro Sekunde neu.
LOOP_MIN_INTERVAL_S = 0.5

#: Obergrenze, bis zu der die Pause bei lauter zu kurzen Durchläufen wächst.
LOOP_MAX_BACKOFF_S = 5.0


class SoundError(RuntimeError):
    """Die Datei ließ sich nicht abspielen."""


@dataclass
class Playback:
    """Eine laufende Wiedergabe."""

    process: subprocess.Popen
    path: str
    owner: str
    loop: bool = False
    #: Wird gesetzt, wenn absichtlich gestoppt wurde — dann startet die
    #: Schleife nicht neu.
    cancelled: bool = False
    thread: threading.Thread | None = field(default=None, repr=False)
    #: Weckt eine Schleife, die gerade zwischen zwei Durchläufen wartet.
    stopped: threading.Event = field(default_factory=threading.Event, repr=False)
    #: Bekommt den Grund, wenn die Wiedergabe scheitert.
    on_error: Callable[[str], None] | None = field(default=None, repr=False)


class SoundService:
    def __init__(self) -> None:
        self._playing: dict[str, Playback] = {}
        self._lock = threading.Lock()
        #: Wird gerufen, wenn eine Wiedergabe von selbst endet — die Taste
        #: soll dann wieder als „gestoppt" gezeichnet werden.
        self.on_finished = None

    # -- Abspielen ---------------------------------------------------------

    def available(self) -> tuple[bool, str]:
        if shutil.which("pw-play") is None:
            return False, texte.t("sound.pw_play_fehlt_paket")
        return True, ""

    def is_playing(self, owner: str) -> bool:
        with self._lock:
            entry = self._playing.get(owner)
            return entry is not None and entry.process.poll() is None

    def play(
        self,
        path: str,
        *,
        owner: str,
        sink: str = "",
        volume: int = 100,
        loop: bool = False,
        on_error: Callable[[str], None] | None = None,
    ) -> None:
        """Spielt eine Datei ab. Läuft dieselbe Belegung schon, wird ersetzt."""
        file = Path(path).expanduser()
        if not file.is_file():
            raise SoundError(texte.t("sound.datei_nicht_gefunden", path=path))
        if file.suffix.lower() not in PLAYABLE_SUFFIXES:
            raise SoundError(texte.t("sound.nicht_unterstuetztes_format", suffix=file.suffix))

        self.stop(owner)
        process = self._spawn(file, sink=sink, volume=volume)
        entry = Playback(process=process, path=str(file), owner=owner, loop=loop,
                         on_error=on_error)

        # Ein Wächter-Thread hält die Schleife am Laufen und meldet das Ende.
        # Ohne ihn bliebe ein Zombie stehen und die Taste zeigte „läuft".
        thread = threading.Thread(
            target=self._watch,
            args=(entry, file, sink, volume),
            name=f"sound-{owner}",
            daemon=True,
        )
        entry.thread = thread
        with self._lock:
            self._playing[owner] = entry
        thread.start()

    def toggle(self, path: str, *, owner: str, **kwargs) -> bool:
        """Startet oder stoppt. Liefert ``True``, wenn jetzt etwas läuft."""
        if self.is_playing(owner):
            self.stop(owner)
            return False
        self.play(path, owner=owner, **kwargs)
        return True

    def stop(self, owner: str) -> None:
        with self._lock:
            entry = self._playing.pop(owner, None)
        if entry is None:
            return
        entry.cancelled = True
        entry.stopped.set()
        _terminate(entry.process)

    def stop_all(self) -> int:
        with self._lock:
            entries = list(self._playing.values())
            self._playing.clear()
        for entry in entries:
            entry.cancelled = True
            entry.stopped.set()
            _terminate(entry.process)
        return len(entries)

    def close(self) -> None:
        self.stop_all()

    # -- Intern ------------------------------------------------------------

    def _spawn(self, file: Path, *, sink: str, volume: int) -> subprocess.Popen:
        ok, reason = self.available()
        if not ok:
            raise SoundError(reason)

        argv = ["pw-play"]
        if sink:
            argv += ["--target", sink]
        # pw-play erwartet einen Faktor, die GUI zeigt Prozent.
        argv += ["--volume", f"{max(0, min(150, volume)) / 100:.3f}", str(file)]

        try:
            return subprocess.Popen(
                argv, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE
            )
        except OSError as exc:
            raise SoundError(texte.t("sound.pw_play_liess_nicht", exc=exc)) from exc

    def _watch(self, entry: Playback, file: Path, sink: str, volume: int) -> None:
        # Der Zweitweg wird pro Wiedergabe höchstens einmal versucht. Ohne
        # diese Grenze startete eine kaputte Datei die Player endlos neu.
        fallback_tried = False
        pause = LOOP_MIN_INTERVAL_S
        while True:
            started = time.monotonic()
            _, stderr = entry.process.communicate()
            if entry.cancelled:
                return

            ok = entry.process.returncode == 0
            if entry.process.returncode not in (0, -15, -9):
                message = (stderr or b"").decode(errors="replace").strip()
                # pw-play kann manche Formate nicht. Dann den Zweitweg
                # versuchen, statt die Taste stumm scheitern zu lassen.
                fallback = None if fallback_tried else self._spawn_fallback(file, sink, volume)
                fallback_tried = True
                if fallback is not None:
                    if not self._replace_process(entry, fallback):
                        return
                    continue
                log.warning("Wiedergabe von '%s' fehlgeschlagen: %s", file, message)
                if entry.on_error is not None:
                    try:
                        entry.on_error(message)
                    except Exception:
                        log.exception("Rückmeldung nach gescheiterter Wiedergabe hat geworfen")

            # Neu starten nur nach einem sauberen Durchlauf. Scheitert die
            # Wiedergabe, bringt ein weiterer Versuch nichts.
            if entry.loop and ok and not entry.cancelled:
                # War der Durchlauf zu kurz, erst warten. Bleibt es dabei,
                # wird die Pause länger, bis zur Obergrenze.
                dauer = time.monotonic() - started
                if dauer < LOOP_MIN_INTERVAL_S:
                    if entry.stopped.wait(max(0.0, pause - dauer)):
                        return
                    pause = min(pause * 2, LOOP_MAX_BACKOFF_S)
                else:
                    pause = LOOP_MIN_INTERVAL_S
                if entry.cancelled:
                    return
                try:
                    if not self._replace_process(entry, self._respawn(entry, file, sink, volume, fallback_tried)):
                        return
                    continue
                except SoundError:
                    pass
            break

        with self._lock:
            if self._playing.get(entry.owner) is entry:
                self._playing.pop(entry.owner, None)
        callback = self.on_finished
        if callback is not None:
            try:
                callback(entry.owner)
            except Exception:
                log.exception("Rückmeldung nach Wiedergabeende hat geworfen")

    def _respawn(
        self, entry: Playback, file: Path, sink: str, volume: int, via_fallback: bool
    ) -> subprocess.Popen:
        """Der nächste Durchlauf einer Schleife, mit dem Player, der zuletzt lief."""
        if via_fallback:
            process = self._spawn_fallback(file, sink, volume)
            if process is None:
                raise SoundError(str(file))
            return process
        return self._spawn(file, sink=sink, volume=volume)

    @staticmethod
    def _replace_process(entry: Playback, process: subprocess.Popen) -> bool:
        """Setzt den neuen Prozess ein. Kam ``stop`` dazwischen, endet er gleich wieder."""
        entry.process = process
        if entry.cancelled:
            _terminate(process)
            return False
        return True

    @staticmethod
    def _spawn_fallback(file: Path, sink: str, volume: int = 100) -> subprocess.Popen | None:
        command = fallback_command(file, sink, volume)
        while command is not None:
            argv, env = command
            try:
                return subprocess.Popen(
                    argv, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, env=env
                )
            except OSError:
                command = fallback_command(file, sink, volume, skip=argv[0])
        return None


def fallback_command(
    file: Path, sink: str, volume: int, *, skip: str = ""
) -> tuple[list[str], dict[str, str] | None] | None:
    """Aufruf des Zweitwegs samt Umgebung, oder ``None`` ohne Player.

    Lautstärke und Ziel gelten auch hier. Das Ziel geht zusätzlich über die
    Umgebung: ``PIPEWIRE_NODE`` lesen PipeWire-Programme, ``PULSE_SINK``
    alles, was über pipewire-pulse spielt. ffplay kennt keinen eigenen
    Schalter dafür.
    """
    volume = max(0, min(150, int(volume)))
    env = None
    if sink:
        env = dict(os.environ)
        env["PIPEWIRE_NODE"] = sink
        env["PULSE_SINK"] = sink
    gefunden = not skip
    for argv in FALLBACK_PLAYERS:
        if not gefunden:
            gefunden = argv[0] == skip
            continue
        if shutil.which(argv[0]) is None:
            continue
        command = list(argv)
        if argv[0] == "mpv":
            command += ["--volume-max=150", f"--volume={volume}"]
            if sink:
                command.append(f"--audio-device=pipewire/{sink}")
        elif argv[0] == "ffplay":
            # ffplay reicht nur bis 100.
            command += ["-volume", str(min(volume, 100))]
        command.append(str(file))
        return command, env
    return None


def _terminate(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    try:
        process.terminate()
        process.wait(timeout=1.5)
    except subprocess.TimeoutExpired:
        process.kill()
    except OSError:
        pass
