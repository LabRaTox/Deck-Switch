"""Übergänge für Plugins, die gegen eine ältere App geschrieben sind.

Bis 1.4 brachte die App ``dbus-next`` mit, seitdem ``dbus-fast``. Das ist ein
Fork mit derselben Schnittstelle, und ``dbus-next`` wird nicht mehr gepflegt:
Es läuft ab Python 3.15 nicht mehr. Plugins, die noch ``dbus_next``
importieren, bekommen deshalb das gleichnamige Modul aus ``dbus_fast``.
"""

from __future__ import annotations

import importlib
import importlib.abc
import importlib.machinery
import importlib.util
import logging
import sys
from types import ModuleType

log = logging.getLogger(__name__)

#: Alter Name → neuer Name, jeweils das oberste Paket.
UMBENANNT = {"dbus_next": "dbus_fast"}


class _Umleitung(importlib.abc.Loader):
    """Lädt nichts selbst, sondern reicht das Modul unter neuem Namen durch."""

    def __init__(self, ziel: str) -> None:
        self.ziel = ziel

    def create_module(self, spec: importlib.machinery.ModuleSpec) -> ModuleType:
        return importlib.import_module(self.ziel)

    def exec_module(self, module: ModuleType) -> None:
        # Das Zielmodul ist beim Import schon ausgeführt worden.
        return None


class _AlteNamen(importlib.abc.MetaPathFinder):
    def __init__(self) -> None:
        self._gemeldet: set[str] = set()

    def find_spec(self, fullname, path=None, target=None):
        oben, punkt, rest = fullname.partition(".")
        neu = UMBENANNT.get(oben)
        if neu is None:
            return None
        ziel = neu + punkt + rest
        if importlib.util.find_spec(ziel) is None:
            return None
        if oben not in self._gemeldet:
            self._gemeldet.add(oben)
            log.info("Ein Plugin importiert %s, es bekommt %s.", oben, neu)
        return importlib.util.spec_from_loader(fullname, _Umleitung(ziel))


_FINDER = _AlteNamen()


def einrichten() -> None:
    """Hängt die Umleitung vor alle anderen Suchwege. Mehrfach aufrufbar."""
    if _FINDER not in sys.meta_path:
        sys.meta_path.insert(0, _FINDER)
