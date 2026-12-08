"""Prüft, ob ein eingespieltes Profil sagt, welche Plugins ihm fehlen.

Der Store ist hier eine Attrappe: ``store.plugin`` wird ersetzt, damit die
Suite ohne Netz läuft und jede Antwort des Stores gezielt vorkommt.

Aufruf (mit eigener Config, damit die echte unangetastet bleibt):

    cd backend
    env XDG_CONFIG_HOME=/tmp/sd-test XDG_DATA_HOME=/tmp/sd-test \\
        ../.venv/bin/python tests/plugin_bedarf_test.py

Beendet sich mit Exit-Code 1, sobald eine Prüfung fehlschlägt.
"""
import _wache  # bricht ab, statt in die echte Config zu schreiben
_wache.sichere_umgebung()
import asyncio
import io
import json
import sys
import zipfile
from types import SimpleNamespace

from deckswitch import __version__
from deckswitch.config import AiAccess, Slot, Step
from deckswitch.runtime import Runtime
from deckswitch.server import create_app
from deckswitch.services import backup, plugin_bedarf, store

FAILS = []


def check(name, condition, detail=""):
    mark = "✔" if condition else "✘"
    print(f"  {mark} {name}" + (f"  ({detail})" if detail else ""))
    if not condition:
        FAILS.append(name)


#: Was die Store-Attrappe kennt. Fassungen stehen wie im echten Katalog
#: mit der höchsten zuerst.
KATALOG = {
    "fremd": {"name": {"de": "Fremd", "en": "Foreign"}, "versions": [
        {"version": "2.1.0", "state": "approved"},
        {"version": "1.0.0", "state": "approved"},
    ]},
    "zukunft": {"name": "Zukunft", "versions": [
        {"version": "3.0.0", "state": "approved", "min_app_version": "99.0.0"},
    ]},
    "alt-im-store": {"name": "Alt", "versions": [
        {"version": "1.0.0", "state": "approved"},
    ]},
}


def falscher_store(slug):
    if slug == "zz-offline":
        raise store.StoreError("Store nicht erreichbar")
    if slug not in KATALOG:
        raise store.StoreError("gibt es nicht", status=404)
    return KATALOG[slug]


def geladen(version, *, builtin=False, enabled=True):
    return SimpleNamespace(
        manifest=SimpleNamespace(version=version, name={"de": "Da", "en": "There"}),
        builtin=builtin, enabled=enabled,
    )


async def hochladen(app, pfad: str, dateiname: str, inhalt: bytes) -> tuple[int, dict]:
    grenze = b"----grenze"
    koerper = (
        b"--" + grenze + b"\r\n"
        + f'Content-Disposition: form-data; name="file"; filename="{dateiname}"\r\n'.encode()
        + b"Content-Type: application/zip\r\n\r\n" + inhalt + b"\r\n"
        + b"--" + grenze + b"--\r\n"
    )
    antwort = {"status": 0, "body": b""}

    async def receive():
        return {"type": "http.request", "body": koerper, "more_body": False}

    async def send(nachricht):
        if nachricht["type"] == "http.response.start":
            antwort["status"] = nachricht["status"]
        elif nachricht["type"] == "http.response.body":
            antwort["body"] += nachricht.get("body", b"")

    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
        "method": "POST", "scheme": "http", "path": pfad, "raw_path": pfad.encode(),
        "query_string": b"", "root_path": "",
        "headers": [
            (b"host", b"127.0.0.1:8770"),
            (b"content-type", b"multipart/form-data; boundary=" + grenze),
            (b"content-length", str(len(koerper)).encode()),
        ],
        "client": ("127.0.0.1", 1), "server": ("127.0.0.1", 8770),
    }
    await app(scope, receive, send)
    return antwort["status"], json.loads(antwort["body"] or b"{}")


