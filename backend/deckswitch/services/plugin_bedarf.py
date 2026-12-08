"""Welche Plugins ein Profil braucht, und was davon hier fehlt.

Ein weitergegebenes Profil zeigt auf Plugins des Absenders. Fehlt eines
beim Empfänger, wäre jede Taste damit eine Fehlerkachel, ohne dass jemand
erfährt, woher das Plugin käme. Deshalb nennt ein exportiertes Paket die
benutzten Plugins samt Version, und beim Einspielen wird nachgesehen, was
hier fehlt oder zu alt ist und ob der Store es hat.

Ältere Pakete ohne diese Liste gehen genauso: Die Kennungen stehen ohnehin
in den Belegungen, es fehlt dann nur die Mindestversion.
"""

from __future__ import annotations

import logging
from typing import Any

from .. import texte
from ..plugins.base import localize
from . import store

log = logging.getLogger(__name__)


def benutzt(daten: Any) -> set[str]:
    """Jede ``plugin_id`` in einem Profil oder einer ganzen Config.

    Geht durch alles: Zweitbelegungen, Einträge eines Dial-Stacks und
    Schritte einer Multi-Aktion zeigen ebenso auf Plugins wie die Belegung
    selbst.
    """
    gefunden: set[str] = set()
    offen = [daten]
    while offen:
        teil = offen.pop()
        if isinstance(teil, dict):
            # Aktionen nennen ihr Plugin in plugin_id, Symbole aus einem
            # Iconset in set_id. Hintergrundbild und Schoner verweisen mit
            # source="plugin:<id>".
            for feld in ("plugin_id", "set_id"):
                kennung = teil.get(feld)
                if isinstance(kennung, str) and kennung:
                    gefunden.add(kennung)
            quelle = teil.get("source")
            if isinstance(quelle, str) and quelle.startswith("plugin:") and quelle[7:]:
                gefunden.add(quelle[7:])
            offen.extend(teil.values())
        elif isinstance(teil, list):
            offen.extend(teil)
    return gefunden


def versionen(kennungen: set[str], registry) -> dict[str, str]:
    """``{plugin_id: version}`` der hier vorhandenen, für den Export."""
    ergebnis: dict[str, str] = {}
    for kennung in sorted(kennungen):
        geladen = registry.plugins.get(kennung)
        ergebnis[kennung] = geladen.manifest.version if geladen is not None else ""
    return ergebnis


class _StoreAus(Exception):
    """Der Store war nicht zu fragen. Gilt dann für alle weiteren Plugins."""


def pruefe(benoetigt: dict[str, str], registry, *, store_fragen: bool = True) -> list[dict[str, Any]]:
    """Was von ``benoetigt`` (``{plugin_id: mindestversion}``) hier nicht passt.

    Zurück kommt je Plugin, das fehlt, abgeschaltet oder zu alt ist, ein
    Eintrag mit dem Grund und, falls der Store antwortet, der Fassung, die
    sich dort installieren ließe. Was passt, steht nicht in der Liste.

    Wirft nie: Aufgerufen wird das, nachdem ein Import schon übernommen ist.
    Ein Fehler hier darf ihn nicht als gescheitert erscheinen lassen, sonst
    spielt ihn der Nutzer ein zweites Mal ein.
    """
    try:
        return _pruefe(benoetigt, registry, store_fragen=store_fragen)
    except Exception:
        log.exception("Prüfung der Plugins nach dem Import gescheitert")
        return []


def _pruefe(benoetigt: dict[str, str], registry, *, store_fragen: bool) -> list[dict[str, Any]]:
    ausfall: str | None = None
    probleme: list[dict[str, Any]] = []
    for kennung in sorted(benoetigt):
        mindestens = benoetigt[kennung] or ""
        geladen = registry.plugins.get(kennung)
        eintrag: dict[str, Any] = {
            "id": kennung,
            "name": kennung,
            "needed_version": mindestens,
            "installed_version": "",
            "store": None,
            "store_error": None,
        }
        if geladen is None:
            eintrag["status"] = "missing"
        else:
            eintrag["name"] = _name(geladen.manifest.name, kennung)
            eintrag["installed_version"] = geladen.manifest.version
            if mindestens and store.neuer_als(mindestens, geladen.manifest.version):
                eintrag["status"] = "outdated"
            elif not geladen.enabled:
                eintrag["status"] = "disabled"
            else:
                continue
            # Mitgelieferte Plugins kommen mit der App, nicht aus dem Store.
            if getattr(geladen, "builtin", False):
                eintrag["builtin"] = True
                probleme.append(eintrag)
                continue

        if store_fragen and eintrag["status"] != "disabled":
            # Ist der Store nicht erreichbar, nicht für jedes weitere Plugin
            # erneut bis zum Zeitlimit warten.
            if ausfall is None:
                try:
                    eintrag["store"], eintrag["store_error"] = _im_store(kennung, mindestens)
                except _StoreAus as exc:
                    ausfall = str(exc)
            if ausfall is not None:
                eintrag["store_error"] = ausfall
            if eintrag["store"] and eintrag["name"] == kennung:
                eintrag["name"] = eintrag["store"].get("name") or kennung
        probleme.append(eintrag)
    return probleme


def _im_store(kennung: str, mindestens: str) -> tuple[dict[str, Any] | None, str | None]:
    """Die neueste Fassung im Store, die mit dieser App läuft.

    ``(None, None)`` heißt: Der Store kennt das Plugin nicht. ``(None,
    Text)``: Der Store war nicht zu fragen, oder er hat nur Fassungen, die
    eine neuere App verlangen oder älter sind als die benötigte.
    """
    try:
        daten = store.plugin(kennung)
    except store.StoreError as exc:
        if exc.status == 404:
            return None, None
        raise _StoreAus(str(exc)) from exc

    fassungen = daten.get("versions") if isinstance(daten, dict) else None
    freigegeben = [
        v for v in (fassungen if isinstance(fassungen, list) else [])
        if isinstance(v, dict) and v.get("state") == "approved"
    ]
    passend = [v for v in freigegeben if store._passt_zur_app(v.get("min_app_version"))]
    if not passend:
        if freigegeben:
            neueste = str(freigegeben[0].get("version") or "")
            return None, texte.t("plugin_bedarf.braucht_neuere_app", version=neueste)
        return None, None
    fassung = str(passend[0].get("version") or "")
    if mindestens and store.neuer_als(mindestens, fassung):
        return None, texte.t("plugin_bedarf.store_zu_alt", version=fassung, mindestens=mindestens)
    return {"version": fassung, "name": _name(daten.get("name"), kennung)}, None


def _name(roh: Any, kennung: str) -> str:
    """Ein Name in der Sprache der App. Store und Manifest liefern ihn oft je Sprache."""
    if isinstance(roh, (str, dict)):
        return localize(roh, texte.sprache()) or kennung
    return kennung
