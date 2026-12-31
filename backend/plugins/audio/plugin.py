"""Audio-Plugin: Lautstärke, Mikrofon, Ausgabegeräte.

Alles läuft über den Audio-Service (``wpctl``/``pactl``). Änderungen von
außen — Systemeinstellungen, Mixer, andere Software — kommen über
``pactl subscribe`` herein und lösen ein sofortiges Neuzeichnen aus; der
periodische Tick ist nur das Sicherheitsnetz.
"""

from __future__ import annotations

import time

from PIL import Image

from deckswitch.plugins.base import ActionPlugin, SlotContext
from deckswitch.services.audio import DEFAULT_SINK, DEFAULT_SOURCE
from deckswitch.services.backgrounds import parse_color
from deckswitch.services.pegel import Pegelmesser

ACCENT = "#3b82f6"

#: Wie weit die aktuelle Lautstärke vom Festwert abweichen darf, damit die
#: Taste als „eingestellt“ gilt. Ein Prozentpunkt Luft, weil PipeWire in
#: 1/65536-Schritten rechnet und ein gesetzter Wert selten exakt zurückkommt.
PRESET_TOLERANZ = 0.01

#: So lange gilt die gelesene Liste der App-Streams. Tick und Zeichnen
#: fragen kurz nacheinander, und jede Abfrage ist ein Aufruf von ``pactl``.
STREAMS_TTL_S = 1.0