def main_sync():
    print("\n== Was ein Profil benutzt ==")
    profil = {
        "pages": {"p": {
            "keys": {"0": {"plugin_id": "a", "long_press": {"plugin_id": "b"},
                           "steps": [{"plugin_id": "c"}]}},
            "dials": {"0": {"plugin_id": "d", "stack": [{"plugin_id": "e"}]}},
            "infobar": {"0": {"plugin_id": "f", "appearance": {"icon_by_state": {
                "default": {"kind": "iconset", "set_id": "symbole"}}}}},
            "touch_wallpaper": {"source": "plugin:tapete"},
        }},
        "screensaver": {"source": "upload:bild.png"},
    }
    check("auch Zweige, Schritte, Stapel, Leiste, Iconsets und Hintergründe zählen",
          plugin_bedarf.benutzt(profil) == {"a", "b", "c", "d", "e", "f", "symbole", "tapete"},
          str(sorted(plugin_bedarf.benutzt(profil))))

    print("\n== Prüfen gegen Registry und Store ==")
    store.plugin, echt = falscher_store, store.plugin
    try:
        registry = SimpleNamespace(plugins={
            "da": geladen("1.0.0"),
            "veraltet": geladen("1.0.0"),
            "aus": geladen("1.0.0", enabled=False),
            "eingebaut": geladen("1.0.0", builtin=True),
            "alt-im-store": geladen("0.5.0"),
        })
        ergebnis = {e["id"]: e for e in plugin_bedarf.pruefe({
            "da": "1.0.0", "veraltet": "", "fremd": "2.0.0", "unbekannt": "",
            "zukunft": "", "zz-offline": "", "aus": "", "eingebaut": "9.0.0",
            "alt-im-store": "2.0.0",
        }, registry)}
    finally:
        store.plugin = echt

    check("was passt, steht nicht in der Liste", "da" not in ergebnis and "veraltet" not in ergebnis)
    fremd = ergebnis.get("fremd", {})
    check("ein fehlendes Plugin aus dem Store wird angeboten",
          fremd.get("status") == "missing" and (fremd.get("store") or {}).get("version") == "2.1.0",
          str(fremd))
    check("mit dem Namen aus dem Store, in der Sprache der App",
          fremd.get("name") == "Fremd" and fremd["store"]["name"] == "Fremd", str(fremd))
    check("auch der Name eines installierten ist ein Text",
          all(isinstance(e["name"], str) for e in ergebnis.values()),
          str([e["name"] for e in ergebnis.values()]))
    unbekannt = ergebnis.get("unbekannt", {})
    check("ein Plugin, das der Store nicht kennt, steht ohne Angebot da",
          unbekannt.get("status") == "missing" and unbekannt.get("store") is None
          and unbekannt.get("store_error") is None, str(unbekannt))
    zukunft = ergebnis.get("zukunft", {})
    check("eine Fassung für eine neuere App wird nicht angeboten",
          zukunft.get("store") is None and "99" not in (zukunft.get("store_error") or "")
          and bool(zukunft.get("store_error")), str(zukunft))
    check("ein Store ohne Antwort wird gemeldet, nicht verschwiegen",
          bool(ergebnis.get("zz-offline", {}).get("store_error")))
    check("ein abgeschaltetes Plugin heißt abgeschaltet",
          ergebnis.get("aus", {}).get("status") == "disabled")
    eingebaut = ergebnis.get("eingebaut", {})
    check("ein zu altes eingebautes kommt nicht aus dem Store",
          eingebaut.get("status") == "outdated" and eingebaut.get("builtin") is True
          and eingebaut.get("store") is None, str(eingebaut))
    alt = ergebnis.get("alt-im-store", {})
    check("hat der Store nur eine zu alte Fassung, steht das dabei",
          alt.get("status") == "outdated" and alt.get("store") is None
          and "1.0.0" in (alt.get("store_error") or ""), str(alt))
    check("die laufende App ist Maßstab für „neuere App“", __version__ != "99.0.0")

    print("\n== Robust ==")
    gefragt = []

    def offline(slug):
        gefragt.append(slug)
        raise store.StoreError("Store nicht erreichbar")

    store.plugin, echt = offline, store.plugin
    try:
        ergebnis = plugin_bedarf.pruefe({"x1": "", "x2": "", "x3": ""}, SimpleNamespace(plugins={}))
    finally:
        store.plugin = echt
    check("ist der Store weg, wird er nur einmal gefragt", gefragt == ["x1"], str(gefragt))
    check("und alle tragen den Grund", all(e["store_error"] for e in ergebnis), str(ergebnis))

    store.plugin, echt = (lambda slug: {"versions": "kaputt"}), store.plugin
    try:
        ergebnis = plugin_bedarf.pruefe({"y": "9" * 5000}, SimpleNamespace(plugins={"y": geladen("1.0.0")}))
    finally:
        store.plugin = echt
    check("Unsinn aus Paket und Store wirft nicht", isinstance(ergebnis, list))

    paket = io.BytesIO()
    with zipfile.ZipFile(paket, "w") as zf:
        zf.writestr("manifest.json", json.dumps({"plugins": {"z": "9" * 5000, "w": "1.0.0", "": "1"}}))
    check("überlange Versionen im Paket fallen weg",
          backup.paket_plugins(paket.getvalue()) == {"z": "", "w": "1.0.0"},
          str(backup.paket_plugins(paket.getvalue())))


