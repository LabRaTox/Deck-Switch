# DECK//SWITCH

*[English version](README.md)*

[![Discord](https://img.shields.io/badge/Discord-Community-5865F2?logo=discord&logoColor=white)](https://discord.gg/2ckNnCZ4wq)

![Der Editor von DECK//SWITCH](docs/screenshots/editor.png)

Mit DECK//SWITCH benutzt du dein **Elgato Stream Deck** unter Linux. Du belegst
Tasten und Dials per Drag & Drop, und was noch fehlt, holst du dir als Plugin aus
dem Store direkt in der App.

## Wo läuft es?

Auf CachyOS, Arch Linux, Debian 12 und 13, Ubuntu 22.04, 24.04 und 25.04, Fedora
42 und 43, openSUSE Tumbleweed und Leap 15.6 und Bazzite, jeweils auf x86_64.

Entwickelt und am Gerät getestet wird mit einem **Stream Deck +** auf
[CachyOS](https://cachyos.org/) mit KDE Plasma unter Wayland. Auf den anderen
Distributionen prüfen wir die Installation in Containern. Andere Stream Decks
werden auch unterstützt, mehr dazu unter
[Decks](docs/de/decks.md#welche-stream-decks-gehen).

Ob Wayland oder X11, ist egal. Zwei Dinge hängen aber von deinem Desktop ab:

| Desktop | Virtuelles Deck | Fenster steuern |
|---|---|---|
| KDE Plasma | ja | ja |
| Hyprland, Sway | ja | ja |
| GNOME | ja | nein |
| XFCE, Cinnamon, MATE, i3 und andere unter X11 | ja | nein |

Aktionen, die bei dir nicht funktionieren würden, zeigt die App gar nicht erst an.

## Was kann es?

- **Eine Taste, drei Aktionen:** Drücken, Doppeldruck und Halten können jeweils
  etwas anderes tun.
- **Dials und Touchstrip:** Regle die Lautstärke, spring durch deine Musik oder
  wisch zur nächsten Seite.
- **Seiten und Ordner:** Leg so viele an, wie du brauchst, und sortiere sie per
  Drag & Drop.
- **Multi-Aktionen:** Eine Taste erledigt mehrere Schritte nacheinander, auch mit
  Pausen dazwischen.
- **Dein Aussehen:** Symbole, Texte, Farben, eigene Bilder und animierte GIFs, dazu
  Bildschirmschoner und Hintergrundbilder.
- **Mehrere Decks:** Jedes hat sein eigenes Profil und seine eigene Helligkeit.
- **Virtuelles Deck:** Hol dir ein Deck per Tastenkombination auf den Bildschirm,
  auch ganz ohne Gerät.
- **Netz-Deck:** Dein Moderator drückt im Browser Tasten für dich, geschützt mit
  einem Passwort. Ändern kann er nichts.

Die App gibt es auf Deutsch und Englisch.

<p align="center">
  <img src="docs/screenshots/netzdeck-login.png" alt="Anmeldung am Netz-Deck" width="300">
  <img src="docs/screenshots/netzdeck.png" alt="Netz-Deck im Browser" width="300">
</p>

## Plugins

<p align="center">
  <img src="docs/screenshots/plugins.png" alt="Plugin-Übersicht mit Store-Karten" width="49%">
  <img src="docs/screenshots/store.png" alt="Ein Plugin aus dem Store" width="49%">
</p>

Das Wichtigste ist schon eingebaut: Audio, System, Soundboard, Multi-Aktionen und
ein großer Satz Symbole. Mehr findest du im Store, den du in der App unter
**Plugins** öffnest. Ein Klick auf **Installieren** genügt, und alles, was das
Plugin braucht, kommt gleich mit. Gibt es später eine neue Fassung, siehst du das
dort auch.

Du möchtest selbst ein Plugin bauen? Hier steht, wie es geht:
[Eigene Plugins schreiben](docs/de/plugin-development.md).

## Wie wird es installiert?

**Am besten mit einem Befehl.** Das ist der Weg, den wir empfehlen, denn er
läuft auf jeder unterstützten Distribution:

```sh
curl -fsSL https://raw.githubusercontent.com/LabRaTox/Deck-Switch/main/scripts/get.sh | bash
```

Das installiert `uv`, falls es fehlt, und dazu das neueste Release. Nach deinem
Passwort wirst du einmal gefragt, für Systempakete, die udev-Regel und die Gruppe
`input`. Danach findest du DECK//SWITCH in deinem Anwendungsmenü, und das Backend
startet mit jeder Anmeldung. Gibt es eine neue Version, sagt dir das Fenster
Bescheid und installiert sie auf Knopfdruck. Deine Einstellungen bleiben.

Verwaltest du deine Programme lieber über pacman oder apt? Dafür liegen am
[neuesten Release](https://github.com/LabRaTox/Deck-Switch/releases/latest)
fertige Pakete.

**Arch und CachyOS**:

```sh
sudo pacman -U ./deckswitch-*-x86_64.pkg.tar.zst
```

**Debian und Ubuntu**:

```sh
sudo apt install ./deckswitch_*_amd64.deb
```

**Aus dem Repository**, wenn du mitentwickeln willst:

```sh
git clone https://github.com/LabRaTox/Deck-Switch.git
cd Deck-Switch
./scripts/install.sh
```

Alles Weitere steht unter [Installation und Einrichtung](docs/de/setup.md).
Klemmt etwas, hilft oft ein Blick ins Log:
`journalctl --user -u deckswitch -f`.

## Mehr

- [Installation und Einrichtung](docs/de/setup.md): alle Wege, Updates, Sichern und
  Hilfe, wenn etwas klemmt
- [Bedienung](docs/de/operation.md): Tasten belegen, Seiten, Multi-Aktionen, Dials
  und Aussehen
- [Decks](docs/de/decks.md): Profile, mehrere Geräte, virtuelles Deck und Netz-Deck
- [Plugins](docs/de/plugins.md): was dabei ist und wie du mehr bekommst
- [Eigene Plugins schreiben](docs/de/plugin-development.md)
- [Aufbau und Entwicklung](docs/de/development.md): für alle, die am Code mitarbeiten
  möchten

Du hast eine Frage, eine Idee oder willst dein Layout zeigen? Komm auf unseren
[Discord-Server](https://discord.gg/2ckNnCZ4wq). Fehler und Wünsche kannst du auch
bei [GitHub](https://github.com/LabRaTox/Deck-Switch/issues) eintragen.

Ein großes Danke geht an Dean Camera. Die ganze Verbindung zum Gerät baut auf
[`python-elgato-streamdeck`](https://github.com/abcminiuser/python-elgato-streamdeck)
auf.

MIT, siehe [LICENSE](LICENSE). Dieses Projekt hat nichts mit Elgato oder
Corsair zu tun. „Stream Deck" ist eine Marke der Corsair Memory, Inc.
