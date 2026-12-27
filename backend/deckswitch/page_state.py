"""Merkt sich, welche Seite auf welchem Deck zuletzt offen war.

Steht in einer eigenen Datei und nicht in der Config: Geblättert wird
ständig, und jedes Speichern der Config schriebe die ganze Belegung neu und
legte Sicherungen an. Außerdem gehört die offene Seite weder in einen Export
noch in eine Sicherung.

Gemerkt wird je Deck *und* Profil. Hat gerade eine Fensterregel ein anderes
Profil geliehen, bleibt so die Seite des eigentlichen Profils erhalten.
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
from collections.abc import Collection
from pathlib import Path

from . import paths

log = logging.getLogger(__name__)


class PageState:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or paths.PAGE_STATE_FILE
        #: Deck-Schlüssel → Profil-ID → Seiten-ID
        self._stand: dict[str, dict[str, str]] = {}

    def load(self) -> None:
        """Liest den letzten Stand. Fehlt er oder ist er kaputt, gilt keiner."""
        self._stand = {}
        try:
            roh = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        except (OSError, ValueError):
            log.warning("Remembered pages are unreadable, starting on the root page",
                        exc_info=True)
            return
        if not isinstance(roh, dict):
            return
        for deck, seiten in roh.items():
            if isinstance(seiten, dict):
                self._stand[deck] = {
                    profil: seite for profil, seite in seiten.items()
                    if isinstance(seite, str)
                }

    def page(self, deck: str, profil: str) -> str:
        return self._stand.get(deck, {}).get(profil, "")

    def remember(
        self,
        deck: str,
        profil: str,
        seite: str,
        *,
        decks: Collection[str],
        profile: Collection[str],
    ) -> None:
        """Hält die offene Seite fest und schreibt sie sofort weg.

        Sofort statt erst beim Beenden, damit der Stand auch einen Absturz
        oder ein hartes Ausschalten übersteht. ``decks`` und ``profile``
        nennen, was es noch gibt; alles andere fällt dabei heraus.
        """
        if self.page(deck, profil) == seite:
            return
        self._stand.setdefault(deck, {})[profil] = seite
        self._stand = {
            d: {p: s for p, s in seiten.items() if p in profile}
            for d, seiten in self._stand.items() if d in decks
        }
        try:
            self._write()
        except OSError:
            # Blättern muss auch bei voller Platte weitergehen.
            log.warning("Could not remember the open page", exc_info=True)

    def _write(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(
            prefix=f".{self.path.name}.", suffix=".tmp", dir=self.path.parent
        )
        tmp = Path(name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as datei:
                json.dump(self._stand, datei, indent=2)
            tmp.replace(self.path)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