async def main_api():
    print("\n== Export und Import über die API ==")
    rt = Runtime()
    await rt.start()
    await asyncio.sleep(0.3)
    profil = rt.primary.profile
    seite = profil.root_page()
    seite.keys[0] = Slot(plugin_id="fremd", action_id="x", ai=AiAccess(description="Ruf mich zuerst"),
                         long_press=Slot(plugin_id="system", action_id="hotkey", ai=AiAccess()))
    seite.keys[1] = Slot(plugin_id="multi", action_id="chain",
                         steps=[Step(kind="action", plugin_id="unbekannt", action_id="y")])
    rt.store.save()

    app = create_app(rt, host="127.0.0.1", port=8770)
    paket = backup.export_profile(
        rt.store, profil.id,
        plugin_bedarf.versionen(plugin_bedarf.benutzt(profil.model_dump(mode="json")), rt.registry),
    )
    with zipfile.ZipFile(io.BytesIO(paket)) as zf:
        manifest = json.loads(zf.read("manifest.json"))
    check("das Paket nennt die benutzten Plugins",
          {"fremd", "system", "multi", "unbekannt"} <= set(manifest.get("plugins", {})),
          str(manifest.get("plugins")))
    check("mit der Version der hier installierten",
          manifest["plugins"].get("system") == rt.registry.plugins["system"].manifest.version)

    store.plugin, echt = falscher_store, store.plugin
    try:
        status, antwort = await hochladen(app, "/api/profiles/import", "p.zip", paket)
    finally:
        store.plugin = echt
    check("der Import klappt", status == 200, str(status))
    fehlend = {e["id"]: e for e in antwort.get("missing_plugins", [])}
    check("die Antwort nennt genau die fehlenden",
          set(fehlend) == {"fremd", "unbekannt"}, str(sorted(fehlend)))
    check("und was der Store davon hat",
          (fehlend.get("fremd", {}).get("store") or {}).get("version") == "2.1.0")
    check("das Profil ist trotzdem da", antwort.get("profile", {}).get("id") in rt.config.profiles)
    neu = rt.config.profiles[antwort["profile"]["id"]]
    taste = neu.root_page().keys[0]
    check("ein fremdes Profil bringt keine KI-Freigaben mit",
          taste.ai is None and taste.long_press.ai is None, str(taste.ai))
    check("das eigene behält seine", profil.root_page().keys[0].ai is not None)

    ohne = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(paket)) as quelle, zipfile.ZipFile(ohne, "w") as ziel:
        for name in quelle.namelist():
            daten = quelle.read(name)
            if name == "manifest.json":
                roh = json.loads(daten)
                roh.pop("plugins", None)
                daten = json.dumps(roh).encode()
            ziel.writestr(name, daten)
    store.plugin, echt = falscher_store, store.plugin
    try:
        status, antwort = await hochladen(app, "/api/profiles/import", "alt.zip", ohne.getvalue())
    finally:
        store.plugin = echt
    check("auch ein älteres Paket ohne Liste nennt die fehlenden",
          {e["id"] for e in antwort.get("missing_plugins", [])} == {"fremd", "unbekannt"},
          str(antwort.get("missing_plugins")))

    await rt.stop()


main_sync()
asyncio.run(main_api())
print()
if FAILS:
    print(f"FEHLGESCHLAGEN ({len(FAILS)}): " + ", ".join(FAILS))
    sys.exit(1)
print("Alle Prüfungen bestanden.")
