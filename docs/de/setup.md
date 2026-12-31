# Installation und Einrichtung

*[English version](../en/setup.md)* · Zurück zur [Übersicht](../../README.de.md).

Schön, dass du DECK//SWITCH ausprobieren willst! Am besten nimmst du die
Installation [mit einem Befehl](#mit-einem-befehl-alle-distributionen). Sie
läuft auf jeder unterstützten Distribution, und du musst vorher nichts
zusammensuchen. Für Arch, Debian und Ubuntu gibt es zusätzlich fertige Pakete,
falls du deine Programme lieber alle über pacman oder apt verwaltest.

## Mit einem Befehl (alle Distributionen)

**Das ist der Weg, den wir dir empfehlen.** Terminal auf, Zeile rein, fertig:

```sh
curl -fsSL https://raw.githubusercontent.com/LabRaTox/Deck-Switch/main/scripts/get.sh | bash
```

Das installiert `uv`, falls es fehlt, entpackt das neueste Release nach
`~/.local/share/deckswitch/app` und richtet alles ein. Du brauchst dafür weder
Node noch Rust noch einen Compiler, denn Fenster und Oberfläche sind im Release
schon fertig gebaut.

Zwischendurch wirst du einmal nach deinem Passwort gefragt. Damit werden
fehlende Systempakete installiert, der Zugriff auf das Deck eingerichtet (die
udev-Regel) und dein Benutzer in die Gruppe `input` eingetragen. Danach läuft
das Backend, auch nach jeder neuen Anmeldung, und du findest DECK//SWITCH in
deinem Anwendungsmenü.

Um neue Versionen musst du dich nicht kümmern, das Fenster sagt dir Bescheid
(mehr dazu unter [Updates](#updates)). Du kannst auch einfach denselben Befehl
noch einmal ausführen. Deine Einstellungen bleiben in beiden Fällen erhalten.

Wenn du Fragen hast, schau ins Menü *Hilfe*. Von dort kommst du zum Repository
und zu unserer Discord-Community, und unter *Über* siehst du, welche Version bei
dir läuft.

### Wo das läuft

Ausprobiert haben wir die Installation auf Arch, Debian 12 und 13, Ubuntu 22.04,
24.04 und 25.04, Fedora 42 und 43, openSUSE Tumbleweed und Leap 15.6.

Bei einem Fedora mit Image, zum Beispiel Bazzite, musst du einmal selbst ran:
Der Installer zeigt dir den passenden `rpm-ostree`-Befehl, und die Pakete sind
nach dem nächsten Neustart da.

Unter GNOME und Ubuntu gibt es kein `layer-shell`. Das virtuelle Deck läuft dort
über XWayland. Es taucht trotzdem nicht in der Fensterleiste auf und nimmt dir
beim Tippen nicht den Fokus weg.

### Wieder entfernen

Falls DECK//SWITCH doch nichts für dich ist:

```sh
~/.local/share/deckswitch/app/scripts/delete.sh
```

Deine Einstellungen in `~/.config/deckswitch/` und deine Bilder und Plugins in
`~/.local/share/deckswitch/` bleiben dabei liegen, falls du es dir noch einmal
anders überlegst. Mit `--all` kommen sie auch weg. Vorher wirst du aber noch
einmal gefragt.

## Arch und CachyOS

Für alle, die ihre Programme gern über pacman verwalten, liegt am GitHub-Release
ein Paket. Lade es herunter und installiere es:

```sh
curl -fLO https://github.com/LabRaTox/Deck-Switch/releases/download/v1.5.0/deckswitch-1.5.0-2-x86_64.pkg.tar.zst
sudo pacman -U ./deckswitch-1.5.0-2-x86_64.pkg.tar.zst
```

Das war es schon. Alles, was DECK//SWITCH braucht, kommt mit. Öffne es jetzt
einfach aus deinem Anwendungsmenü, das Backend startet gleich mit. Soll dein Deck
schon nach dem Anmelden funktionieren, ohne dass du das Fenster öffnest, schalte
in den Einstellungen **Beim Anmelden starten** ein.

Auch hier meldet sich das Fenster, wenn es etwas Neues gibt (siehe
[Updates](#updates)).

Hattest du für eine ältere Fassung `python-elgato-streamdeck` aus dem AUR
installiert? DECK//SWITCH braucht das nicht mehr. Wenn kein anderes Programm es
benutzt, kannst du es entfernen.

Selbst bauen geht natürlich auch:

```sh
git clone https://github.com/LabRaTox/Deck-Switch.git
cd Deck-Switch/packaging/aur
makepkg -si
```

## Debian und Ubuntu

Für Debian 12 und 13 und Ubuntu 22.04, 24.04 und 25.04 (x86-64) gibt es eine
`.deb`-Datei, dieselbe für alle fünf. Lade sie vom
[neuesten Release](https://github.com/LabRaTox/Deck-Switch/releases/latest)
herunter und installiere sie in dem Ordner, in dem sie gelandet ist:

```sh
sudo apt install ./deckswitch_*_amd64.deb
```

Danach startest du DECK//SWITCH ganz normal aus dem Anwendungsmenü, das Backend
startet gleich mit. Soll dein Deck schon nach dem Anmelden funktionieren, ohne
dass du das Fenster öffnest, schalte in den Einstellungen
**Beim Anmelden starten** ein.

Hattest du DECK//SWITCH vorher mit dem einen Befehl installiert? Dann entferne
diese Fassung bitte zuerst, sonst läuft weiter die alte. Deine Einstellungen
bleiben:

```sh
~/.local/share/deckswitch/app/scripts/delete.sh
```

Und falls du das Paket wieder loswerden willst: `sudo apt remove deckswitch`.
Einstellungen, Bilder und Plugins bleiben in deinem Home-Ordner liegen.

## Updates

Kurz nach dem Start und danach alle zwölf Stunden schaut DECK//SWITCH auf GitHub
nach, ob es ein neues Release gibt. Wenn ja, bekommst du eine Benachrichtigung,
und neben *Hilfe* erscheint der Knopf **Update verfügbar**. Klick ihn ruhig an,
er zeigt dir erst einmal nur, was neu ist. Los geht es erst mit
**Jetzt installieren**.

Während der Installation geht dein Deck kurz aus. Danach startet das Fenster von
selbst neu, und deine Einstellungen sind alle noch da.

Was dabei im Hintergrund passiert, hängt davon ab, wie du installiert hast:

| Installation | Was beim Update passiert |
| --- | --- |
| mit einem Befehl | Der Installer läuft noch einmal. Startet die neue Version nicht, bekommst du die alte zurück |
| Arch-Paket | Das neue Paket wird geladen, gegen seine SHA-256-Prüfsumme geprüft und mit pacman installiert. Dein System fragt dich nach dem Passwort |
| Debian-Paket | Dasselbe mit apt |
| Git-Checkout | Du bekommst nur Bescheid und aktualisierst selbst mit git |

Du möchtest lieber selbst nachsehen? Unter *Einstellungen → Updates* kannst du
die automatische Suche abschalten und von Hand suchen. Ging etwas schief, findest
du das Protokoll der letzten Installation in
`~/.local/share/deckswitch/update/update.log`.

## Aus dem Repo

Du willst mitentwickeln oder einfach in den Code schauen? Gern:

```sh
git clone https://github.com/LabRaTox/Deck-Switch.git
cd Deck-Switch
./scripts/install.sh
```

`install.sh` macht dasselbe wie der eine Befehl von oben, nur `uv` installiert
es nicht für dich. Fehlt es, hält das Skript an und zeigt dir, wie du es
bekommst. Hast du `npm` und `cargo` auf dem Rechner, wird das Fenster gleich aus
deinem Checkout gebaut. Du kannst das Skript so oft ausführen, wie du willst,
kaputt geht dabei nichts.

Ein paar Schalter gibt es auch:

| Option | |
| --- | --- |
| `--no-root` | fasst nichts an, was root braucht, und zeigt dir, was du noch selbst machen musst |
| `--no-download` | nimmt nichts vom Release und baut alles bei dir |
| `--no-start` | installiert alles, startet den Dienst aber nicht |
| `--no-autostart` | startet jetzt, aber nicht bei der nächsten Anmeldung |

Die Oberfläche erreichst du dann im Browser unter <http://127.0.0.1:8770>. Als
eigenes Fenster öffnest du sie so:

```sh
./scripts/start-gui.sh
```

## Gerätezugriff (udev)

Normalerweise musst du hier nichts tun, die Installation hat das schon erledigt.
Wenn dein Deck aber nicht gefunden wird, lohnt sich ein Blick.

Linux lässt erst einmal nur root an das Stream Deck. Eine kleine udev-Regel
ändert das. So richtest du sie von Hand ein:

```sh
sudo install -m 644 packaging/70-streamdeck.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules
sudo udevadm trigger --subsystem-match=usb --subsystem-match=hidraw --subsystem-match=misc
```

Zieh das Stream Deck danach einmal ab und steck es wieder an.

Dieselbe Regel kümmert sich auch um `/dev/uinput`. Darüber läuft die virtuelle
Tastatur, die hinter **Tastenkombination** und **Text tippen** steckt. Damit das
klappt, richtet die Installation alles Nötige ein. Falls eine der beiden Aktionen
trotzdem nichts tut, hilft das hier:

```sh
groups | grep -q input || sudo usermod -aG input "$USER"
```

Das wirkt erst, wenn du dich einmal ab- und wieder angemeldet hast. Funktioniert
es dann immer noch nicht, öffne die Einstellungen einer Hotkey-Aktion. Dort
steht, was noch fehlt.

## Wenn das Fenster nicht aufgeht

Das Fenster blitzt kurz auf und ist nach einer halben Sekunde wieder weg? Im
Terminal steht `Gdk-Message: Error 71 (Protokollfehler) dispatching to Wayland
display`? Dann vertragen sich bei dir WebKitGTK und Wayland nicht. Mit NVIDIA
unter KDE passiert das jedes Mal.

In der Regel merkst du davon kaum etwas. Geht der erste Versuch schief, startet
das Fenster sofort noch einmal, diesmal ohne den DMABUF-Renderer. Darum kümmert
sich `packaging/deckswitch-gui.sh`. In den Paketen heißt dasselbe Skript
`deckswitch-gui`, und im Checkout ruft `scripts/start-gui.sh` es auf.

Damit du den Fehlversuch nicht jedes Mal abwarten musst, merkt sich das Skript,
was funktioniert hat:

```
~/.cache/deckswitch/fensterstart
```

Die Notiz gilt, solange Sitzungsart, NVIDIA-Treiber und WebKit-Version gleich
bleiben. Ändert sich davon etwas, zum Beispiel durch ein Treiber-Update,
probiert das Skript es neu aus. Updates von Mesa oder vom AMD- oder
Intel-Treiber bekommt es nicht mit. Wenn das Fenster nach so einem Update
Ärger macht, lösch die Datei einfach. Sie wird neu angelegt, sobald das Fenster
einmal mindestens 5 Sekunden offen war.

Du kannst den Renderer auch gleich selbst abschalten:

```sh
export WEBKIT_DISABLE_DMABUF_RENDERER=1
```

## Im Anwendungsmenü

Den Eintrag im Menü legt die Installation für dich an. Fehlt er im Checkout,
kannst du ihn nachholen oder auch wieder entfernen:

```sh
./scripts/install-desktop-entry.sh            # eintragen
./scripts/install-desktop-entry.sh --remove   # wieder entfernen
```

Eintrag und Symbol landen unter `~/.local/share`, sudo brauchst du dafür nicht.
Die Pakete für Arch, Debian und Ubuntu bringen ihren Eintrag selbst mit.

Läuft das Backend noch nicht, wenn du DECK//SWITCH aus dem Menü öffnest, wird es
gleich mit gestartet. Zuerst versucht der Starter es über
`systemctl --user start deckswitch.service`. Klappt das nicht, startet er das
Backend direkt, aus dem `.venv` des Checkouts oder als `/usr/bin/deckswitch`. In
dem Fall läuft es weiter, bis du dich abmeldest, auch wenn du das Fenster
schließt.

Mit dem Dienst aus dem nächsten Abschnitt bist du besser dran. Er startet das
Backend schon beim Anmelden und auch nach einem Absturz wieder.

## Beim Anmelden starten

Am einfachsten geht das in den Einstellungen mit dem Schalter
**Beim Anmelden starten**. Er richtet den systemd-Dienst ein und schaltet ihn
für dich ein oder aus.

Im Checkout geht es auch im Terminal:

```sh
./scripts/install-service.sh               # einrichten, jetzt und beim Anmelden starten
./scripts/install-service.sh --no-enable   # einrichten und starten, aber nicht beim Anmelden
./scripts/install-service.sh --remove      # wieder entfernen
```

## Sichern, wiederherstellen, weitergeben

In deinem Deck steckt irgendwann viel Arbeit. Wie du sie sicherst, findest du in
den Einstellungen unter **Sichern & Wiederherstellen**:

| | |
| --- | --- |
| **Belegung exportieren** | Speichert deine Konfiguration als kleine, lesbare JSON-Datei. Hochgeladene Bilder sind nicht dabei |
| **Sicherungspaket** | Packt die Konfiguration *und* alle deine Bilder in eine ZIP-Datei. Das ist das Richtige für ein Backup oder den Umzug auf einen anderen Rechner |
| **Frühere Stände** | Hier kommst du zurück, wenn du dich verklickt hast. DECK//SWITCH hebt vor dem Überschreiben eine Kopie auf, höchstens eine pro Stunde. Nach 24 Stunden bleibt von jedem Tag nur die letzte, nach 7 Tagen wird auch die gelöscht. Mehr als dreißig Kopien werden es nie |

Du möchtest nur ein einzelnes Profil weitergeben? Klick in der Profilverwaltung
auf **Exportieren** neben dem Profil. Die Bilder daraus kommen mit in die Datei.
Mit **Profil importieren** wird es auf der anderen Seite *zusätzlich* angelegt.
Überschrieben wird nichts, und wenn es den Namen schon gibt, kommt eine Nummer
dahinter.

Zwei Dinge sind in keiner Sicherung dabei:

- **Klänge vom Soundboard.** Die Dateien liegen dort, wo du sie abgelegt hast,
  und DECK//SWITCH merkt sich nur den Pfad. Sichere sie zusammen mit deinen
  anderen Dateien.
- **Plugins, die du nachinstalliert hast.** Die holst du dir nach dem
  Wiederherstellen aus dem Store.
