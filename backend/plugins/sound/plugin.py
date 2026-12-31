"""Soundboard — Klänge auf Tasten.

Der eigentliche Abspieler steckt in ``services/sound.py``; hier steht nur,
welche Taste welchen Klang startet und wie sie dabei aussieht.

Eine Besonderheit gegenüber „einfach abspielen": Jede Belegung darf ihr
**eigenes Ausgabegerät** wählen. Genau dafür ist ein Soundboard beim
Streamen da — der Jingle soll in die Sendung, nicht unbedingt in die eigenen
Kopfhörer. PipeWire kann das pro Wiedergabe, ohne an der Systemlautstärke zu
drehen.
"""

from __future__ import annotations

from pathlib import Path

from deckswitch.plugins.base import ActionPlugin


class SoundPlugin(ActionPlugin):
    def on_key_down(self, action_id, settings, ctx):
        self._activate(action_id, settings, ctx)

    def on_dial_push(self, action_id, settings, ctx):
        self._activate(action_id, settings, ctx)

    def _activate(self, action_id, settings, ctx) -> None:
        sound = self.services.sound
        try:
            if action_id == "stop_all":
                stopped = sound.stop_all()
                self.notify_info(self.t("klaenge_angehalten", anzahl=stopped))
                self.services.runtime.request_redraw()
                return

            path = (settings.get("path") or "").strip()
            if not path:
                raise ValueError(self.t("keine_datei"))

            options = {
                "sink": (settings.get("sink") or "").strip(),
                "volume": _lautstaerke(settings.get("volume")),
                "loop": bool(settings.get("loop")),
                "on_error": lambda grund: self.notify_error(
                    self.t("wiedergabe_fehlgeschlagen", datei=Path(path).name, grund=grund)
                ),
            }
            owner = _besitzer(settings, ctx)
            if settings.get("mode") == "toggle":
                sound.toggle(path, owner=owner, **options)
            else:
                sound.play(path, owner=owner, **options)
        except Exception as exc:
            self.notify_error(f"{action_id}: {exc}")
        ctx.request_redraw()

    # -- Darstellung -------------------------------------------------------

    def get_state(self, action_id, settings, ctx):
        if action_id != "play":
            return None
        return "playing" if self.services.sound.is_playing(_besitzer(settings, ctx)) else "default"

    def get_label(self, action_id, settings, ctx):
        if ctx.appearance.label_text or action_id != "play":
            return None
        path = (settings.get("path") or "").strip()
        if not path:
            return None
        # Ohne eigene Beschriftung der Dateiname ohne Endung — das ist fast
        # immer der Name des Klangs.
        return Path(path).stem or None

    # -- Auswahllisten -----------------------------------------------------

    def get_dynamic_options(self, source, context=None):
        if source != "sinks":
            return []
        entries = [{"value": "", "label": self.t("standardgeraet")}]
        try:
            entries += [
                {"value": sink.name, "label": sink.description or sink.name}
                for sink in self.services.audio.list_sinks()
            ]
        except Exception as exc:
            self.log.warning("Ausgabegeräte nicht abrufbar: %s", exc)
        return entries

    def get_status(self):
        ok, reason = self.services.sound.available()
        return {"connected": ok, "detail": reason or self.t("status.bereit")}


def _besitzer(settings, ctx) -> str:
    """Wem eine Wiedergabe gehört.

    Die Belegung allein reicht nicht: Die Schritte einer Multi-Aktion teilen
    sich eine, und der zweite Klang hielte sonst den ersten an.
    """
    return "|".join((ctx.key, str(settings.get("sink") or ""), str(settings.get("path") or "")))


def _lautstaerke(wert) -> int:
    """Lautstärke in Prozent. 0 ist stumm, nur eine fehlende Angabe heißt 100."""
    if wert is None or (isinstance(wert, str) and not wert.strip()):
        return 100
    try:
        return max(0, min(150, round(float(wert))))
    except (TypeError, ValueError):
        return 100
