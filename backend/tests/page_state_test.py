"""Prüft, dass jedes Deck nach einem Neustart auf seiner letzten Seite steht.

    cd backend
    env XDG_CONFIG_HOME=/tmp/sd-test XDG_DATA_HOME=/tmp/sd-test \\
        ../.venv/bin/python tests/page_state_test.py
"""
import _wache  # bricht ab, statt in die echte Config zu schreiben
_wache.sichere_umgebung()
import json
import sys

from deckswitch import paths
from deckswitch.config import DeckBinding, Page
from deckswitch.device import StreamDeckDevice
from deckswitch.runtime import Runtime

FAILS = []


def check(name, condition, detail=""):
    print(f"  {'✔' if condition else '✘'} {name}" + (f"  ({detail})" if detail else ""))
    if not condition:
        FAILS.append(name)


def starte():
    """Der Teil von ``Runtime.start``, der Config und Decks lädt.

    Ohne Gerätesuche, damit die Suite kein angestecktes Deck anfasst.
    """
    rt = Runtime()
    rt.config = rt.store.load()
    rt.config.ensure_decks()
    rt.page_state.load()
    rt._sync_decks()
    return rt


def main():
    print("\n== Restart ==")
    rt = starte()
    a_profil = rt.config.active_profile()
    b_profil = rt.config.new_profile_for_deck("Zweites")
    for serial, profil in (("A", a_profil), ("B", b_profil)):
        rt.config.decks[serial] = DeckBinding(serial=serial, name=serial, profile_id=profil.id)
    rt.config.decks.pop("", None)
    rt._sync_decks()
    zwei = Page(name="Zwei")
    unter = Page(name="Unterseite", parent_id=zwei.id)
    a_profil.pages |= {zwei.id: zwei, unter.id: unter}
    b_zwei = Page(name="B2")
    b_profil.pages[b_zwei.id] = b_zwei
    rt.save_config()
    vorher = paths.CONFIG_FILE.read_bytes()

    rt.decks["A"].navigate(unter.id)
    rt.decks["B"].navigate(b_zwei.id)
    check("paging does not rewrite the config", paths.CONFIG_FILE.read_bytes() == vorher)

    # Bewusst ohne stop(): Auch ein hartes Ausschalten muss reichen.
    rt = starte()
    check("deck A is back on the subpage", rt.decks["A"].current_page_id() == unter.id)
    check("deck B is on its own page", rt.decks["B"].current_page_id() == b_zwei.id)
    rt.decks["A"].navigate_back()
    check("back leads to the parent", rt.decks["A"].current_page_id() == zwei.id)

    print("\n== Borrowed profile ==")
    rt.decks["A"].auto_profil(b_profil.id)
    rt = starte()
    check("the page of the original profile is kept",
          rt.decks["A"].profile.id == a_profil.id
          and rt.decks["A"].current_page_id() == zwei.id)

    print("\n== Things that no longer exist ==")
    rt.config.profiles[a_profil.id].pages.pop(zwei.id)
    rt.config.decks.pop("B")
    rt.save_config()
    rt = starte()
    check("deleted page falls back to the root page",
          rt.decks["A"].current_page_id() == a_profil.root_page_id)
    rt.decks["A"].navigate(unter.id)
    check("removed deck is dropped from the state",
          set(json.loads(paths.PAGE_STATE_FILE.read_text())) == {"A"})

    print("\n== Placeholder gets its device ==")
    rt.config.decks = {"": DeckBinding(profile_id=a_profil.id)}
    rt._sync_decks()
    rt.decks["erstes-deck"].navigate(unter.id)
    rt.save_config()
    rt = starte()
    geraet = StreamDeckDevice()
    geraet.info.serial = "NEU"
    platz = rt.decks["erstes-deck"]
    # Nur die Seriennummer übernehmen, ohne Schleifen und USB.
    platz.attach = lambda dev: setattr(platz.binding, "serial", dev.info.serial) or True
    rt._adopt(geraet, "pfad")
    check("the page moves to the serial number",
          rt.page_state.page("NEU", a_profil.id) == unter.id)

    print("\n== Broken state ==")
    for inhalt in ("{kaputt", "[]", '{"A": 3}', '{"NEU": {"x": 1}}'):
        paths.PAGE_STATE_FILE.write_text(inhalt)
        rt = starte()
        check(f"{inhalt!r} does not prevent the start",
              all(d.current_page_id() in d.profile.pages for d in rt.decks.values()))


main()
print(f"\n{len(FAILS)} failed" if FAILS else "\nAll good")
sys.exit(1 if FAILS else 0)
