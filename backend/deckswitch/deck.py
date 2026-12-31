"""Ein einzelnes angeschlossenes Deck und alles, was ihm allein gehört.

Mehrere Decks laufen nebeneinander, und praktisch jeder Zustand ist dabei
*pro Gerät* zu führen: die aktuelle Seite, die gedrückten Tasten, der
Bildschirmschoner, das Abdunkeln, laufende Multi-Aktionen, der Dial-Stack.
Genau das steckt in dieser Klasse.

Geteilt bleibt, was zwischen Geräten sinnvoll geteilt wird: Config, Plugins,
Icons, Audio und die Systemdienste. Die liegen in der :class:`Runtime`, die
diese Sitzungen hält.

Für Plugins ändert sich dadurch nichts: Sie bekommen über ``ctx`` eine Sicht
auf *ihr* Deck (:class:`DeckView`), die dieselben Methoden anbietet wie die
Runtime — ``navigate``, ``step_page``, ``request_redraw``. Ein Plugin, das
auf einer Taste des zweiten Decks liegt, blättert damit auch dort.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import functools
import logging
import threading
import time
import traceback
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PIL import Image, ImageDraw

from . import events as ev
from . import paths
from .config import (
    Appearance,
    Background,
    DeckBinding,
    DeviceSettings,
    Page,
    Profile,
    Slot,
    Step,
    TouchWallpaper,
)
from .device import StreamDeckDevice
from .events import beende_tasks, im_loop, starte_task
from .plugins.base import ActionPlugin, Services, SlotContext
from .services import screensaver, wallpaper
from . import texte

if TYPE_CHECKING:  # pragma: no cover
    from .runtime import Runtime

log = logging.getLogger(__name__)

#: Pause zwischen zwei Teilstrecken, ab der eine neue Wischgeste beginnt.
SWIPE_GESTURE_GAP_S = 0.4

#: Sperre nach einem ausgelösten Seitenwechsel, damit die verbleibenden
#: Teilstrecken desselben Wischs nicht gleich mehrere Seiten weiterblättern.
SWIPE_COOLDOWN_S = 0.6

#: Ersatz-Hintergrund für Segmente, unter denen ein Seitenbild liegt.
TRANSPARENT_BACKGROUND = Background(kind="solid", color="#00000000")


#: Maße der Neo-Leiste, für den Editor ohne angeschlossenes Gerät.
NEO_LEISTE = (248, 58)
#: Farben der Touch-Tasten neben der Leiste: an, wenn es zu blättern gibt.
TOUCH_AN = (255, 255, 255)
TOUCH_AUS = (0, 0, 0)


def _im_loop(methode):
    """Lässt eine Methode immer im Event-Loop laufen.

    Synchrone Plugin-Hooks laufen im Executor und rufen von dort aus
    ``navigate``, ``step_page`` oder ``switch_profile``. Diese Methoden
    verändern Zustand des Loops; aus einem Thread heraus weckten sie die
    Zeichenschleife nicht einmal auf.
    """

    @functools.wraps(methode)
    def huelle(self, *args, **kwargs):
        return im_loop(getattr(self.runtime, "_loop", None), methode, self, *args, **kwargs)

    return huelle


def _ueberschrieben(plugin, name: str) -> bool:
    """Hat das Plugin diesen Hook selbst, oder ist es der leere der Basisklasse?"""
    return getattr(type(plugin), name, None) is not getattr(ActionPlugin, name, None)


def uses_default_background(appearance: Appearance) -> bool:
    """Hat für diese Belegung *niemand* einen Hintergrund gewählt?

    Nur dann darf das Seitenbild durchscheinen. Verglichen wird gegen den
    Auslieferungszustand — wer Farbe, Verlauf oder Bild eingestellt hat,
    meinte das so, und dem wird nichts untergeschoben.
    """
    return appearance.background == Background()


#: Schlüssel der Bindung, die noch keine Seriennummer hat — also „das
#: erste Gerät, das kommt". Ein Name statt einer leeren Zeichenkette, weil
#: er in Adressen auftaucht. Kollidiert nicht mit echten Seriennummern
#: (Buchstaben und Ziffern) und auch nicht mit ``virtual-…``/``net-…``.
PLATZHALTER_KEY = "erstes-deck"


def bindungs_key(binding) -> str:
    """Der Schlüssel, unter dem eine Bindung ansprechbar ist.

    Dasselbe wie :attr:`Deck.key`, aber schon vor dem Anlegen einer Sitzung
    zu haben — die Runtime braucht es beim Abgleich mit der Konfiguration.
    """
    return binding.serial or PLATZHALTER_KEY


#: Hält Layout und Zeichnen eines Schoner-Plugins zusammen, siehe
#: :meth:`Deck._schoner_bild`.
_SCHONER_SPERRE = threading.Lock()


class Deck:
    """Eine Gerätesitzung: ein Deck, sein Profil, seine Eingaben, sein Bild."""

    def __init__(self, runtime: "Runtime", binding: DeckBinding) -> None:
        self.runtime = runtime
        self.binding = binding
        #: Wohin ``switch_profile("")`` zurückführt.
        self._voriges_profil = ""
        #: Das Profil, das ohne Fensterregel gälte. Gesetzt, solange ein
        #: automatischer Wechsel aktiv ist.
        self._auto_grundprofil = ""
        self.device = StreamDeckDevice()
        self.view = DeckView(self)

        self.current_page_id_value: str = ""
        self._contexts: dict[str, SlotContext] = {}
        self._dirty: set[tuple[str, int]] = set()
        self._redraw_all = False
        self._render_event = asyncio.Event()
        self._tasks: list[asyncio.Task] = []

        # Tastenlogik: Druck, Doppeldruck, Halten
        self._press_started: dict[int, float] = {}
        self._long_fired: set[int] = set()
        self._long_timers: dict[int, asyncio.TimerHandle] = {}
        self._pending_single: dict[int, asyncio.TimerHandle] = {}
        self._double_armed: dict[int, float] = {}

        #: Belegung samt Seite, die eine gedrückte Taste beim Drücken hatte.
        #: Öffnet der Druck einen Ordner, liegt beim Loslassen längst eine
        #: andere Belegung an dieser Stelle — die darf den Rest des Drucks
        #: nicht abbekommen.
        self._held_slots: dict[int, tuple[str, Slot]] = {}

        # Dial-Stack
        self._stack_index: dict[tuple[str, int], int] = {}
        self._dial_press_started: dict[int, float] = {}
        self._dial_long_timers: dict[int, asyncio.TimerHandle] = {}
        self._dial_long_fired: set[int] = set()

        # Drehrichtungen: gezählte Rasten je Dial und die Richtung, in die
        # zuletzt gedreht wurde.
        self._turn_count: dict[tuple[str, int], int] = {}
        self._turn_direction: dict[tuple[str, int], str] = {}

        # Laufende Multi-Aktionen, je Belegung eine
        self._chains: dict[str, asyncio.Task] = {}
        #: Kontext, mit dem jede Kette gestartet wurde. Daran erkennt
        #: :meth:`pruefe_ketten`, ob ihre Belegung noch existiert.
        self._chain_ctx: dict[str, SlotContext] = {}

        #: Letzte Eingabe je Taste, Dial und Touchstrip. Die nächste Eingabe
        #: derselben Stelle wartet, bis sie durch ist.
        self._eingaben: dict[str, asyncio.Task] = {}

        # Animation
        self._started_at = time.monotonic()

        # Idle-Dimming
        self._last_input = time.monotonic()
        self._dimmed = False
        self._screensaver_task: asyncio.Task | None = None

        self._wallpaper_cache = wallpaper.WallpaperCache()

        # Wischgesten
        #: Welche Minute die Standardanzeige der Neo-Leiste zuletzt zeigte.
        self._leisten_minute = ""
        self._swipe_distance = 0.0
        self._swipe_last_at = 0.0
        self._swipe_blocked_until = 0.0

        # Weiter auf der Seite, die vor dem Beenden offen war, sofern es sie
        # noch gibt.
        profile = self.profile
        gemerkt = runtime.page_state.page(self.key, profile.id)
        self.current_page_id_value = (
            gemerkt if gemerkt in profile.pages else profile.root_page().id
        )

    def __repr__(self) -> str:  # pragma: no cover - nur fürs Log
        return f"<Deck {self.label!r} serial={self.binding.serial!r}>"

    # ======================================================================
    # Stammdaten
    # ======================================================================

    @property
    def serial(self) -> str:
        return self.binding.serial or self.device.info.serial

    @property
    def label(self) -> str:
        return self.binding.name or self.device.info.deck_type or "Deck"

    @property
    def settings(self) -> DeviceSettings:
        return self.binding.device

    @property
    def profile(self) -> Profile:
        return self.runtime.config.profile(self.binding.profile_id)

    @property
    def current_page(self) -> Page:
        return self.runtime.config.page(self.current_page_id_value, self.binding.profile_id)

    def as_dict(self) -> dict[str, Any]:
        """Alles, was die GUI über dieses Deck wissen muss."""
        return {
            **self.device.info.as_dict(),
            "id": self.key,
            "serial": self.serial,
            "name": self.label,
            "profile_id": self.profile.id,
            "current_page_id": self.current_page_id_value,
            "dimmed": self._dimmed,
            "screensaver": self._screensaver_task is not None,
            "settings": self.binding.device.model_dump(mode="json"),
            "order": self.binding.order,
        }

    @property
    def key(self) -> str:
        """Kennung der Bindung — auch dann stabil, wenn nichts angesteckt ist.

        Für die Bindung ohne Seriennummer steht hier
        :data:`PLATZHALTER_KEY`. Die *leere* Seriennummer bleibt in der
        Konfiguration, denn an ihr erkennt die Runtime, welche Bindung ein
        neu angestecktes Deck übernehmen darf. Ansprechbar ist sie damit
        trotzdem: Ein leeres Pfadsegment gibt es in keiner Adresse, und
        ``/api/decks//…`` landete auf der Liste, die kein PATCH kennt.
        """
        return self.binding.serial or PLATZHALTER_KEY

    # ======================================================================
    # Lebenszyklus
    # ======================================================================

    def start(self) -> None:
        """Startet die Schleifen dieses Decks.

        Ist eine davon unerwartet zu Ende gegangen, werden alle neu
        gestartet, statt dass das Deck still ohne Tick oder Animation
        weiterläuft.
        """
        if self._tasks and not any(task.done() for task in self._tasks):
            return
        for task in self._tasks:
            task.cancel()
        self._tasks = [
            asyncio.create_task(self._render_loop(), name=f"render-{self.key}"),
            asyncio.create_task(self._tick_loop(), name=f"tick-{self.key}"),
            asyncio.create_task(self._animation_loop(), name=f"anim-{self.key}"),
        ]

    async def stop(self) -> None:
        await beende_tasks(self._tasks, f"Deck {self.key}")
        self._tasks.clear()

        for timers in (self._long_timers, self._pending_single, self._dial_long_timers):
            for timer in timers.values():
                timer.cancel()
            timers.clear()

        for task in self._chains.values():
            task.cancel()
        self._chains.clear()
        self._chain_ctx.clear()

        self._stop_screensaver()
        self.device.clear()
        self.device.close()

    def attach(self, device: StreamDeckDevice) -> bool:
        """Übernimmt ein bereits geöffnetes Gerät.

        Geöffnet wird im Worker-Thread (USB blockiert), übernommen hier im
        Loop: Aufgaben starten und Ereignisse verschicken geht nur von dort.
        """
        if not device.connected:
            return False
        if self.device is not device:
            self.device.close()
            self.device = device

        info = self.device.info
        if not self.binding.serial and info.serial:
            # Der Platzhalter aus einer Ein-Deck-Config bekommt jetzt seine
            # Seriennummer — ab da findet er sein Gerät wieder.
            self.binding.serial = info.serial
        self.binding.deck_type = info.deck_type or self.binding.deck_type
        if not self.binding.name:
            self.binding.name = info.deck_type or "Deck"

        self.device.on_key = self._key_event_threadsafe
        self.device.on_touch_key = self._touch_key_threadsafe
        self.device.on_dial_rotate = self._dial_rotate_threadsafe
        self.device.on_dial_push = self._dial_push_threadsafe
        self.device.on_touch = self._touch_threadsafe
        self.device.on_disconnect = self._disconnected_threadsafe

        self.device.set_brightness(self.settings.brightness)
        self._dimmed = False
        self._last_input = time.monotonic()
        self._mark_all_dirty()
        self.start()
        log.info("Deck '%s' übernommen (Serial %s)", self.label, self.serial)
        return True

    def detach(self) -> None:
        """Das Gerät ist weg — Zustand zurücksetzen, Bindung behalten."""
        self.device.close()
        self._stop_screensaver()
        # Wurde beim Abziehen gerade eine Taste per Push-to-Talk gehalten,
        # kommt das Loslassen nie. Ein steckengebliebenes Strg macht den
        # ganzen Desktop unbedienbar, deshalb hier ausdrücklich freigeben.
        try:
            self.runtime.input.release_all()
        except Exception:  # pragma: no cover - beim Aufräumen egal
            log.debug("Freigeben hängender Tasten fehlgeschlagen", exc_info=True)

    @property
    def connected(self) -> bool:
        return self.device.connected

    # ======================================================================
    # Navigation (auch die Plugin-Schnittstelle, über DeckView)
    # ======================================================================

    @_im_loop
    def navigate(self, page_id: str) -> None:
        profile = self.profile
        if page_id not in profile.pages:
            self.runtime.notify("warning", texte.t("deck.seite_existiert_nicht", page_id=page_id))
            return
        self.current_page_id_value = page_id
        self.remember_page()
        self._contexts.clear()
        self._mark_all_dirty()
        self.runtime.bus.publish(ev.EVT_PAGE_CHANGED, page_id=page_id, deck=self.key)

    def remember_page(self) -> None:
        """Hält die offene Seite für den nächsten Start fest."""
        config = self.runtime.config
        self.runtime.page_state.remember(
            self.key,
            self.profile.id,
            self.current_page_id_value,
            decks={bindungs_key(binding) for binding in config.decks.values()},
            profile=config.profiles,
        )

    def navigate_home(self) -> None:
        self.navigate(self.profile.root_page().id)

    def navigate_back(self) -> None:
        page = self.profile.pages.get(self.current_page_id_value)
        if page is None or page.parent_id is None:
            self.navigate_home()
            return
        self.navigate(page.parent_id)

    def current_page_id(self) -> str:
        return self.current_page_id_value

    def page_number(self) -> int:
        """1-basierte Position der aktuellen Seite unter ihren Geschwistern."""
        for i, page in enumerate(self.sibling_pages()):
            if page.id == self.current_page_id_value:
                return i + 1
        return 1

    def sibling_pages(self) -> list[Page]:
        profile = self.profile
        current = profile.pages.get(self.current_page_id_value)
        parent_id = current.parent_id if current else None
        # Über ``children`` und nicht über die Dict-Reihenfolge: was der User
        # in der GUI sortiert, ist auch die Reihenfolge beim Wischen.
        return profile.children(parent_id)

    @_im_loop
    def step_page(self, delta: int, *, wrap: bool = True) -> bool:
        """Blättert innerhalb der Geschwister-Seiten weiter."""
        siblings = self.sibling_pages()
        if len(siblings) < 2 or delta == 0:
            return False

        ids = [page.id for page in siblings]
        try:
            position = ids.index(self.current_page_id_value)
        except ValueError:
            position = 0

        target = position + (1 if delta > 0 else -1)
        if wrap:
            target %= len(ids)
        else:
            target = max(0, min(len(ids) - 1, target))

        if ids[target] == self.current_page_id_value:
            return False
        self.navigate(ids[target])
        return True

    # ======================================================================
    # Belegungen und Kontexte
    # ======================================================================

    def base_slot_at(
        self, input_type: str, index: int, page_id: str | None = None
    ) -> Slot | None:
        """Die Belegung, wie sie in der Config steht — ohne Dial-Stack."""
        page = (
            self.runtime.config.page(page_id, self.binding.profile_id)
            if page_id
            else self.current_page
        )
        return page.slots(input_type).get(index)

    def slot_at(self, input_type: str, index: int) -> Slot | None:
        """Die Belegung, die gerade *gilt*.

        Bei einem Dial mit Stack ist das der Eintrag, der obenauf liegt.
        Alles andere — Zeichnen, Drehen, Tippen, Tick — arbeitet dadurch
        unverändert weiter und muss vom Stack nichts wissen.
        """
        slot = self.base_slot_at(input_type, index)
        if slot is None or input_type != "dial" or not slot.stack:
            return slot
        position = self.stack_index(index)
        if position <= 0 or position > len(slot.stack):
            return slot
        return slot.stack[position - 1]

    def stack_index(self, index: int, page_id: str | None = None) -> int:
        return self._stack_index.get((page_id or self.current_page_id_value, index), 0)

    @_im_loop
    def cycle_stack(self, index: int, delta: int = 1) -> bool:
        """Schaltet einen Dial-Stack weiter. ``False`` = da ist kein Stack."""
        page_id = self.current_page_id_value
        slot = self.base_slot_at("dial", index)
        if slot is None or not slot.stack:
            return False
        count = len(slot.stack) + 1
        key = (page_id, index)
        self._stack_index[key] = (self._stack_index.get(key, 0) + delta) % count
        self._contexts.pop(f"{page_id}:dial:{index}", None)
        self._mark_dirty(("dial", index))
        self.runtime.bus.publish(
            ev.EVT_DECK_STATE,
            deck=self.key,
            page_id=page_id,
            dial=index,
            stack_index=self._stack_index[key],
        )
        return True

    def context(
        self,
        input_type: str,
        index: int,
        slot: Slot,
        page_id: str | None = None,
        *,
        suffix: str = "",
    ) -> SlotContext:
        """Kontext je Belegung, mit stabilem ``scratch`` über Aufrufe hinweg.

        ``page_id`` ist die Seite, zu der die Belegung gehört — nicht
        zwangsläufig die gerade sichtbare: ein Tastendruck kann die Seite
        wechseln und wird trotzdem auf seiner Ursprungsseite zu Ende gebracht.

        ``suffix`` trennt Kontexte, die sich Seite und Index teilen — die
        Zweige einer Taste, die Einträge eines Dial-Stacks und die Schritte
        einer Multi-Aktion. Ohne ihn überschrieben sie gegenseitig ihren
        ``scratch``.
        """
        if page_id is None:
            page_id = self.current_page_id_value
        if not suffix and input_type == "dial":
            position = self.stack_index(index, page_id)
            if position:
                suffix = f"stack{position}"
        key = f"{page_id}:{input_type}:{index}" + (f":{suffix}" if suffix else "")
        existing = self._contexts.get(key)
        size = self.groesse(input_type)
        if existing is not None and existing.slot is slot:
            existing.settings = slot.settings
            existing.appearance = slot.appearance
            existing.size = size
            return existing

        registry = self.runtime.registry
        loaded = registry.get(slot.plugin_id)
        ctx = SlotContext(
            action_id=slot.action_id,
            settings=slot.settings,
            appearance=slot.appearance,
            input_type=input_type,  # type: ignore[arg-type]
            index=index,
            page_id=page_id,
            profile_id=self.profile.id,
            size=size,
            services=self.services_for(loaded.directory if loaded else Path()),
            slot=slot,
            scratch=existing.scratch if existing else {},
            deck_serial=self.key,
        )
        self._contexts[key] = ctx
        return ctx

    def services_for(self, plugin_dir: Path) -> Services:
        """Wie ``Runtime._services_for``, aber mit diesem Deck als Runtime.

        Der Unterschied ist der Kern der Mehrgeräte-Unterstützung: Ein
        Plugin, das über seinen ``ctx`` navigiert, navigiert auf dem Deck,
        auf dem es gedrückt wurde.
        """
        services = self.runtime._services_for(plugin_dir)
        services.runtime = self.view
        return services

    def drop_context(self, page_id: str, input_type: str, index: int) -> None:
        prefix = f"{page_id}:{input_type}:{index}"
        for key in [k for k in self._contexts if k == prefix or k.startswith(prefix + ":")]:
            self._contexts.pop(key, None)
        self.pruefe_ketten()

    # ======================================================================
    # Multi-Aktionen
    # ======================================================================

    async def run_steps(
        self, steps: list[Step], ctx: SlotContext, *, repeat: bool = False
    ) -> None:
        """Führt eine Kette aus. Ein zweiter Aufruf löst den ersten ab.

        Die Kette läuft als eigene Aufgabe: Ein ``delay``-Schritt darf sich
        Zeit lassen, ohne dass das Deck währenddessen steht. Genau deshalb
        ist die Kette auch abbrechbar — eine Wiederholschleife bräuchte sonst
        einen Neustart des Backends, um sie wieder loszuwerden.
        """
        usable = [s for s in steps if s.enabled]
        if not usable:
            self.runtime.notify("info", texte.t("deck.multi_aktion_hat_keine"))
            return

        self.stop_steps(ctx)
        key = ctx.key
        task = asyncio.create_task(
            self._run_chain(usable, ctx, repeat), name=f"chain-{self.key}-{key}"
        )
        self._chains[key] = task
        self._chain_ctx[key] = ctx
        task.add_done_callback(lambda t, k=key: self._chain_finished(k, t))

    @_im_loop
    def stop_steps(self, ctx: SlotContext) -> bool:
        task = self._chains.pop(ctx.key, None)
        self._chain_ctx.pop(ctx.key, None)
        if task is None:
            return False
        task.cancel()
        return True

    @_im_loop
    def pruefe_ketten(self) -> None:
        """Bricht Ketten ab, deren Belegung es so nicht mehr gibt.

        Eine wiederholende Kette endet sonst nur durch einen zweiten Druck
        auf ihre Taste. Ist die gelöscht, ersetzt, ihre Seite weg oder das
        Profil gewechselt, gibt es diesen Druck nicht mehr.
        """
        for key, ctx in list(self._chain_ctx.items()):
            if self._kette_gilt(ctx):
                continue
            self._chain_ctx.pop(key, None)
            task = self._chains.pop(key, None)
            if task is not None:
                task.cancel()
                log.info("Kette an %s abgebrochen, ihre Belegung gibt es nicht mehr", key)

    def _kette_gilt(self, ctx: SlotContext) -> bool:
        profile = self.profile
        if ctx.profile_id != profile.id:
            return False
        page = profile.pages.get(ctx.page_id)
        if page is None:
            return False
        mapping = page.slots(ctx.input_type)
        base = mapping.get(ctx.index)
        if base is None:
            return False
        # Gestartet haben kann sie auch ein Zweig der Belegung: Halten,
        # Doppeldruck, eine Drehrichtung oder ein Eintrag im Dial-Stack.
        offen = [base]
        while offen:
            slot = offen.pop()
            if slot is ctx.slot or slot == ctx.slot:
                return True
            offen.extend(
                s for s in (slot.long_press, slot.double_press, slot.turn_left, slot.turn_right)
                if s is not None
            )
            offen.extend(slot.stack)
        return False

    def steps_running(self, ctx: SlotContext) -> bool:
        task = self._chains.get(ctx.key)
        return task is not None and not task.done()

    def _chain_finished(self, key: str, task: asyncio.Task | None = None) -> None:
        # Nur austragen, was noch diese Kette ist: Eine abgebrochene Kette
        # meldet sich womöglich erst, wenn unter demselben Schlüssel schon
        # die nächste läuft.
        if task is None or self._chains.get(key) is task:
            self._chains.pop(key, None)
            self._chain_ctx.pop(key, None)
        self._mark_all_dirty()

    async def _run_chain(self, steps: list[Step], ctx: SlotContext, repeat: bool) -> None:
        while True:
            for position, step in enumerate(steps):
                if step.kind == "delay":
                    await asyncio.sleep(max(0, step.delay_ms) / 1000)
                    continue
                await self._run_step(step, ctx, position)
            if not repeat:
                return
            # Eine Schleife ohne jede Pause würde das Deck und alles
            # Angesprochene fluten — ein Mindestabstand ist Notwehr.
            pause = sum(s.delay_ms for s in steps if s.kind == "delay") / 1000
            await asyncio.sleep(max(0.05, pause))

    async def _run_step(self, step: Step, ctx: SlotContext, position: int) -> None:
        """Löst einen einzelnen Schritt aus — wie ein kurzer Tastendruck."""
        if step.plugin_id == "multi":
            # Ketten in Ketten wären eine hübsche Schleife, die niemand mehr
            # anhält. Elgato lässt sie aus demselben Grund nicht zu.
            self.runtime.notify(
                "warning", texte.t("deck.multi_aktion_kann_keine")
            )
            return

        plugin = self.runtime.registry.instance(step.plugin_id)
        if plugin is None:
            self.runtime._record_error(
                step.plugin_id,
                texte.t("deck.schritt_plugin_nicht_geladen", schritt=position + 1, plugin_id=step.plugin_id),
            )
            return

        step_slot = Slot(
            plugin_id=step.plugin_id,
            action_id=step.action_id,
            settings=step.settings,
            appearance=ctx.appearance,
        )
        step_ctx = self.context(
            ctx.input_type,
            ctx.index,
            step_slot,
            page_id=ctx.page_id,
            suffix=f"step-{step.id}",
        )
        for hook, name in (
            (plugin.on_key_down, "on_key_down"),
            (plugin.on_key_up, "on_key_up"),
        ):
            try:
                await self.runtime._call_hook(hook, step.action_id, step.settings, step_ctx)
            except Exception as exc:
                self.runtime._record_error(
                    step.plugin_id,
                    f"Schritt {position + 1}, {name}({step.action_id}): {exc}",
                    source="plugin",
                    traceback=traceback.format_exc(),
                )
                return

    # ======================================================================
    # Zeichnen
    # ======================================================================

    def request_redraw(self, ctx: SlotContext | None = None) -> None:
        """Threadsicher: sofortiges Neuzeichnen anstoßen."""
        loop = self.runtime._loop
        if loop is None or loop.is_closed():
            return
        if ctx is None:
            loop.call_soon_threadsafe(self._mark_all_dirty)
        else:
            loop.call_soon_threadsafe(
                self._mark_dirty, (ctx.input_type, ctx.index), ctx.page_id
            )

    def _mark_dirty(self, target: tuple[str, int], page_id: str | None = None) -> None:
        if page_id is not None and page_id != self.current_page_id_value:
            return  # Belegung liegt auf einer Seite, die gerade nicht sichtbar ist
        self._dirty.add(target)
        self._render_event.set()

    def _mark_all_dirty(self) -> None:
        self._redraw_all = True
        self._render_event.set()

    async def _render_loop(self) -> None:
        self._mark_all_dirty()
        while True:
            await self._render_event.wait()
            self._render_event.clear()

            # Ein Fehler beim Zusammenstellen darf die Schleife nicht
            # beenden, das Deck stünde sonst bis zum Neustart still.
            try:
                if self._redraw_all:
                    self._redraw_all = False
                    self._dirty.clear()
                    targets = self._all_targets()
                else:
                    targets = sorted(self._dirty)
                    self._dirty.clear()
            except Exception:
                log.exception("Ziele von Deck %s nicht ermittelbar", self.key)
                continue

            for input_type, index in targets:
                try:
                    await self._render_target(input_type, index)
                except Exception:
                    log.exception("Rendern von %s %s fehlgeschlagen", input_type, index)

            # Kurz durchatmen: bündelt Event-Salven (z. B. schnelles Drehen)
            # zu einem Frame statt jedes Delta einzeln zu zeichnen.
            await asyncio.sleep(0.02)

    def groesse(self, input_type: str) -> tuple[int, int]:
        """Die Fläche, auf der eine Belegung dieser Art gezeichnet wird."""
        info = self.device.info
        if input_type == "key":
            return info.key_size
        if input_type == "infobar":
            # Ohne angeschlossenen Neo die Maße seiner Leiste, damit sich
            # die Belegung im Editor vorbereiten lässt.
            return info.screen_size if info.has_infobar else NEO_LEISTE
        return info.segment_size

    def _all_targets(self) -> list[tuple[str, int]]:
        keys = self.device.info.key_count or 8
        # Kein ``or 4`` für die Dials: Ein Deck ohne Drehregler meldet hier
        # zu Recht 0 — ein Stream Deck MK.2 ebenso wie ein virtuelles Deck,
        # das ohne Regler eingerichtet wurde. Der Ersatzwert ließ uns vier
        # Segmente der Größe 0×0 zeichnen, und daran starb die Renderschleife.
        dials = max(0, self.device.info.dial_count)
        ziele = [("key", i) for i in range(keys)] + [("dial", i) for i in range(dials)]
        if self.device.info.has_infobar:
            ziele.append(("infobar", 0))
        return ziele

    async def _render_target(self, input_type: str, index: int) -> None:
        if not self.device.connected:
            return
        # Während der Schoner läuft, gehört ihm das Deck. Ein Plugin, das
        # nebenher ein Neuzeichnen anfordert, würde sonst einzelne Kacheln
        # aus dem Bild stanzen.
        if self._screensaver_task is not None:
            return
        slot = self.slot_at(input_type, index)
        size = self.groesse(input_type)
        # Nichts zu zeichnen, wenn das Gerät für diese Art keine Fläche hat.
        # Ohne die Prüfung liefe alles Weitere auf ein Bild der Größe 0 zu,
        # und Pillow bricht dort mitten im Zeichnen ab.
        if size[0] <= 0 or size[1] <= 0:
            return

        if input_type == "key":
            image = (
                self.runtime.render.empty_slot(size)
                if slot is None
                else await self.render_slot(slot, input_type, index, size)
            )
            await self._zeige_taste(index, image)
            return

        if input_type == "infobar":
            if slot is None:
                # Die Minute merkt sich nur, was wirklich aufs Gerät geht.
                # Eine Vorschau für die GUI darf den Tick nicht glauben
                # lassen, das Gerät zeige schon die neue Uhrzeit.
                self._leisten_minute = time.strftime("%H:%M")
                image = self._standard_leiste(self.current_page, size)
            else:
                image = await self.render_slot(slot, input_type, index, size)
            await self._zeige_leiste(image)
            self._faerbe_touch_tasten()
            return

        # Touchstrip: erst das Seitenbild, dann die Belegung darüber.
        base = await self._wallpaper_segment_async(self.current_page, index, size)

        if slot is None:
            image = base if base is not None else self.runtime.render.blank(size)
        else:
            image = await self.render_slot(
                slot, input_type, index, size, transparent_background=base is not None
            )
            if base is not None:
                merged = base.copy()
                merged.alpha_composite(image.convert("RGBA"))
                image = merged

        await self._zeige_streifen(image, index * size[0])

    def _bild_executor(self):
        return getattr(self.runtime, "_executor", None)

    async def _zeige_taste(self, index: int, image: Image.Image) -> None:
        """Gibt ein Tastenbild aus. Kodiert wird im Executor.

        Das Umwandeln (JPEG fürs Gerät, PNG fürs Overlay) kostet je Kachel
        einige Millisekunden; bei einem großen Raster summiert sich das zu
        einer spürbaren Pause des Loops. Geschrieben wird danach wieder hier,
        in der Reihenfolge, in der die Zeichenschleife die Kacheln abarbeitet.
        """
        device = self.device
        vorbereiten = getattr(device, "prepare_key_image", None)
        if vorbereiten is None:
            device.set_key_image(index, image)
            return
        daten = await asyncio.get_running_loop().run_in_executor(
            self._bild_executor(), vorbereiten, image
        )
        # Inzwischen kann der Schoner das Deck übernommen haben oder das
        # Gerät gewechselt sein; dann gehört dieses Bild nicht mehr dorthin.
        if daten is None or device is not self.device or self._screensaver_task is not None:
            return
        device.write_key_image(index, daten)

    async def _zeige_streifen(self, image: Image.Image, x: int) -> None:
        """Wie :meth:`_zeige_taste`, für ein Segment des Touchstrips."""
        device = self.device
        vorbereiten = getattr(device, "prepare_touchscreen_image", None)
        if vorbereiten is None:
            device.set_touchscreen_image(image, x=x, y=0)
            return
        daten = await asyncio.get_running_loop().run_in_executor(
            self._bild_executor(), vorbereiten, image
        )
        if daten is None or device is not self.device or self._screensaver_task is not None:
            return
        device.write_touchscreen_image(daten, x=x, y=0, width=image.width, height=image.height)

    async def _zeige_leiste(self, image: Image.Image) -> None:
        """Wie :meth:`_zeige_taste`, für die Infoleiste des Neo."""
        device = self.device
        vorbereiten = getattr(device, "prepare_screen_image", None)
        if vorbereiten is None:
            return
        daten = await asyncio.get_running_loop().run_in_executor(
            self._bild_executor(), vorbereiten, image
        )
        if daten is None or device is not self.device or self._screensaver_task is not None:
            return
        device.write_screen_image(daten)

    def _standard_leiste(self, page: Page, size: tuple[int, int]) -> Image.Image:
        """Die Neo-Leiste ohne Belegung: Seitenname, Position, Uhrzeit."""
        geschwister = self.profile.children(page.parent_id)
        nummer = next((i + 1 for i, p in enumerate(geschwister) if p.id == page.id), 1)
        return self.runtime.render.infobar_standard(
            size,
            seite=page.name,
            nummer=nummer,
            anzahl=len(geschwister),
            uhrzeit=time.strftime("%H:%M"),
        )

    async def _leiste_aus(self) -> None:
        """Infoleiste schwarz, Touch-Tasten aus. Für den Schoner.

        Der Schoner bespielt nur die Tasten. Ohne das stünden darunter
        weiter Seitenname und eine Uhr, die nicht mehr weiterläuft.
        """
        info = self.device.info
        if not info.has_infobar:
            return
        vorbereiten = getattr(self.device, "prepare_screen_image", None)
        if vorbereiten is not None:
            daten = await asyncio.get_running_loop().run_in_executor(
                self._bild_executor(), vorbereiten, Image.new("RGB", info.screen_size, "black")
            )
            if daten is not None:
                self.device.write_screen_image(daten)
        setzen = getattr(self.device, "set_touch_key_color", None)
        if setzen is not None:
            for i in range(info.touch_key_count):
                setzen(i, TOUCH_AUS)

    def _faerbe_touch_tasten(self) -> None:
        """Die Touch-Tasten leuchten nur, wenn es etwas zu blättern gibt."""
        info = self.device.info
        if not info.touch_key_count:
            return
        farbe = TOUCH_AN if len(self.sibling_pages()) > 1 else TOUCH_AUS
        setzen = getattr(self.device, "set_touch_key_color", None)
        if setzen is None:
            return
        for i in range(info.touch_key_count):
            setzen(i, farbe)

    async def render_slot(
        self,
        slot: Slot,
        input_type: str,
        index: int,
        size: tuple[int, int],
        *,
        transparent_background: bool = False,
    ) -> Image.Image:
        render = self.runtime.render
        plugin = self.runtime.registry.instance(slot.plugin_id)
        if plugin is None:
            return render.error_slot(size, slot.plugin_id or "?")

        ctx = self.context(input_type, index, slot)
        # Animierte Bilder wählen ihr Einzelbild über die Laufzeit. Steht die
        # Kachel still, ist der Wert belanglos — dann gibt es nur ein Bild.
        ctx.frame_time = time.monotonic() - self._started_at
        if transparent_background and uses_default_background(slot.appearance):
            # Ein Seitenbild liegt darunter. Der Standard-Hintergrund ist
            # deckendes Schwarz und würde es vollständig verdecken — also
            # hier durchsichtig zeichnen. Wer für dieses Segment bewusst
            # eine Farbe gewählt hat, behält sie.
            # Kopie, nicht am Original ändern: ``context`` gibt gecachte
            # Instanzen zurück, die auch die Eingabe-Hooks benutzen.
            ctx = dataclasses.replace(
                ctx,
                appearance=slot.appearance.model_copy(
                    update={"background": TRANSPARENT_BACKGROUND}
                ),
            )
        try:
            image = await self.runtime._call_hook(
                plugin.render, slot.action_id, slot.settings, ctx
            )
        except Exception as exc:
            self.runtime._record_error(
                slot.plugin_id,
                f"render({slot.action_id}): {type(exc).__name__}: {exc}",
                source="plugin",
                traceback=traceback.format_exc(),
            )
            return render.error_slot(size, slot.action_id)

        if not isinstance(image, Image.Image):
            return render.error_slot(size, texte.t("deck.kein_bild"))
        if image.size != size:
            image = image.resize(size, Image.LANCZOS)
        return image

    async def render_preview(
        self, page_id: str, input_type: str, index: int, entry: int | None = None
    ) -> Image.Image:
        """Einzelne Kachel für die GUI-Vorschau zeichnen.

        Nutzt denselben Weg wie das Gerät, damit die Vorschau nicht
        auseinanderläuft.

        ``entry`` wählt bei einem Dial-Stack einen bestimmten Eintrag. Ohne
        Angabe wird gezeigt, was gerade auf dem Gerät steht — der Editor
        fragt dagegen nach dem Eintrag, den er gerade bearbeitet.
        """
        render = self.runtime.render
        profile = self.profile
        page = profile.pages.get(page_id) or profile.root_page()
        slot = page.slots(input_type).get(index)
        size = self.groesse(input_type)
        # Das Seitenbild gehört auch in die Vorschau — sonst zeigte die GUI
        # etwas anderes als das Gerät, und genau dafür ist sie da.
        base = (
            await self._wallpaper_segment_async(page, index, size)
            if input_type == "dial"
            else None
        )

        if slot is None:
            if input_type == "key":
                return render.empty_slot(size)
            if input_type == "infobar":
                return self._standard_leiste(page, size)
            return base if base is not None else render.blank(size)

        # Dial-Stack auflösen.
        live = page_id == self.current_page_id_value
        if input_type == "dial" and slot.stack:
            active = self.stack_index(index, page_id) if live else 0
            position = active if entry is None else entry
            if 0 < position <= len(slot.stack):
                slot = slot.stack[position - 1]
            # Nur der gerade *aktive* Eintrag darf über den Live-Kontext
            # gezeichnet werden — sonst überschriebe die Vorschau eines
            # anderen Eintrags dessen Zwischenspeicher.
            live = live and position == active

        # Vorschau einer *anderen* Seite darf den Live-Kontext nicht stören.
        if not live:
            appearance = slot.appearance
            if base is not None and uses_default_background(appearance):
                appearance = appearance.model_copy(
                    update={"background": TRANSPARENT_BACKGROUND}
                )
            ctx = SlotContext(
                action_id=slot.action_id,
                settings=slot.settings,
                appearance=appearance,
                input_type=input_type,  # type: ignore[arg-type]
                index=index,
                page_id=page_id,
                profile_id=profile.id,
                size=size,
                services=self.services_for(Path()),
                slot=slot,
                deck_serial=self.key,
            )
            plugin = self.runtime.registry.instance(slot.plugin_id)
            if plugin is None:
                return render.error_slot(size, slot.plugin_id or "?")
            try:
                rendered = await self.runtime._call_hook(
                    plugin.render, slot.action_id, slot.settings, ctx
                )
            except Exception:
                return render.error_slot(size, slot.action_id)
            image = (
                rendered if isinstance(rendered, Image.Image) else render.error_slot(size)
            )
        else:
            image = await self.render_slot(
                slot, input_type, index, size, transparent_background=base is not None
            )

        if base is None:
            return image
        merged = base.copy()
        merged.alpha_composite(image.convert("RGBA"))
        return merged

    # -- Touchstrip-Hintergrundbild ---------------------------------------

    def wallpaper_segment(
        self, page: Page, index: int, size: tuple[int, int]
    ) -> Image.Image | None:
        """Der Bildausschnitt für dieses Segment, oder ``None``."""
        return self._segment_aus(self._wallpaper_segments(page), index, size)

    async def _wallpaper_segment_async(
        self, page: Page, index: int, size: tuple[int, int]
    ) -> Image.Image | None:
        """Wie :meth:`wallpaper_segment`, baut ein neues Bild aber im Executor.

        Ein Hintergrund-Plugin zeichnet synchron, und eine Bilddatei will
        geladen und zerlegt werden. Beides gehört nicht in den Loop. Der
        Zwischenspeicher wird nur hier im Loop gelesen und beschrieben.
        """
        bauplan = self._wallpaper_bauplan(page)
        if bauplan is None:
            return None
        key, settings, strip, count = bauplan
        segments = self._wallpaper_cache.get(key)
        if segments is None:
            try:
                segments = await asyncio.get_running_loop().run_in_executor(
                    self._bild_executor(), self.build_wallpaper, settings, strip, count
                )
            except Exception as exc:
                segments = self._wallpaper_fehler(settings, key, exc)
            else:
                self._wallpaper_cache.put(key, segments)
        return self._segment_aus(segments, index, size)

    @staticmethod
    def _segment_aus(
        segments: list[Image.Image], index: int, size: tuple[int, int]
    ) -> Image.Image | None:
        if not segments or index >= len(segments):
            return None
        segment = segments[index]
        if segment.size != size:
            segment = segment.resize(size, Image.LANCZOS)
        return segment.convert("RGBA")

    @staticmethod
    def _source_mtime(source: str) -> float:
        """Änderungszeit einer ``upload:``-Quelle, 0 für alles andere."""
        kind, _, name = source.partition(":")
        if kind != "upload":
            return 0.0
        path = paths.image_path(name)
        return path.stat().st_mtime if path is not None else 0.0

    def _wallpaper_bauplan(self, page: Page):
        """Schlüssel und Eckdaten des Seitenbilds, oder ``None`` ohne Bild."""
        settings = page.touch_wallpaper
        if not settings.enabled or not settings.source:
            return None

        strip = self.device.info.touchscreen_size
        count = max(0, self.device.info.dial_count)
        if count <= 0 or strip[0] <= 0 or strip[1] <= 0:
            return None  # kein Touchstrip, nichts zu zerlegen
        # Die Seiten-ID gehört in den Schlüssel: Sonst zeigte der Cache nach
        # einem Seitenwechsel weiter das Bild der vorigen Seite. Die
        # Änderungszeit ebenso — wer eine Bilddatei austauscht, ohne ihren
        # Namen zu ändern, sähe sonst bis zum Neustart das alte Bild.
        key = (
            page.id,
            settings.source,
            self._source_mtime(settings.source),
            strip,
            count,
            settings.fit,
            settings.opacity,
        )
        return key, settings, strip, count

    def _wallpaper_fehler(self, settings, key, exc: Exception) -> list:
        self.runtime._record_error(
            settings.source, texte.t("deck.hintergrundbild_nicht_ladbar", exc=exc), source="wallpaper"
        )
        # Leeres Ergebnis merken, damit nicht jedes Neuzeichnen erneut
        # scheitert und die Fehlerliste flutet.
        self._wallpaper_cache.put(key, [])
        return []

    def _wallpaper_segments(self, page: Page) -> list[Image.Image]:
        """Die zerlegten Segmente dieser Seite, ggf. aus dem Zwischenspeicher."""
        bauplan = self._wallpaper_bauplan(page)
        if bauplan is None:
            return []
        key, settings, strip, count = bauplan

        cached = self._wallpaper_cache.get(key)
        if cached is not None:
            return cached

        try:
            segments = self.build_wallpaper(settings, strip, count)
        except Exception as exc:
            return self._wallpaper_fehler(settings, key, exc)

        self._wallpaper_cache.put(key, segments)
        return segments

    def build_wallpaper(self, settings, strip, count) -> list[Image.Image]:
        kind, _, name = settings.source.partition(":")

        if kind == "plugin":
            loaded = self.runtime.registry.plugins.get(name)
            if loaded is None or not loaded.enabled or loaded.instance is None:
                raise ValueError(texte.t("deck.plugin_nicht_verfuegbar", name=name))
            image = loaded.instance.render(strip, 0.0)
            if image is None:
                raise ValueError(texte.t("deck.plugin_hat_kein_bild"))
            return wallpaper.split(image, strip, count, settings.fit, settings.opacity)

        if kind == "upload":
            path = paths.image_path(name)
            if path is None:
                raise FileNotFoundError(texte.t("deck.datei_nicht_gefunden", name=name))
            with Image.open(path) as image:
                return wallpaper.load(image, strip, count, settings.fit, settings.opacity)

        raise ValueError(texte.t("deck.unbekannte_quelle", source=settings.source))

    def wallpaper_preview(
        self, source: str, *, fit: str = "cover", opacity: int = 100
    ) -> Image.Image:
        """Baut den Streifen für die GUI-Vorschau."""
        settings = TouchWallpaper(
            enabled=True, source=source, fit=fit, opacity=max(1, min(100, opacity))
        )
        segments = self.build_wallpaper(
            settings, self.device.info.touchscreen_size, self.device.info.dial_count or 4
        )
        width, height = self.device.info.touchscreen_size
        preview = Image.new("RGBA", (width, height), (0, 0, 0, 255))
        for index, segment in enumerate(segments):
            preview.paste(segment, (index * segment.width, 0))
        # Segmentgrenzen andeuten: Über jedem Viertel sitzt ein Dial, das
        # sieht man dem Bild sonst nicht an.
        pen = ImageDraw.Draw(preview)
        step = width // max(1, len(segments) or 1)
        for index in range(1, len(segments)):
            pen.line([(index * step, 0), (index * step, height)], fill=(255, 255, 255, 60))
        return preview

    # ======================================================================
    # Animierte Kacheln
    # ======================================================================

    async def _animation_loop(self) -> None:
        """Zeichnet bewegte Kacheln immer wieder neu.

        Bewusst getrennt vom Tick: Der läuft einmal pro Sekunde und fragt
        Plugins nach ihrem Zustand — für eine Animation viel zu langsam,
        und umgekehrt wäre es Verschwendung, jedes Plugin zehnmal je Sekunde
        zu befragen, nur weil irgendwo ein GIF läuft.

        Neu gezeichnet wird ausschließlich, was sich wirklich bewegt: Jede
        Kachel geht einzeln über USB zum Deck, und die Bandbreite ist das
        knappste Gut, das dieses Gerät hat.
        """
        while True:
            settings = self.settings
            fps = max(1, min(30, settings.animation_fps))
            await asyncio.sleep(1 / fps)

            if not settings.animations or not self.device.connected:
                continue
            if self._screensaver_task is not None:
                continue

            # Ein einzelner Fehler (etwa eine Datei, die gerade gelöscht
            # wird) darf die Schleife nicht beenden, sonst stünden alle
            # Animationen bis zum Neustart.
            try:
                targets = self._animated_targets()
            except Exception:
                log.exception("Animierte Kacheln nicht ermittelbar")
                continue
            if not targets:
                continue
            self._dirty.update(targets)
            self._render_event.set()

    def _animated_targets(self) -> list[tuple[str, int]]:
        page = self.current_page
        targets: list[tuple[str, int]] = []
        for input_type, mapping in page.alle_belegungen():
            for index in mapping:
                slot = self.slot_at(input_type, index)
                if slot is not None and self._is_animated(slot):
                    targets.append((input_type, index))
        return targets

    def _is_animated(self, slot: Slot) -> bool:
        """Bewegt sich an dieser Belegung etwas?"""
        icons = self.runtime.icons
        background = slot.appearance.background
        if background.kind == "image" and icons.is_animated_upload(background.upload):
            return True
        return any(
            icon.kind == "upload" and icons.is_animated_upload(icon.upload)
            for icon in slot.appearance.icon_by_state.values()
        )

    # ======================================================================
    # Tick und Idle-Dimming
    # ======================================================================

    async def _tick_loop(self) -> None:
        while True:
            interval = max(0.1, self.settings.tick_interval_s)
            await asyncio.sleep(interval)
            # Wie bei der Animation: Ein Fehler beendet nur diesen Durchlauf.
            # Stürbe die Schleife, gäbe es weder Tick noch Abdunkeln noch
            # Bildschirmschoner mehr, und niemand bekäme es mit.
            try:
                # Wechselt das System die Zeitzone, sehen ``time.localtime``
                # und ``datetime.now`` das erst nach diesem Aufruf.
                time.tzset()
                await self._tick_once()
            except Exception:
                log.exception("Tick von '%s' fehlgeschlagen", self.label)

    async def _tick_once(self) -> None:
        self.check_idle()
        if not self.device.connected:
            return

        # Die Standardanzeige der Neo-Leiste trägt die Uhrzeit.
        if (
            self.device.info.has_infobar
            and self._screensaver_task is None
            and 0 not in self.current_page.infobar
            and time.strftime("%H:%M") != self._leisten_minute
        ):
            self._mark_dirty(("infobar", 0))

        page = self.current_page
        executor = getattr(self.runtime, "_tick_executor", None)
        for input_type, mapping in page.alle_belegungen():
            for index, slot in list(mapping.items()):
                active = self.slot_at(input_type, index) or slot
                plugin = self.runtime.registry.instance(active.plugin_id)
                # Der leere Hook der Basisklasse muss nicht erst in einen
                # Thread wandern, nur um nichts zu tun.
                if plugin is None or not _ueberschrieben(plugin, "on_tick"):
                    continue
                ctx = self.context(input_type, index, active)
                try:
                    await self.runtime._call_hook(
                        plugin.on_tick, active.action_id, active.settings, ctx,
                        executor=executor,
                    )
                except Exception as exc:
                    self.runtime._record_error(
                        active.plugin_id,
                        f"on_tick({active.action_id}): {exc}",
                        source="plugin",
                    )

    def check_idle(self) -> None:
        settings = self.settings
        if not self.device.connected:
            return
        idle_for = time.monotonic() - self._last_input

        if (
            settings.idle_dim_after_s > 0
            and not self._dimmed
            and idle_for >= settings.idle_dim_after_s
        ):
            self._dimmed = True
            self.device.set_brightness(settings.idle_brightness)
            self._publish_state(dimmed=True)

        saver = settings.screensaver
        if (
            saver.enabled
            and saver.source
            and saver.after_s > 0
            and self._screensaver_task is None
            and idle_for >= saver.after_s
        ):
            self._screensaver_task = asyncio.create_task(
                self._screensaver_loop(), name=f"screensaver-{self.key}"
            )

    def wake(self) -> None:
        self._last_input = time.monotonic()
        self._stop_screensaver()
        if self._dimmed:
            self._dimmed = False
            self.device.set_brightness(self.settings.brightness)
            self._publish_state(dimmed=False)

    def set_brightness(self, percent: int) -> None:
        """Ändert die Helligkeit und sagt es allen: Gerät, Kacheln, Fenster."""
        self.settings.brightness = percent
        self.device.set_brightness(percent)
        self.runtime.save_config()
        self.request_redraw()
        self.runtime.bus.publish(
            ev.EVT_CONFIG_CHANGED, reason="brightness", deck=self.key, brightness=percent
        )

    def _publish_state(self, **extra: Any) -> None:
        self.runtime.bus.publish(ev.EVT_DEVICE_STATE, **{**self.as_dict(), **extra})

    def _publish_state_threadsafe(self, **extra: Any) -> None:
        loop = self.runtime._loop
        if loop is not None and not loop.is_closed():
            loop.call_soon_threadsafe(lambda: self._publish_state(**extra))

    # ======================================================================
    # Bildschirmschoner
    # ======================================================================

    def _stop_screensaver(self) -> None:
        """Beendet den Schoner und holt das normale Bild zurück."""
        task = self._screensaver_task
        if task is None:
            return
        self._screensaver_task = None
        task.cancel()
        self.device.set_brightness(
            self.settings.idle_brightness if self._dimmed else self.settings.brightness
        )
        # Der Schoner hat jede Kachel überschrieben — alles neu zeichnen.
        self._mark_all_dirty()
        self._publish_state(screensaver=False)

    def start_screensaver_now(self) -> None:
        """Startet den Schoner sofort — für den Ausprobieren-Knopf."""
        if self._screensaver_task is not None:
            return
        self._screensaver_task = asyncio.create_task(
            self._screensaver_loop(), name=f"screensaver-{self.key}"
        )

    async def _screensaver_loop(self) -> None:
        """Zeigt den Schoner, bis die Aufgabe abgebrochen wird."""
        try:
            await self._leiste_aus()
            await self._screensaver_zeigen()
        finally:
            # Endet der Schoner von selbst (Fehler im Plugin, keine Bilder),
            # gehört das Deck wieder seiner Belegung. Ohne das bliebe die
            # Aufgabe eingetragen, und das Deck zeichnete nichts mehr, bis
            # jemand eine Taste drückt. Beim Abbrechen hat
            # :meth:`_stop_screensaver` das schon erledigt.
            if self._screensaver_task is asyncio.current_task():
                self._screensaver_task = None
                self.device.set_brightness(
                    self.settings.idle_brightness if self._dimmed else self.settings.brightness
                )
                self._mark_all_dirty()
                self._publish_state(screensaver=False)

    async def _screensaver_zeigen(self) -> None:
        settings = self.settings.screensaver
        layout = screensaver.layout(
            self.device.info.key_size,
            self.device.info.key_count or 8,
            self.device.info.touchscreen_size,
            self.device.info.key_columns,
        )

        try:
            # Im Executor: Ein GIF will Bild für Bild dekodiert werden.
            frames, plugin = await asyncio.get_running_loop().run_in_executor(
                self._bild_executor(), self.screensaver_source, settings.source, layout
            )
        except Exception as exc:
            self.runtime._record_error(
                settings.source, texte.t("deck.schoner_nicht_ladbar", exc=exc), source="screensaver"
            )
            return

        if frames is None and plugin is None:
            return

        self.device.set_brightness(settings.brightness)
        self._publish_state(screensaver=True)

        started = time.monotonic()
        try:
            if plugin is not None:
                await self._run_screensaver_plugin(plugin, layout, settings, started)
            else:
                await self._run_screensaver_frames(frames)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self.runtime._record_error(
                settings.source,
                texte.t("deck.schoner_abgebrochen", exc=exc),
                source="screensaver",
                traceback=traceback.format_exc(),
            )

    def screensaver_source(self, source: str, layout) -> tuple[list | None, Any]:
        """Löst ``upload:…`` bzw. ``plugin:…`` auf."""
        kind, _, name = source.partition(":")

        if kind == "plugin":
            loaded = self.runtime.registry.plugins.get(name)
            if loaded is None or not loaded.enabled or loaded.instance is None:
                raise ValueError(texte.t("deck.schoner_plugin_nicht_verfuegbar", name=name))
            return None, loaded.instance

        if kind == "upload":
            path = paths.image_path(name)
            if path is None:
                raise FileNotFoundError(texte.t("deck.datei_nicht_gefunden", name=name))
            with Image.open(path) as image:
                return (
                    screensaver.load_frames(image, layout, self.settings.screensaver.fit),
                    None,
                )

        raise ValueError(texte.t("deck.unbekannte_schoner_quelle", source=source))

    async def _run_screensaver_frames(self, frames: list) -> None:
        """Spielt vorbereitete Einzelbilder ab."""
        if not frames:
            return
        if len(frames) == 1:
            self._show_screensaver_frame(frames[0].keys, frames[0].strip)
            # Nichts mehr zu tun — schlafen, bis jemand das Deck anfasst.
            while True:
                await asyncio.sleep(3600)

        while True:
            for frame in frames:
                self._show_screensaver_frame(frame.keys, frame.strip)
                await asyncio.sleep(frame.duration_s)

    def _schoner_bild(self, plugin, layout, fit: str, elapsed: float) -> tuple | None:
        """Lässt ein Plugin zeichnen und zerlegt das Bild. ``None`` = nichts Neues.

        Damit ein Plugin etwas pro Taste zeigen kann, muss es wissen, wo die
        Schnitte verlaufen. Es gibt nur eine Instanz für alle Decks und die
        Vorschau, deshalb wird das Layout vor jedem Bild gesetzt und bis zum
        Ende des Zeichnens festgehalten.
        """
        with _SCHONER_SPERRE:
            plugin.deck_layout = layout
            image = plugin.render(layout.canvas, elapsed)
        if image is None:
            return None
        return screensaver.split(screensaver.fit(image, layout.canvas, fit), layout)

    async def _run_screensaver_plugin(self, plugin, layout, settings, started: float) -> None:
        """Lässt ein Plugin zeichnen — einmalig oder fortlaufend."""
        loop = asyncio.get_running_loop()

        while True:
            elapsed = time.monotonic() - started
            try:
                # Im Executor: ``render`` ist synchroner Plugin-Code, und ein
                # langsamer Schoner hielte sonst alles an.
                teile = await loop.run_in_executor(
                    self._bild_executor(), self._schoner_bild,
                    plugin, layout, settings.fit, elapsed,
                )
            except Exception as exc:
                self.runtime._record_error(
                    plugin.manifest.id,
                    texte.t("deck.schoner_render", exc=exc),
                    source="plugin",
                    traceback=traceback.format_exc(),
                )
                return

            if teile is not None:
                keys, strip = teile
                self._show_screensaver_frame(keys, strip)

            interval = getattr(plugin, "interval_s", 0.0)
            if interval <= 0:
                while True:
                    await asyncio.sleep(3600)
            await asyncio.sleep(max(screensaver.MIN_FRAME_S, interval))

    def _show_screensaver_frame(self, keys: list, strip) -> None:
        if not self.device.connected:
            return
        for index, image in enumerate(keys):
            self.device.set_key_image(index, image)
        if strip is not None:
            self.device.set_touchscreen_image(strip, x=0, y=0)

    def screensaver_preview(self, source: str, layout) -> Image.Image:
        """Baut ein Vorschaubild, wie der Schoner auf dem Deck ankommt.

        Nicht einfach die Quelldatei ausliefern: Interessant ist ja gerade,
        wie das Motiv nach dem Zerschneiden wirkt. Die Fugen werden deshalb
        schwarz eingezeichnet — was dort verschwindet, sieht man später am
        Gerät auch nicht.
        """
        frames, plugin = self.screensaver_source(source, layout)
        if plugin is not None:
            teile = self._schoner_bild(plugin, layout, self.settings.screensaver.fit, 0.0)
            if teile is None:
                raise ValueError(texte.t("deck.plugin_hat_kein_bild"))
            keys, strip = teile
        else:
            if not frames:
                raise ValueError(texte.t("deck.kein_einzelbild_gefunden"))
            keys, strip = frames[0].keys, frames[0].strip

        preview = Image.new("RGBA", layout.canvas, (0, 0, 0, 255))
        for (x, y, w, h), image in zip(layout.keys, keys):
            preview.paste(image.resize((w, h), Image.LANCZOS), (x, y))
        if strip is None:
            return preview
        x, y, w, h = layout.strip
        preview.paste(strip.resize((w, h), Image.LANCZOS), (x, y))
        return preview

    # ======================================================================
    # Eingaben — Einstieg aus dem Reader-Thread
    # ======================================================================

    def _dispatch(self, coro_factory, stelle: str = "") -> None:
        loop = self.runtime._loop
        if loop is None or loop.is_closed():
            return
        loop.call_soon_threadsafe(self._reihe_ein, stelle, coro_factory)

    def _reihe_ein(self, stelle: str, coro_factory) -> None:
        """Startet eine Eingabe erst, wenn die vorige derselben Stelle durch ist.

        Jede Eingabe läuft als eigene Aufgabe, und synchrone Hooks landen im
        Thread-Pool. Ohne diese Reihe liefe das Loslassen einer Taste schon,
        während ihr Drücken noch arbeitet, und ein Push-to-Talk ließe los,
        bevor es gedrückt hat. Gereiht wird je Stelle, nicht je Deck: Ein
        langsamer Hook auf einer Taste hält die übrigen nicht auf.
        """
        vorher = self._eingaben.get(stelle)

        async def nacheinander() -> None:
            if vorher is not None and not vorher.done():
                await asyncio.wait([vorher])
            await coro_factory()

        task = starte_task(nacheinander(), f"Eingabe an Deck {self.key}")
        self._eingaben[stelle] = task

        def fertig(t: asyncio.Task) -> None:
            if self._eingaben.get(stelle) is t:
                self._eingaben.pop(stelle, None)

        task.add_done_callback(fertig)

    def _key_event_threadsafe(self, index: int, pressed: bool) -> None:
        self._dispatch(lambda: self.handle_key(index, pressed), f"key:{index}")

    def _dial_rotate_threadsafe(self, index: int, delta: int) -> None:
        self._dispatch(lambda: self.handle_dial_rotate(index, delta), f"dial:{index}")

    def _dial_push_threadsafe(self, index: int, pressed: bool) -> None:
        self._dispatch(lambda: self.handle_dial_push(index, pressed), f"dial:{index}")

    def _touch_threadsafe(self, kind: str, value: dict) -> None:
        self._dispatch(lambda: self.handle_touch(kind, value), "touch")

    def _touch_key_threadsafe(self, index: int, pressed: bool) -> None:
        self._dispatch(lambda: self.handle_touch_key(index, pressed), f"touchkey:{index}")

    def _disconnected_threadsafe(self) -> None:
        self._publish_state_threadsafe()

    # -- Tasten ------------------------------------------------------------

    async def handle_touch_key(self, index: int, pressed: bool) -> None:
        """Die Touch-Tasten neben der Neo-Leiste: links zurück, rechts weiter.

        Genau das tun sie auch in Elgatos Software. Belegen lassen sie sich
        dort nicht, und eine eigene Belegung bräuchte ein eigenes Raster im
        Editor für zwei Tasten ohne Bild.
        """
        self.wake()
        if not pressed:
            return
        self.step_page(-1 if index == 0 else 1)

    async def handle_key(self, index: int, pressed: bool) -> None:
        """Verteilt einen Tastendruck auf Druck, Doppeldruck oder Halten.

        Der Grundsatz: **Wer nichts Zweites hinterlegt hat, wartet auch auf
        nichts.** Eine Taste mit nur einer Aktion löst weiterhin im Moment
        des Drückens aus. Erst wer Doppeldruck oder Halten belegt, kauft
        sich die dafür nötige Verzögerung ein — bei Elgato ist das genauso,
        und anders ginge es auch nicht: Ob ein zweiter Druck folgt, weiß man
        erst hinterher.
        """
        self.wake()
        if pressed:
            await self._on_key_down(index)
            return
        await self._on_key_up(index)

    async def _on_key_down(self, index: int) -> None:
        slot = self.slot_at("key", index)
        if slot is None:
            return

        # Zweiter Druck innerhalb des Fensters → Doppeldruck.
        pending = self._pending_single.pop(index, None)
        if pending is not None:
            pending.cancel()
            held = self._held_slots.get(index)
            page_id = held[0] if held else self.current_page_id_value
            base = held[1] if held else slot
            self._double_armed.pop(index, None)
            if base.double_press is not None:
                self._held_slots[index] = (page_id, base)
                self._press_started[index] = time.monotonic()
                self._long_fired.discard(index)
                self._double_armed[index] = time.monotonic()
                await self._fire_key(
                    base.double_press, index, page_id, down=True, branch="double"
                )
                return

        # Die Taste gehört ab jetzt dieser Belegung — auch wenn der Druck
        # gleich die Seite wechselt.
        page_id = self.current_page_id_value
        self._held_slots[index] = (page_id, slot)
        self._press_started[index] = time.monotonic()
        self._long_fired.discard(index)

        if slot.long_press is None and slot.double_press is None:
            # Ohne Zweitbelegung sofort auslösen — kein künstlicher Verzug.
            await self._fire_key(slot, index, page_id, down=True)
            return

        if slot.long_press is not None:
            loop = asyncio.get_running_loop()
            delay = max(0.05, self.settings.long_press_ms / 1000)
            self._long_timers[index] = loop.call_later(
                delay,
                lambda: starte_task(self._fire_long_press(index), f"Halten an Deck {self.key}"),
            )

    async def _on_key_up(self, index: int) -> None:
        timer = self._long_timers.pop(index, None)
        if timer is not None:
            timer.cancel()
        started = self._press_started.pop(index, None)
        held = self._held_slots.get(index)
        if held is None:
            # Kein zugehöriger Druck (z. B. Taste war beim Start schon unten).
            self._long_fired.discard(index)
            return
        page_id, slot = held

        # Doppeldruck läuft gerade — nur noch das Loslassen nachreichen.
        if self._double_armed.pop(index, None) is not None:
            self._held_slots.pop(index, None)
            if slot.double_press is not None:
                await self._fire_key(
                    slot.double_press, index, page_id, down=False, branch="double"
                )
            return

        if index in self._long_fired:
            self._long_fired.discard(index)
            self._held_slots.pop(index, None)
            if slot.long_press is not None:
                await self._fire_key(slot.long_press, index, page_id, down=False, long=True)
            return

        if slot.double_press is not None:
            # Jetzt entscheidet sich nichts: Erst wenn das Fenster ohne
            # zweiten Druck verstreicht, war es ein einfacher Druck.
            loop = asyncio.get_running_loop()
            window = max(0.08, self.settings.double_press_ms / 1000)
            elapsed = time.monotonic() - started if started else 0.0
            self._pending_single[index] = loop.call_later(
                max(0.02, window - elapsed),
                lambda: starte_task(
                    self._fire_pending_single(index), f"Einfachdruck an Deck {self.key}"
                ),
            )
            return

        self._held_slots.pop(index, None)

        if slot.long_press is not None and started is not None:
            # Kurzer Druck: jetzt nachholen, was beim Drücken verzögert wurde.
            await self._fire_key(slot, index, page_id, down=True)

        await self._fire_key(slot, index, page_id, down=False)

    async def _fire_pending_single(self, index: int) -> None:
        """Das Fenster für einen zweiten Druck ist zu — es war ein einfacher."""
        self._pending_single.pop(index, None)
        held = self._held_slots.pop(index, None)
        if held is None:
            return
        page_id, slot = held
        await self._fire_key(slot, index, page_id, down=True)
        await self._fire_key(slot, index, page_id, down=False)

    async def _fire_long_press(self, index: int) -> None:
        held = self._held_slots.get(index)
        if held is None:
            return
        page_id, slot = held
        if slot.long_press is None:
            return
        if index not in self._press_started:
            return
        self._long_fired.add(index)
        await self._fire_key(slot.long_press, index, page_id, down=True, long=True)

    async def _fire_key(
        self,
        slot: Slot,
        index: int,
        page_id: str,
        *,
        down: bool,
        long: bool = False,
        branch: str = "",
    ) -> None:
        plugin = self.runtime.registry.instance(slot.plugin_id)
        if plugin is None:
            self.runtime._record_error(
                slot.plugin_id, texte.t("deck.plugin_nicht_geladen", plugin_id=slot.plugin_id)
            )
            return
        # Jeder Zweig einer Taste bekommt seinen eigenen Kontext: Druck,
        # Doppeldruck und Halten sind verschiedene Belegungen und dürfen sich
        # ihren Zwischenspeicher nicht gegenseitig überschreiben.
        suffix = branch or ("long" if long else "")
        ctx = self.context("key", index, slot, page_id=page_id, suffix=suffix)
        ctx.is_long_press = long
        hook = plugin.on_key_down if down else plugin.on_key_up
        try:
            await self.runtime._call_hook(hook, slot.action_id, slot.settings, ctx)
        except Exception as exc:
            self.runtime._record_error(
                slot.plugin_id,
                f"{'on_key_down' if down else 'on_key_up'}({slot.action_id}): {exc}",
                source="plugin",
                traceback=traceback.format_exc(),
            )
        self._mark_dirty(("key", index), page_id)

    # -- Dials -------------------------------------------------------------

    async def handle_dial_rotate(self, index: int, delta: int) -> None:
        """Drehen — entweder als Delta an die Grundaktion oder als Auslöser.

        Zwei Betriebsarten, und die Belegung entscheidet:

        * **Ohne Richtungsbelegung** bekommt die Grundaktion das Delta und
          regelt damit stufenlos. Das ist der Normalfall (Lautstärke,
          Helligkeit) und bleibt unverändert.
        * **Mit Richtungsbelegung** wirkt jede Drehung wie ein kurzer Druck
          auf die hinterlegte Action — „nächster Titel“, „Szene weiter“.
          Ausgelöst wird nach je ``turn_every`` Rasten, nicht bei jeder:
          Ein zügiger Dreh sind schnell fünfzehn davon.
        """
        self.wake()
        slot = self.slot_at("dial", index)
        if slot is None:
            return

        # Richtung immer mitführen, auch wenn diese Seite nicht belegt ist:
        # Wer zwei Rasten vor und eine zurück dreht, hat nicht drei in eine
        # Richtung gedreht, und der Zähler darf das nicht anders sehen.
        direction = "left" if delta < 0 else "right"
        key = (self.current_page_id_value, index)
        if self._turn_direction.get(key) != direction:
            self._turn_direction[key] = direction
            self._turn_count[key] = 0

        branch = slot.turn_left if delta < 0 else slot.turn_right
        if branch is not None:
            await self._fire_turn(index, delta, slot, branch, key)
            return

        plugin = self.runtime.registry.instance(slot.plugin_id)
        if plugin is None:
            return
        ctx = self.context("dial", index, slot)
        try:
            await self.runtime._call_hook(
                plugin.on_dial_rotate, slot.action_id, slot.settings, delta, ctx
            )
        except Exception as exc:
            self.runtime._record_error(
                slot.plugin_id, f"on_dial_rotate({slot.action_id}): {exc}", source="plugin"
            )
        self._mark_dirty(("dial", index))

    async def _fire_turn(
        self, index: int, delta: int, slot: Slot, branch: Slot, key: tuple[str, int]
    ) -> None:
        """Zählt Rasten und löst aus, sobald genug zusammengekommen sind."""
        direction = "left" if delta < 0 else "right"
        self._turn_count[key] = self._turn_count.get(key, 0) + abs(delta)
        every = max(1, slot.turn_every)
        if self._turn_count[key] < every:
            return
        self._turn_count[key] -= every

        page_id = self.current_page_id_value
        plugin = self.runtime.registry.instance(branch.plugin_id)
        if plugin is None:
            self.runtime._record_error(
                branch.plugin_id, texte.t("deck.plugin_nicht_geladen", plugin_id=branch.plugin_id)
            )
            return

        # Wie ein kurzer Druck: erst down, dann up. Damit funktionieren auch
        # Actions auf einem Dial, die eigentlich für Tasten gedacht sind.
        ctx = self.context("dial", index, branch, page_id=page_id, suffix=f"turn-{direction}")
        for hook, name in (
            (plugin.on_key_down, "on_key_down"),
            (plugin.on_key_up, "on_key_up"),
        ):
            try:
                await self.runtime._call_hook(hook, branch.action_id, branch.settings, ctx)
            except Exception as exc:
                self.runtime._record_error(
                    branch.plugin_id,
                    f"{name}({branch.action_id}) beim Drehen: {exc}",
                    source="plugin",
                    traceback=traceback.format_exc(),
                )
                break
        self._mark_dirty(("dial", index))

    async def handle_dial_push(self, index: int, pressed: bool) -> None:
        """Druck auf einen Dial — und bei einem Stack das Weiterschalten.

        Liegt auf dem Dial ein Stack, schaltet **langes Drücken** zum
        nächsten Eintrag. Der kurze Druck bleibt bei der Aktion: Wer einen
        Dial drückt, will meistens stummschalten, nicht umschalten. Ohne
        Stack ändert sich nichts — dann löst der Druck sofort aus.
        """
        base = self.base_slot_at("dial", index)
        self.wake()

        if base is None:
            return

        if not base.stack:
            if pressed:
                await self._fire_dial_push(index)
            return

        if pressed:
            self._dial_press_started[index] = time.monotonic()
            self._dial_long_fired.discard(index)
            loop = asyncio.get_running_loop()
            delay = max(0.05, self.settings.long_press_ms / 1000)
            self._dial_long_timers[index] = loop.call_later(
                delay, lambda: self._cycle_stack_from_hold(index)
            )
            return

        timer = self._dial_long_timers.pop(index, None)
        if timer is not None:
            timer.cancel()
        self._dial_press_started.pop(index, None)
        if index in self._dial_long_fired:
            self._dial_long_fired.discard(index)
            return
        await self._fire_dial_push(index)

    def _cycle_stack_from_hold(self, index: int) -> None:
        if index not in self._dial_press_started:
            return
        self._dial_long_fired.add(index)
        self.cycle_stack(index)

    async def fire_slot(self, input_type: str, index: int, page_id: str) -> bool:
        """Löst eine Belegung aus, ohne auf ihre Seite zu wechseln.

        Für Auslöser von außen, etwa einen KI-Assistenten: Die Taste wirkt
        wie ein kurzer Druck, das Deck zeigt dabei weiter, was es zeigte.
        Doppeldruck und Halten bleiben außen vor, gemeint ist die Belegung
        selbst. Ein Dial wird gedrückt, nicht gedreht.
        """
        seite = self.profile.pages.get(page_id)
        if seite is None or input_type not in ("key", "dial"):
            return False
        slot = seite.slots(input_type).get(index)
        if slot is None:
            return False
        if input_type == "key":
            await self._fire_key(slot, index, page_id, down=True)
            await self._fire_key(slot, index, page_id, down=False)
            return True
        # Wie ein echter Druck trifft es den Eintrag, der im Stapel oben liegt.
        position = self.stack_index(index, page_id)
        if 0 < position <= len(slot.stack):
            slot = slot.stack[position - 1]
        plugin = self.runtime.registry.instance(slot.plugin_id)
        if plugin is None:
            self.runtime._record_error(
                slot.plugin_id, texte.t("deck.plugin_nicht_geladen", plugin_id=slot.plugin_id)
            )
            return False
        ctx = self.context("dial", index, slot, page_id=page_id)
        try:
            await self.runtime._call_hook(plugin.on_dial_push, slot.action_id, slot.settings, ctx)
        except Exception as exc:
            self.runtime._record_error(
                slot.plugin_id, f"on_dial_push({slot.action_id}): {exc}", source="plugin"
            )
        self._mark_dirty(("dial", index), page_id)
        return True

    async def _fire_dial_push(self, index: int) -> None:
        slot = self.slot_at("dial", index)
        if slot is None:
            return
        plugin = self.runtime.registry.instance(slot.plugin_id)
        if plugin is None:
            return
        ctx = self.context("dial", index, slot)
        try:
            await self.runtime._call_hook(
                plugin.on_dial_push, slot.action_id, slot.settings, ctx
            )
        except Exception as exc:
            self.runtime._record_error(
                slot.plugin_id, f"on_dial_push({slot.action_id}): {exc}", source="plugin"
            )
        self._mark_dirty(("dial", index))

    # -- Touchstrip --------------------------------------------------------

    async def handle_touch(self, kind: str, value: dict) -> None:
        self.wake()
        x = int(value.get("x", 0))
        y = int(value.get("y", 0))

        # Die Geste klassifiziert die Firmware, nicht wir — dieses Protokoll
        # zeigt, was tatsächlich ankommt, wenn Wischen mal nicht greift.
        log.debug("Touch %-5s %s", kind, value)

        # Wischen gehört dem Gerät, Tippen den Plugins: eine Wischgeste über
        # den Streifen blättert die Seite weiter und wird deshalb nicht mehr
        # an die Belegung darunter durchgereicht.
        if kind == "drag" and self._handle_swipe(value):
            return

        segment_width = max(1, self.device.info.segment_size[0])
        index = max(0, min((self.device.info.dial_count or 4) - 1, x // segment_width))

        slot = self.slot_at("dial", index)
        if slot is None:
            return
        plugin = self.runtime.registry.instance(slot.plugin_id)
        if plugin is None:
            return

        ctx = self.context("dial", index, slot)
        local_x = x - index * segment_width
        try:
            await self.runtime._call_hook(
                plugin.on_touch, slot.action_id, slot.settings, local_x, y, ctx
            )
        except Exception as exc:
            self.runtime._record_error(
                slot.plugin_id, f"on_touch({slot.action_id}): {exc}", source="plugin"
            )
        self._mark_dirty(("dial", index))

    def _handle_swipe(self, value: dict) -> bool:
        """Wertet eine Wischgeste auf dem Touchstrip aus.

        Das Gerät meldet einen durchgehenden Wisch nicht als ein Ereignis,
        sondern in Teilstrecken von je rund 40–120 px — gemessen auf einem
        800 px breiten Streifen. Jede Teilstrecke einzeln zu bewerten hieße,
        die meisten Wischer zu verpassen. Deshalb werden aufeinanderfolgende
        Teilstrecken zu einer Geste aufaddiert und erst gemeinsam bewertet.

        Nach links wischen blättert vorwärts — dieselbe Richtung wie beim
        Umblättern auf einem Telefon.

        Liefert immer ``True``: eine Wischbewegung gehört dem Gerät, nicht
        der Belegung darunter. Andernfalls würde eine zu kurze Teilstrecke
        als Tippen durchgereicht und mitten im Wischen etwa stummschalten.
        """
        settings = self.settings
        if not settings.swipe_switches_page:
            return False

        start_x = int(value.get("x", 0))
        end_x = int(value.get("x_out", start_x))
        start_y = int(value.get("y", 0))
        end_y = int(value.get("y_out", start_y))
        distance = end_x - start_x

        now = time.monotonic()

        # Neue Geste, wenn seit der letzten Teilstrecke eine Pause lag — oder
        # wenn die Richtung kippt: ein Wisch geht in genau eine Richtung, und
        # zwei entgegengesetzte Wischer dürfen sich nicht gegenseitig
        # aufheben.
        gap = now - self._swipe_last_at > SWIPE_GESTURE_GAP_S
        reversed_direction = distance * self._swipe_distance < 0
        if gap or reversed_direction:
            self._swipe_distance = 0.0

        self._swipe_last_at = now

        # Senkrechtes Streifen soll nicht blättern.
        if abs(end_y - start_y) > abs(distance):
            return True

        self._swipe_distance += distance
        threshold = max(10, settings.swipe_min_distance)
        if abs(self._swipe_distance) < threshold:
            return True

        # Eine kurze Sperre nach dem Wechsel: die restlichen Teilstrecken
        # desselben Wischs sollen nicht gleich mehrere Seiten weiterblättern.
        if now >= self._swipe_blocked_until:
            direction = 1 if self._swipe_distance < 0 else -1
            if self.step_page(direction, wrap=settings.swipe_wraps):
                log.debug("Seitenwechsel per Wischen (%+d px)", round(self._swipe_distance))
            self._swipe_blocked_until = now + SWIPE_COOLDOWN_S

        self._swipe_distance = 0.0
        return True

    # ======================================================================
    # Config-Änderungen
    # ======================================================================

    @_im_loop
    def switch_profile(self, name: str = "") -> bool:
        """Auf ein anderes Profil umschalten — nach Kennung oder Namen.

        Die Kennung ist eindeutig. Der Name bleibt möglich, weil ältere
        Belegungen ihn gespeichert haben; tragen ihn mehrere Profile, gewinnt
        das für dieses Deck. Leer bedeutet „zurück", wie bei Elgato auch.
        """
        if not name:
            ziel = self._voriges_profil
            if not ziel or ziel == self.binding.profile_id:
                return False
            if ziel not in self.runtime.config.profiles:
                # Das vorige Profil wurde inzwischen gelöscht.
                self._voriges_profil = ""
                return False
        else:
            ziel = self._finde_profil(name.strip())
            if not ziel or ziel == self.binding.profile_id:
                return False

        self._voriges_profil = self.binding.profile_id
        # Von Hand gewählt schlägt geliehen: Wer selbst umschaltet, will
        # nicht beim nächsten Fensterwechsel zurückgeworfen werden.
        self._auto_grundprofil = ""
        self.binding.profile_id = ziel
        self.runtime.save_config()
        self.apply_config()
        self.runtime.bus.publish(
            ev.EVT_CONFIG_CHANGED, reason="profile_switched", deck=self.key
        )
        return True

    def _finde_profil(self, bezug: str) -> str:
        profile = self.runtime.config.profiles
        if bezug in profile:
            return bezug
        gesucht = bezug.casefold()
        treffer = [p for p in profile.values() if p.name.strip().casefold() == gesucht]
        if not treffer:
            return ""
        # Profile gehören keinem Deck. Was dieses gerade zeigt oder zuletzt
        # zeigte, geht vor, was ein anderes zeigt, kommt zuletzt.
        fremd = {b.profile_id for b in self.runtime.config.decks.values()
                 if b is not self.binding}
        return min(treffer, key=lambda p: (
            p.id != self.binding.profile_id, p.id != self._voriges_profil, p.id in fremd,
        )).id

    @property
    def base_profile_id(self) -> str:
        """Das von Hand gewählte Profil, auch während ein Fenster eines leiht."""
        return self._auto_grundprofil or self.binding.profile_id

    @_im_loop
    def auto_profil(self, profile_id: str | None) -> bool:
        """Vom Fensterwechsel gesteuerter Profilwechsel.

        Getrennt von :meth:`switch_profile`, weil der Rückweg ein anderer
        ist: Nach einem Wechsel von Hand gilt das gewählte Profil, bis
        jemand wieder etwas wählt. Ein automatischer Wechsel dagegen ist
        geliehen — passt kein Programm mehr, kommt zurück, was vorher stand.
        """
        if profile_id is None:
            if not self._auto_grundprofil:
                return False
            ziel, self._auto_grundprofil = self._auto_grundprofil, ""
            if ziel not in self.runtime.config.profiles:
                return False
        else:
            if profile_id not in self.runtime.config.profiles:
                return False
            if profile_id == self.binding.profile_id:
                return False
            ziel = profile_id
            if not self._auto_grundprofil:
                self._auto_grundprofil = self.binding.profile_id

        self.binding.profile_id = ziel
        self.apply_config()
        self.runtime.bus.publish(
            ev.EVT_CONFIG_CHANGED, reason="profile_switched", deck=self.key
        )
        return True

    @_im_loop
    def apply_config(self) -> None:
        """Nach einer Änderung an der Config alles Abhängige auffrischen."""
        profile = self.profile
        # Ein gelöschtes Profil taugt nicht mehr als Rückweg.
        profile_ids = self.runtime.config.profiles
        if self._voriges_profil not in profile_ids:
            self._voriges_profil = ""
        if self._auto_grundprofil not in profile_ids:
            self._auto_grundprofil = ""
        self.pruefe_ketten()
        if self.current_page_id_value not in profile.pages:
            self.current_page_id_value = profile.root_page().id
        self.remember_page()
        self._contexts.clear()
        self._wallpaper_cache.clear()
        # Ein Dial-Stack kann kürzer geworden sein — dann zeigte der gemerkte
        # Eintrag ins Leere.
        self._stack_index.clear()
        self._turn_count.clear()
        self._turn_direction.clear()
        # Ein laufender Schoner hätte noch die alte Quelle und die alte
        # Helligkeit — beim nächsten Ruhezeitpunkt startet er ohnehin neu.
        self._stop_screensaver()
        self.device.set_brightness(
            self.settings.idle_brightness if self._dimmed else self.settings.brightness
        )
        self._mark_all_dirty()


class DeckView:
    """Was ein Plugin von *seinem* Deck aus erreicht.

    Alles Deck-Bezogene beantwortet die Sitzung, alles andere die Runtime.
    Damit funktioniert bestehender Plugin-Code unverändert — er merkt nur,
    dass ``navigate`` jetzt das richtige von mehreren Geräten trifft.
    """

    __slots__ = ("_deck",)

    def __init__(self, deck: Deck) -> None:
        self._deck = deck

    # Deck-bezogen
    def navigate(self, page_id: str) -> None:
        self._deck.navigate(page_id)

    def navigate_home(self) -> None:
        self._deck.navigate_home()

    def navigate_back(self) -> None:
        self._deck.navigate_back()

    def current_page_id(self) -> str:
        return self._deck.current_page_id()

    def page_number(self) -> int:
        return self._deck.page_number()

    def sibling_pages(self) -> list[Page]:
        return self._deck.sibling_pages()

    def step_page(self, delta: int, *, wrap: bool = True) -> bool:
        return self._deck.step_page(delta, wrap=wrap)

    def request_redraw(self, ctx: SlotContext | None = None) -> None:
        self._deck.request_redraw(ctx)

    async def run_steps(self, steps, ctx, *, repeat: bool = False) -> None:
        await self._deck.run_steps(steps, ctx, repeat=repeat)

    def stop_steps(self, ctx) -> bool:
        return self._deck.stop_steps(ctx)

    def steps_running(self, ctx) -> bool:
        return self._deck.steps_running(ctx)

    def cycle_stack(self, index: int, delta: int = 1) -> bool:
        return self._deck.cycle_stack(index, delta)

    def switch_profile(self, name: str = "") -> bool:
        return self._deck.switch_profile(name)

    @property
    def deck(self) -> Deck:
        return self._deck

    @property
    def device(self):
        return self._deck.device

    @property
    def device_settings(self) -> DeviceSettings:
        return self._deck.settings

    def set_brightness(self, percent: int) -> None:
        self._deck.set_brightness(percent)

    # Alles Übrige gehört der Runtime: Registry, Config, Fehler, Speichern.
    def __getattr__(self, name: str) -> Any:
        return getattr(self._deck.runtime, name)
