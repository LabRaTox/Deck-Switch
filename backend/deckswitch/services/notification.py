"""Eine Benachrichtigung des Desktops, die sich anklicken lässt.

Über ``org.freedesktop.Notifications``, das jeder Desktop anbietet. Fehlt es,
passiert nichts: Was hier steht, sagt die Oberfläche ebenfalls.
"""

from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import Callable

from dbus_fast import BusType, Message, MessageType
from dbus_fast.aio import MessageBus

log = logging.getLogger(__name__)

NAME = "org.freedesktop.Notifications"
PATH = "/org/freedesktop/Notifications"

#: So lange wird auf einen Klick gewartet. Danach liegt die Benachrichtigung
#: höchstens noch im Verlauf, und der Klick dort bleibt ohne Wirkung.
WAIT_S = 600


async def notify(title: str, body: str, action: str, on_click: Callable[[], None]) -> bool:
    """Zeigt die Benachrichtigung und wartet, bis sie geklickt oder weg ist."""
    if not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        return False
    try:
        bus = await MessageBus(bus_type=BusType.SESSION).connect()
    except Exception as exc:
        log.info("No session bus for notifications: %s", exc)
        return False

    done = asyncio.Event()
    shown: list[int] = []

    def on_message(message: Message) -> None:
        if message.message_type is not MessageType.SIGNAL or message.interface != NAME:
            return
        if not shown or not message.body or message.body[0] != shown[0]:
            return
        if message.member == "ActionInvoked":
            on_click()
        if message.member in ("ActionInvoked", "NotificationClosed"):
            done.set()

    try:
        bus.add_message_handler(on_message)
        await bus.call(Message(
            destination="org.freedesktop.DBus", path="/org/freedesktop/DBus",
            interface="org.freedesktop.DBus", member="AddMatch", signature="s",
            body=[f"type='signal',interface='{NAME}',path='{PATH}'"],
        ))
        reply = await bus.call(Message(
            destination=NAME, path=PATH, interface=NAME, member="Notify",
            signature="susssasa{sv}i",
            # Der Aktionsname „default“ steht für den Klick auf die Fläche.
            body=["DECK//SWITCH", 0, "deckswitch", title, body,
                  ["default", action, "open", action], {}, -1],
        ))
        if reply.message_type is MessageType.ERROR:
            log.info("Notification refused: %s", reply.body)
            return False
        shown.append(reply.body[0])
        try:
            await asyncio.wait_for(done.wait(), WAIT_S)
        except TimeoutError:
            pass
        return True
    finally:
        bus.disconnect()