class AudioPlugin(ActionPlugin):
    def __init__(self, manifest, services):
        super().__init__(manifest, services)
        self._streams: tuple[float, list[dict]] | None = None
        self._pegel = Pegelmesser(
            services.audio.get_default_sink, services.runtime.request_redraw
        )

    async def teardown(self) -> None:
        self._pegel.stoppen()

    # -- Eingaben ----------------------------------------------------------

    def on_dial_rotate(self, action_id, settings, delta, ctx):
        if action_id in ("volume", "volume_set"):
            # Auch der Festwert-Dial dreht relativ: Der eingestellte Prozent-
            # wert ist der Sprung beim Druck, nicht eine Sperre beim Drehen.
            step = float(ctx.setting("step", 2))
            self.services.audio.change_volume(_target(settings), delta * step)
        elif action_id == "app_volume":
            step = float(ctx.setting("step", 5))
            for stream in self._find_streams(settings):
                self.services.audio.change_stream_volume(
                    stream["index"], delta * step, volume=stream["volume"]
                )
            self._streams = None
        elif action_id == "mic_mute":
            # Auf einem Dial verhält sich Mic-Mute wie ein Mikrofonpegel.
            step = float(ctx.setting("step", 2))
            self.services.audio.change_volume(_target(settings, source=True), delta * step)

    def on_dial_push(self, action_id, settings, ctx):
        self._activate(action_id, settings, ctx)

    def on_key_down(self, action_id, settings, ctx):
        if action_id == "mic_mute" and ctx.setting("push_to_talk", False):
            # Push-to-Talk: beim Drücken öffnen, beim Loslassen wieder zu.
            self.services.audio.set_mute(_target(settings, source=True), False)
            return
        self._activate(action_id, settings, ctx)

    def on_key_up(self, action_id, settings, ctx):
        if action_id == "mic_mute" and ctx.setting("push_to_talk", False):
            self.services.audio.set_mute(_target(settings, source=True), True)

    def on_touch(self, action_id, settings, x, y, ctx):
        """Tippen auf das Segment wirkt wie ein Druck — unabhängig von der Stelle.

        Die Tippposition wird bewusst ignoriert: Der Streifen liegt direkt
        über den Dials, und ein Balken, der die Lautstärke dorthin setzt, wo
        man ihn berührt, springt bei jedem versehentlichen Streifen. Tippen
        macht deshalb dasselbe wie ein Druck auf den Dial: stumm schalten
        bzw. beim Festwert auf den eingestellten Prozentwert springen.
        """
        self._activate(action_id, settings, ctx)

    def _activate(self, action_id, settings, ctx: SlotContext) -> None:
        audio = self.services.audio
        if action_id == "volume":
            audio.toggle_mute(_target(settings))
        elif action_id == "volume_set":
            target = _target(settings)
            if ctx.setting("unmute", True):
                # Sonst bliebe ein stummes Gerät nach dem Druck still — der
                # Balken zeigte 50 %, zu hören wäre nichts.
                audio.set_mute(target, False)
            audio.set_volume(target, _preset(settings))
        elif action_id == "mic_mute":
            audio.toggle_mute(_target(settings, source=True))
        elif action_id == "output_device":
            sink = settings.get("sink")
            if not sink:
                self.notify_error(self.t("kein_ausgabegeraet"))
                return
            ok = audio.switch_output(sink, move_streams=ctx.setting("move_streams", True))
            if not ok:
                self.notify_error(self.t("wechsel_fehlgeschlagen", geraet=sink))
            # Alle Geräte-Tasten neu zeichnen — der Rahmen wandert.
            self.services.runtime.request_redraw()
        elif action_id == "app_volume":
            # Alle auf denselben Stand, statt jeden für sich umzuschalten:
            # Ein Browser hat oft mehrere Streams, die sonst auseinanderlaufen.
            streams = self._find_streams(settings)
            stumm = not _alle_stumm(streams)
            for stream in streams:
                audio.set_stream_mute(stream["index"], stumm)
            self._streams = None
            ctx.request_redraw()

    # -- Zustand -----------------------------------------------------------

    def get_state(self, action_id, settings, ctx):
        audio = self.services.audio
        if action_id == "volume":
            return "muted" if audio.get_volume(_target(settings)).muted else "default"
        if action_id == "volume_set":
            state = audio.get_volume(_target(settings))
            erreicht = (
                state.available
                and not state.muted
                and abs(state.volume - _preset(settings)) <= PRESET_TOLERANZ
            )
            return "active" if erreicht else "inactive"
        if action_id == "mic_mute":
            return "muted" if audio.get_volume(_target(settings, source=True)).muted else "default"
        if action_id == "output_device":
            return "active" if self._is_active_sink(settings) else "inactive"
        if action_id == "app_volume":
            return "muted" if _alle_stumm(self._find_streams(settings)) else "default"
        return None

    def get_label(self, action_id, settings, ctx):
        if action_id == "volume_set" and not ctx.appearance.label_text:
            # Ohne eigenes Label den Zielwert zeigen — bei mehreren Festwert-
            # Tasten nebeneinander ist genau das die Beschriftung.
            return self._default_label(action_id, settings, ctx)
        if action_id == "output_device" and not ctx.appearance.label_text:
            # Ohne eigenes Label den Gerätenamen zeigen — sonst stünde da nichts.
            sink = settings.get("sink")
            for info in self.services.audio.list_sinks():
                if info.name == sink:
                    return info.description
        return None

    def on_tick(self, action_id, settings, ctx):
        """Sicherheitsnetz für Zustände ohne eigenes Event."""
        state = self.get_state(action_id, settings, ctx)
        level = self._level(action_id, settings)
        signature = (state, round(level, 3) if level is not None else None)
        if ctx.scratch.get("signature") != signature:
            ctx.scratch["signature"] = signature
            ctx.request_redraw()
        if self._zeigt_pegel(action_id, ctx) and state != "muted":
            self._lies_pegel(settings, ctx)

    # -- Darstellung -------------------------------------------------------

    def render(self, action_id, settings, ctx):
        state = self.get_state(action_id, settings, ctx)
        level = self._level(action_id, settings)

        # Die Neo-Leiste ist so flach wie ein Segment, nur breiter.
        if ctx.input_type in ("dial", "infobar"):
            return self._render_segment(action_id, settings, ctx, state, level)

        width, height = ctx.size
        mit_balken = (
            action_id in ("volume", "volume_set", "app_volume")
            and ctx.setting("show_bar", True)
            and level is not None
        )
        mit_pegel = self._zeigt_pegel(action_id, ctx)
        box = (10, height - 12, width - 10, height - 6)
        # Der Pegel steht über dem Balken, ohne Balken an dessen Stelle.
        pegel_box = (box[0], box[1] - 7, box[2], box[1] - 3) if mit_balken else box
        image = self.services.render.render_slot(
            ctx,
            state=state,
            label_override=self.get_label(action_id, settings, ctx),
            accent=ACCENT,
            # Platz für den Balken, sonst läge er auf der Beschriftung.
            reserve_bottom=self.services.render.bar_reserve(
                ctx.size, pegel_box if mit_pegel else box
            )
            if mit_balken or mit_pegel
            else 0,
        )
        if mit_pegel:
            self._zeichne_pegel(image, settings, ctx, state, pegel_box)
        if mit_balken:
            self.services.render.draw_bar(
                image, level, box=box, color=ctx.setting("bar_color", ACCENT)
            )
        if action_id in ("output_device", "volume_set") and state == "active":
            self.services.render.draw_badge(
                image, ctx.setting("active_badge", "#22c55e")
            )
        if action_id == "mic_mute" and state == "muted":
            _tint_overlay(image, ctx.setting("muted_tint", "#ef4444"))
        return image

    def _render_segment(
        self, action_id, settings, ctx: SlotContext, state, level
    ) -> Image.Image:
        """Layout für ein Segment: Icon links, Text oben, Balken unten.

        Alle Maße hängen an der Segmenthöhe, nicht an festen Pixelwerten.
        Der Touchstrip des Geräts ist 200×100 groß, ein virtuelles Deck legt
        seine Segmente aber frei fest — bei halber Höhe saß der Balken sonst
        mitten im Prozenttext.
        """
        render = self.services.render
        width, height = ctx.size
        image = render.background(ctx.size, ctx.appearance, accent=ACCENT)

        balken = render.bar_box(ctx.size)
        rand = balken[0]
        show_percent = level is not None and ctx.setting("show_percent", True)
        show_bar = level is not None and ctx.setting("show_bar", True)

        show_meter = self._zeigt_pegel(action_id, ctx)
        pegel_hoehe = max(3, round(height * 0.06))
        pegel_y1 = balken[1] - max(2, rand // 2) if show_bar else height - rand
        pegel_box = (balken[0], pegel_y1 - pegel_hoehe, balken[2], pegel_y1)

        # Balken und Pegel sitzen am unteren Rand; alles andere teilt sich den
        # Rest darüber. So bleibt bei jeder Höhe Luft zwischen Zahl und Balken.
        if show_meter:
            inhalt_hoehe = pegel_box[1] - rand
        else:
            inhalt_hoehe = (balken[1] - rand) if show_bar else (height - rand)

        icon_px = max(
            16,
            min(inhalt_hoehe, round(min(ctx.size) * ctx.appearance.icon_size / 100)),
        )
        icon = self.services.icons.resolve(
            ctx.appearance.icon_for_state(state),
            size=icon_px,
            fallback_name=self._fallback_icon(action_id, state),
            fallback_set=self.services.icons.system_iconset,
            color=ctx.appearance.label_color,
        )
        image.alpha_composite(icon, (rand, rand + (inhalt_hoehe - icon.height) // 2))

        # Schriftgröße mitwachsen lassen: Die eingestellte Größe passt für
        # den Streifen des Geräts, auf einer halb so hohen Kachel nicht.
        schrift = max(9, min(ctx.appearance.label_size, round(height * 0.30)))
        label = ctx.appearance.label_text or self._default_label(action_id, settings, ctx)
        text_left = rand + icon_px + max(6, rand)
        # Prozentwert steht rechts — das Label darf nicht darunter laufen.
        label_width = width - text_left - (round(schrift * 3.2) if show_percent else rand)

        if label and ctx.appearance.show_label:
            render.draw_text_at(
                image,
                label,
                x=text_left,
                y=rand,
                size=schrift,
                color=ctx.appearance.label_color,
                max_width=max(20, label_width),
            )

        if show_percent:
            render.draw_text_at(
                image,
                f"{round(level * 100)}%",
                x=width - rand,
                y=rand,
                size=schrift,
                color="#9ca3af" if state == "muted" else ctx.appearance.label_color,
                align="right",
            )

        if show_bar:
            color = "#6b7280" if state == "muted" else ctx.setting("bar_color", ACCENT)
            render.draw_bar(
                image,
                level,
                # Über die volle Breite: Der Balken hat unten eine eigene
                # Zone, dort steht nichts mehr, was ihn einrücken müsste.
                box=balken,
                color=color,
            )

        if show_meter:
            self._zeichne_pegel(image, settings, ctx, state, pegel_box)

        if action_id in ("output_device", "volume_set") and state == "active":
            render.draw_badge(image, ctx.setting("active_badge", "#22c55e"), width=3)
        return image

    def _zeigt_pegel(self, action_id, ctx: SlotContext) -> bool:
        return (
            action_id in ("volume", "volume_set")
            and self._pegel.verfuegbar
            and bool(ctx.setting("show_meter", True))
        )

    def _lies_pegel(self, settings, ctx: SlotContext) -> tuple[float, float]:
        ziel = _target(settings)
        return self._pegel.lesen(ziel, ziel == DEFAULT_SINK, ctx)

    def _zeichne_pegel(self, image, settings, ctx: SlotContext, state, box) -> None:
        # Stumm wird nicht gemessen, das Signal käme ohnehin nicht an.
        stumm = state == "muted"
        pegel, spitze = (0.0, 0.0) if stumm else self._lies_pegel(settings, ctx)
        self.services.render.draw_meter(image, pegel, spitze, box=box, aktiv=not stumm)

    # -- GUI ---------------------------------------------------------------

    def get_dynamic_options(self, source, context=None):
        audio = self.services.audio
        if source == "sinks":
            return [
                {
                    "value": s.name,
                    "label": self.t("option.geraet_standard", name=s.description)
                    if s.is_default
                    else s.description,
                }
                for s in audio.list_sinks()
            ]
        if source == "sinks_with_default":
            return [{"value": DEFAULT_SINK, "label": self.t("option.standardgeraet")}] + [
                {"value": s.name, "label": s.description} for s in audio.list_sinks()
            ]
        if source == "sources":
            return [{"value": s.name, "label": s.description} for s in audio.list_sources()]
        if source == "sources_with_default":
            return [{"value": DEFAULT_SOURCE, "label": self.t("option.standard_mikrofon")}] + [
                {"value": s.name, "label": s.description} for s in audio.list_sources()
            ]
        return []

    # -- Intern ------------------------------------------------------------

    def _level(self, action_id, settings) -> float | None:
        audio = self.services.audio
        if action_id in ("volume", "volume_set"):
            state = audio.get_volume(_target(settings))
            return state.volume if state.available else None
        if action_id == "mic_mute":
            state = audio.get_volume(_target(settings, source=True))
            return state.volume if state.available else None
        if action_id == "app_volume":
            streams = self._find_streams(settings)
            return max(s["volume"] for s in streams) if streams else None
        return None

    def _find_streams(self, settings) -> list[dict]:
        """Alle Streams der App. Ein Browser hat je Tab einen eigenen."""
        name = (settings.get("app_name") or "").strip().lower()
        if not name:
            return []
        cached = self._streams
        if cached is None or time.monotonic() - cached[0] >= STREAMS_TTL_S:
            cached = (time.monotonic(), self.services.audio.list_streams())
            self._streams = cached
        return [stream for stream in cached[1] if name in stream["name"].lower()]

    def _is_active_sink(self, settings) -> bool:
        sink = settings.get("sink")
        return bool(sink) and self.services.audio.get_default_sink() == sink

    def _fallback_icon(self, action_id, state) -> str | None:
        action = self.manifest.action(action_id)
        if action is None:
            return None
        for entry in action.states:
            if entry.id == state and entry.default_icon:
                return entry.default_icon
        return action.default_icon

    def _default_label(self, action_id, settings, ctx: SlotContext | None = None) -> str:
        if action_id == "volume_set":
            # Auf dem Streifen steht rechts schon der Istwert; ohne Vorzeichen
            # stünden dort zwei nackte Zahlen nebeneinander. Kein Pfeil („→“):
            # Noto Sans, die Standardschrift der Kacheln, kennt ihn nicht und
            # zeichnet ein leeres Kästchen.
            zeiger = "» " if ctx is not None and ctx.input_type == "dial" else ""
            return f"{zeiger}{round(_preset(settings) * 100)}%"
        if action_id == "app_volume":
            return settings.get("app_name") or "App"
        if action_id == "output_device":
            sink = settings.get("sink")
            for info in self.services.audio.list_sinks():
                if info.name == sink:
                    return info.description
        return ""


def _preset(settings: dict) -> float:
    """Der eingestellte Festwert als Pegel 0.0–1.5."""
    try:
        prozent = float(settings.get("value", 50))
    except (TypeError, ValueError):
        prozent = 50.0
    return max(0.0, min(1.5, prozent / 100.0))


def _alle_stumm(streams: list[dict]) -> bool:
    return bool(streams) and all(stream["muted"] for stream in streams)


def _target(settings: dict, source: bool = False) -> str:
    default = DEFAULT_SOURCE if source else DEFAULT_SINK
    return settings.get("target") or default


def _tint_overlay(image: Image.Image, color: str, alpha: int = 60) -> None:
    rgba = parse_color(color, (239, 68, 68, 255))
    overlay = Image.new("RGBA", image.size, (*rgba[:3], alpha))
    image.alpha_composite(overlay)
