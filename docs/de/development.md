# Aufbau, Entwicklung und Grenzen

*[English version](../en/development.md)* · Zurück zur [Übersicht](../../README.de.md).

Schön, dass du dir den Code anschauen willst! Hier steht, wo du was findest, wie du
eine Entwicklungsumgebung startest und worauf du achten solltest. Wenn du nur ein
Plugin bauen möchtest, reicht dir [Eigene Plugins schreiben](plugin-development.md).
Bei Fragen hilft dir unser [Discord-Server](https://discord.gg/2ckNnCZ4wq).

## Aufbau

```
backend/
  pyproject.toml         Python-Paket und seine Abhängigkeiten
  deckswitch/            Kern: Geräte, Runtime, Rendering, HTTP/WebSocket
    __main__.py          Einstieg, startet Runtime und lokalen Server gemeinsam
    config.py            Datenmodell (Decks → Profile → Seiten → Belegungen)
    runtime.py           Geteiltes: Config, Plugins, Dienste, Gerätesuche
    deck.py              Ein Deck: Seite, Tastenlogik, Zeichnen, Schoner
    device.py            HID-Anbindung, Wiederverbinden
    page_state.py        merkt sich je Deck die zuletzt offene Seite
    events.py            Ereignis-Bus zwischen Runtime, Plugins und GUI
    paths.py             wo Konfiguration, Daten und Mitgeliefertes liegen
    texte.py             Texte für die Oberfläche in der eingestellten Sprache
    locales/             die Sprachdateien (de.json, en.json)
    server.py            REST + WebSocket für das Fenster (nur 127.0.0.1)
    api_docs.py          die Beschreibungen für /api/docs
    netserver.py         Netz-Decks: zweite, winzige Anwendung fürs Netz
    netauth.py           Passwörter, Sitzungen, Bremse gegen Raten
    virtualdeck.py       Deck ohne Hardware, Bilder gehen in den Speicher
    mcp.py               Schnittstelle für KI-Assistenten (MCP)
    tray.py              Symbol in der Leiste (StatusNotifierItem)
    plugins/base.py      Plugin-API (die einzige Datei für Plugin-Autoren)
    plugins/loader.py    findet, lädt und registriert Plugins
    plugins/installer.py installiert und entfernt Plugins
    plugins/abhaengigkeiten.py  Was Plugins mitbringen: Python- und Systempakete
    services/            Audio (PipeWire), Pegelanzeige, Icons, Rendering,
                         Hintergründe, Touchstrip-Hintergrund,
                         Bildschirmschoner, Autostart, App-Symbol,
                         Eingabe (uinput), Medien (MPRIS), Desktop (KDE),
                         Soundboard, Overlay, globale Kurzbefehle,
                         automatischer Profilwechsel, Programmliste,
                         Sitzungserkennung, Portal, Sicherung, Plugin-Store,
                         Benachrichtigungen, Updates der Anwendung
    scripts/update.sh    installiert eine neue Version, läuft als eigene Unit
    web/netdeck.html     die Seite, die ein Netz-Gast im Browser bekommt
  plugins/               Mitgelieferte Plugins, technisch ganz normale
    audio/ system/ streamdeck/ multi/ sound/ iconset-tabler/
  tests/                 Prüfsuiten (siehe unten)
gui/                     Tauri + Vite/React
packaging/               udev-Regeln, systemd-Units (Checkout und Paket),
                         Menüeintrag, Fensterstarter (deckswitch-gui.sh),
                         URL-Handler
  aur/                   PKGBUILD für das Arch-Paket
  deb/                   Bausteine für das Debian-Paket
  overlay/               das virtuelle Deck als QML-Overlay
scripts/                 Installation, Start, Entfernen, Release-Dateien (Shell),
                         Helfer für Bilder und Plugin-Archive (Python)
docs/                    diese Dokumentation
```

Suchst du etwas zwischen `runtime.py` und `deck.py`? Alles, was sich mehrere Geräte
teilen (Config, Plugins, Dienste), steht in der Runtime. Alles, was nur ein Gerät
betrifft (aktuelle Seite, gedrückte Tasten, Bildschirmschoner, Dial-Stack, laufende
Ketten), steht im Deck.

## Daten des Nutzers

| Pfad | Inhalt |
| --- | --- |
| `~/.config/deckswitch/config.json` | Decks, Profile, Belegungen, Einstellungen |
| `~/.config/deckswitch/*-token.json` | Anmeldungen von Plugins wie Discord, Twitch und YouTube (0600) |
| `~/.config/deckswitch/store-token` | Anmeldung beim Plugin-Store (0600) |
| `~/.local/share/deckswitch/backups/` | frühere Stände der Konfiguration |
| `~/.local/share/deckswitch/uploads/` | eigene Icons und Kachelhintergründe |
| `~/.local/share/deckswitch/wallpapers/` | Touchstrip-Hintergründe (800 × 100) |
| `~/.local/share/deckswitch/plugins/` | nachinstallierte Plugins |
| `~/.local/share/deckswitch/app/` | die Anwendung selbst nach der Installation mit einem Befehl |
| `~/.local/share/deckswitch/update/` | Stand und Protokoll des letzten Updates |
| `~/.local/share/deckswitch/deckswitch.log` | Log des Backends |
| `~/.cache/deckswitch/fensterstart` | wie das Fenster auf diesem System startet ([setup.md](setup.md#wenn-das-fenster-nicht-aufgeht)) |
| `~/.config/systemd/user/deckswitch.service` | Dienst für den Start beim Anmelden, nur im Checkout oder nach der Installation mit einem Befehl (das Paket bringt einen eigenen mit) |

Die Plugin-Ordner haben laufende Nummern (`0001`, `0002`, …), damit ein Archiv nicht
bestimmen kann, wie ein Ordner auf der Platte heißt. Welches Plugin darin liegt, steht
in dessen `manifest.json`. In älteren Installationen heißen die Ordner noch wie die
Kennung, das funktioniert weiterhin.

Vor dem Schreiben kommt der bisherige Stand der Konfiguration in den Backup-Ordner,
höchstens einmal je Stunde. Nach 24 Stunden bleibt von jedem Tag nur der letzte
Stand, nach 7 Tagen wird auch der gelöscht. Mehr als 30 Stände werden es nie.

## Entwicklung

Läuft DECK//SWITCH schon, beende es vorher. Port und Stream Deck kann nur ein Backend
benutzen:

```sh
systemctl --user stop deckswitch
./scripts/dev.sh     # Backend + Vite mit Hot-Reload (GUI auf :5173)
```

Mit Strg+C hörst du auf, `systemctl --user start deckswitch` startet die App wieder.
Das Skript arbeitet mit deiner echten Konfiguration.

Im Browser gibt es die Oberfläche nur so, das normale Backend liefert sie nicht aus.
Das Skript startet das Backend mit `--dev`, und nur dann darf der Vite-Server
darauf zugreifen. Lass den Schalter im Alltag weg. Sonst könnte alles, was auf Port
5173 läuft, die ganze Schnittstelle lesen, auch die Zugangsdaten in den
Plugin-Einstellungen.

Die HTTP-Schnittstelle ist unter <http://127.0.0.1:8770/api/docs>
dokumentiert, auf Englisch. Kommt ein Endpunkt dazu, trag seine Beschreibung in
`api_docs.py` ein.

Backend-Log: `~/.local/share/deckswitch/deckswitch.log`, beim systemd-Dienst
`journalctl --user -u deckswitch -f`.

### Tests

Die Suiten unter `backend/tests/` legen echte Decks, Profile und Seiten an. Gib jeder
ein frisches Konfigurationsverzeichnis, sonst sieht sie die Seiten der vorigen:

```sh
cd backend
for f in tests/*_test.py; do
    d=$(mktemp -d)
    env XDG_CONFIG_HOME=$d XDG_DATA_HOME=$d ../.venv/bin/python "$f"
done
```

Vergisst du `XDG_CONFIG_HOME`, brechen sie von selbst ab und lassen deine echte
Konfiguration in Ruhe. `XDG_DATA_HOME` sorgt dafür, dass Sicherungen, Uploads und das
Log nicht in deinem echten Datenordner landen.

Manche Suiten brauchen etwas, das du vielleicht nicht hast. Sie überspringen sich dann
selbst:

* Suiten für Store-Plugins laden das Plugin aus `plugin-sources/` neben `backend/`.
  Der Ordner gehört nicht zum Repository.
* `hotkey_test.py` braucht eine laufende Plasma-Sitzung. Am Ende meldet die Suite ihre
  Kurzbefehle wieder ab.
* `store_test.py` startet einen echten Plugin-Store und braucht dessen Quellcode neben
  diesem Repository.

### GUI

Prüf die Typen mit `npm run build`. Ein `tsc --noEmit` meldet in diesem Projekt nie
einen Fehler, weil `tsconfig.json` nur auf andere Projekte verweist.

### Version

Maßgeblich ist die Version in `backend/deckswitch/__init__.py`. `pyproject.toml` liest
sie von dort, und Tauri nimmt die Zahl aus `Cargo.toml`. So hebst du sie an:

1. Ändere sie in `backend/deckswitch/__init__.py`, `gui/src-tauri/Cargo.toml` und
   `gui/package.json`.
2. Lass `backend/tests/version_test.py` laufen. Die Suite prüft, ob alle drei
   übereinstimmen.

Für ein Release kommen dazu:

* `pkgver` in `packaging/aur/PKGBUILD`
* die Adresse mit Versionsnummer im Arch-Abschnitt von
  [setup.md](setup.md#arch-und-cachyos), in beiden Sprachen
* die `sha256sums` im PKGBUILD, sobald der Tarball zum Tag existiert

`bundled-library.patch` neben dem PKGBUILD gilt nur für 1.5.0. Lösch ihn mit der
nächsten Version, samt seinem Aufruf in `prepare()`.

Unabhängig davon zählen `CONFIG_VERSION` in `config.py`, die nur bei einer Migration
der Konfiguration steigt, und die Versionen der Plugins in ihren Manifesten.

### Zu den Skripten

`get.sh`, `install.sh`, `fetch-release.sh`, `build-release-files.sh` und
`build-deb.sh` brauchen `bash`, die übrigen Shell-Skripte laufen mit jeder
POSIX-Shell. Das venv musst du nicht aktivieren, die Skripte rufen
`.venv/bin/python` direkt auf.

Für Bilder und Plugin-Archive gibt es Helfer in Python:

| Skript | Was es macht |
| --- | --- |
| `make-icon.py` | das App-Symbol |
| `make-plugin-icons.py` | Symbole der mitgelieferten Plugins, mit einem Namen dahinter nur eines |
| `make-plugin-screenshots.py` | Bilder für die Detailansicht der Plugins |
| `make-wallpapers.py` | acht fertige Hintergrundbilder für den Touchstrip, direkt in deine Auswahl |
| `package_plugins.py` | packt Plugin-Quellen zu ZIP-Archiven |

## Zur Sicherheit

Der Server für das Fenster lauscht nur auf `127.0.0.1`. Damit kommt niemand aus dem
Netz heran. Eine Webseite, die du gerade offen hast, läuft aber auch auf deinem
Rechner. Deshalb gibt es weitere Prüfungen:

* **Host:** Beantwortet werden nur Anfragen an `127.0.0.1`, `localhost`, `::1` oder
  den eingestellten Host.
* **CORS** erlaubt nur eine feste Liste von Herkünften.
* **Origin:** Anfragen, die etwas ändern, werden bei fremder Herkunft abgelehnt. CORS
  allein verhindert nur, dass eine Webseite die Antwort liest, die Anfrage selbst
  kommt trotzdem an.
* **WebSocket:** Hier wird die Herkunft extra geprüft, weil CORS dafür nicht gilt.

Anfragen ohne `Origin`, zum Beispiel aus deinen eigenen Skripten, sind erlaubt.

**Netz-Decks** laufen in einer eigenen kleinen Anwendung (`netserver.py`) auf einem
eigenen Port. Sie kann nur anmelden, Kacheln zeigen und Tasten drücken. Endpunkte zum
Ändern gibt es dort nicht. Wenn du daran arbeitest, lass es bitte dabei.

* Das Passwort wird mit PBKDF2-HMAC-SHA256 abgeleitet (210 000 Runden, eigenes Salz)
  und nie im Klartext gespeichert.
* Nach dem Anmelden gilt ein Token zwölf Stunden lang für genau ein Deck. Ein neues
  Passwort trennt alle Verbindungen.
* Nach fünf Fehlversuchen ist die Adresse fünf Minuten gesperrt. Jeder Fehlversuch
  kostet außerdem eine halbe Sekunde.
* Ohne Passwort wird ein Deck nicht angeboten. Gibt es kein aktives Netz-Deck, ist der
  Port zu.
* Die Verbindung ist nicht verschlüsselt.

**Plugins und Importe:** Ein Plugin aus dem Store wird nur ausgepackt, wenn die
Prüfsumme aus dem Katalog stimmt. Trotzdem ist ein Plugin Programmcode mit den Rechten
des Nutzers, und eine importierte Konfiguration kann Shell-Befehle enthalten. Die App
fragt deshalb vorher nach. Den Inhalt prüft sie nicht.

## Bekannte Grenzen

* **Der automatische Profilwechsel geht nur unter KDE Plasma.** Eine Taste
  mit der Aktion *Profil wechseln* funktioniert auf jedem Desktop. Der
  Vordergrund-Anwendung zu folgen braucht ein KWin-Skript
  (`services/smartprofile.py`), weil Wayland einer gewöhnlichen Anwendung
  nicht verrät, welches Fenster den Fokus hat.
* **Push-to-Talk verträgt sich nicht mit Doppeldruck oder Halten** auf
  derselben Taste. Wer beides belegt, verschiebt das Auslösen zwangsläufig
  auf das Loslassen.
* **Text tippen** schafft nur Zeichen, die auf der aktiven Belegung direkt
  erreichbar sind. Was dort über Tottasten entsteht, wird übersprungen.
* **Globale Kurzbefehle übernehmen deine Kombination nur unter Plasma
  unverändert.** Dort laufen sie über `kglobalaccel`
  (`services/shortcuts.py`). Anderswo laufen sie über
  `org.freedesktop.portal.GlobalShortcuts` (`services/portal.py`), sofern der
  Desktop es anbietet. Der Desktop zeigt dann einen Dialog, nimmt deine
  Kombination als Vorschlag und vergibt womöglich eine andere. Die App zeigt
  die Kombination an, die tatsächlich gilt. Ändert sich die Liste der
  Overlay-Decks, kommt der Dialog erneut.
* **Nach neuen Plugins sehen** lädt nur Plugins, die neu sind, entfernt
  wurden oder eine neue Versionsnummer im Manifest tragen. Nach einer
  Änderung am Code eines Plugins ohne neue Nummer startest du das Backend
  neu.
* **systemd und PipeWire setzt die App voraus.** `install.sh` kennt Arch,
  Debian, Ubuntu, Fedora und openSUSE. Auf einem Fedora mit Image wie Bazzite
  installiert es keine Pakete und nennt stattdessen den `rpm-ostree`-Befehl.
  Entwickelt und am Gerät getestet wird nur auf
  CachyOS, die anderen Distributionen laufen im Container.
* **DDC/CI hängt am Monitor.** Die Helligkeitssteuerung braucht ein Gerät,
  das DDC/CI zulässt, und viele muss man dafür erst im Bildschirmmenü
  freischalten. Außerdem ist `ddcutil` von Natur aus langsam. Deshalb führt
  die App den Wert lokal und schreibt ihn nur entprellt.
* **GPU-Werte nur mit NVIDIA und AMD.** Sie kommen aus `nvidia-smi` oder vom
  Treiber `amdgpu` über `/sys/class/drm`. Ist der NVIDIA-Treiber geladen, zählt
  dessen Karte, sonst die AMD-Karte mit dem meisten Speicher. Grafik von Intel
  wird nicht gemessen.

## Aufgebaut auf

| | |
| --- | --- |
| **Backend** | Python 3, [`streamdeck`](https://github.com/abcminiuser/python-elgato-streamdeck), FastAPI mit uvicorn |
| **Rendering** | Pillow für die Tastenbilder, cairosvg für SVG-Icons |
| **GUI** | Tauri + Vite/React, mit dem WebView des Systems |
| **Audio** | PipeWire über `wpctl`/`pactl`, Pegelanzeige über `parec`, Soundboard über `pw-play` |
| **Eingaben** | virtuelle Tastatur über `/dev/uinput` mit `evdev`, Belegung über libxkbcommon (`xkbcommon`) |
| **Desktop** | D-Bus über `dbus-fast` für MPRIS, Tray und KWin. Globale Kurzbefehle und Bildschirmfotos über KDE, sonst über `xdg-desktop-portal` |
| **Overlay** | `zwlr_layer_shell_v1` über layer-shell-qt, unter X11 und XWayland über Fenster-Hinweise |
| **Installation** | [`uv`](https://github.com/astral-sh/uv) für die Python-Umgebung und die Pakete von Plugins |
| **Icons** | [Tabler Icons](https://tabler.io/icons) (MIT), eingebunden als ganz normales Iconset-Plugin |

## Zum Namen

Zu sehen ist überall **DECK//SWITCH**, mit den Schrägstrichen in der Akzentfarbe. In
Dateinamen und im Code heißt das Projekt `deckswitch`:

| | |
| --- | --- |
| systemd-Dienst | `deckswitch.service` |
| Konfiguration | `~/.config/deckswitch/` |
| Daten | `~/.local/share/deckswitch/` |
| Python-Paket | `backend/deckswitch/` |
