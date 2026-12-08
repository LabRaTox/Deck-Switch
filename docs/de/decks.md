# Decks: Hardware, Overlay und Netz

*[English version](../en/decks.md)* · Zurück zur [Übersicht](../../README.de.md).

Ein „Deck" ist in DECK//SWITCH nicht zwingend ein Gerät am USB-Anschluss. Es
gibt drei Bauarten, und oberhalb der Bedienung sind sie gleichwertig: eigenes
Profil mit eigenem Seitenbaum, Tastenlogik mit Doppeldruck und Halten,
Multi-Aktionen, Dial-Stacks, Bildschirmschoner. Die Kacheln entstehen bei
allen dreien in derselben Zeichenkette.

| Bauart | Bedient über | Wozu |
| --- | --- | --- |
| **Hardware** | Elgato Stream Deck am USB | der Normalfall |
| **Virtuelles Deck** | Overlay auf dem eigenen Bildschirm | wenn das Gerät gerade nicht in Reichweite ist |
| **Netz-Deck** | Browser eines anderen Rechners | wenn jemand anderes mitsteuern soll |

## Profile

Ein Profil ist ein eigener Satz Seiten. Jedes Deck zeigt genau eines. Bei
zwei Geräten kann jedes ein anderes zeigen.

Gewählt wird es über dem Seitenbaum. Der Knopf daneben öffnet die Verwaltung:
anlegen, umbenennen, kopieren, löschen. Ein neues Profil beginnt entweder
leer (*Leeres Profil*) oder als Kopie eines vorhandenen (*Kopie von …*). Eine
Kopie bekommt eigene Seiten mit eigenen Kennungen; Ordnertasten und „Gehe zu
Seite" zeigen danach in die Kopie und nicht mehr ins Original.

*Exportieren* speichert ein Profil samt seiner Bilder als ZIP-Datei. *Profil
importieren* liest so eine Datei wieder ein. Ein importiertes Profil kommt
immer hinzu und ersetzt nie ein vorhandenes.

Ein exportiertes Profil nennt die Plugins, die es benutzt, samt Version.
Fehlt beim Einspielen eines davon, ist es zu alt oder abgeschaltet, zeigt
die App eine Liste. Was der Store in passender Fassung hat, lässt sich dort
gleich installieren oder aktualisieren, ein abgeschaltetes Plugin
einschalten. Dasselbe gilt für eine eingespielte Sicherung. Ältere Pakete
ohne diese Angabe gehen auch, dann fehlt nur die Mindestversion.

Das letzte Profil lässt sich nicht löschen, denn ein Deck ohne Profil hätte
keine Seite und damit nichts anzuzeigen. Wird ein Profil gelöscht, das gerade
ein Deck anzeigt, wandert dieses Deck auf ein anderes.

**Automatisch nach Programm.** Trägst du in der Profilverwaltung Programme
ein (`obs`, `code`, …), wechselt jedes Deck von selbst auf dieses Profil,
sobald eines davon vorn ist. Passt keines mehr, kommt zurück, was vorher
galt. Wer zwischendurch von Hand wählt, behält seine Wahl. Eine Wahl von Hand
hebt die Automatik auf, bis das nächste Mal ein Muster passt.

Programme wählst du aus der Liste *Programm hinzufügen …*, die aus den
Menüeinträgen des Systems kommt, oder du tippst einen Namen in das Feld
daneben. Der Knopf *Vorderes Fenster: …* trägt das Fenster ein, das gerade
vorn ist.

Gesucht wird in der Fensterklasse *und* im Titel, ohne Rücksicht auf Groß-
und Kleinschreibung, als Teilstück: `obs` trifft `obs` wie `obs-studio`.

Das geht nur unter **KDE Plasma**. Unter Wayland verrät kein Protokoll einer
gewöhnlichen Anwendung, welches Fenster den Fokus hat; KDE lässt aber Skripte
in den Compositor, und genau eines davon meldet uns die Wechsel. Auf anderen
Desktops steht in der Verwaltung, dass die Automatik aus ist, und warum.

**Vom Deck aus wechseln.** Die Aktion *Profil wechseln* legt einen Wechsel
auf eine Taste. Ohne eingestelltes Profil führt sie zurück zum vorigen,
damit reicht eine Taste je Profil und eine für den Rückweg. Liegt das
eingestellte Profil gerade an, bekommt die Taste einen Rahmen.

## Mehrere Decks gleichzeitig

Es können mehrere Stream Decks gleichzeitig angeschlossen sein. Jedes Gerät
ist eigenständig: eigenes Profil, eigene Helligkeit, eigener
Bildschirmschoner, eigene Zeiten für Halten und Doppeldruck.

Zugeordnet wird über die **Seriennummer**. Ein Deck darf also an einem
anderen USB-Anschluss stecken oder in anderer Reihenfolge erkannt werden und
findet trotzdem seine Belegung wieder. Kommt ein bisher unbekanntes Gerät
dazu, legt die App ein leeres Profil dafür an.

Sobald es mehr als ein Deck gibt, stehen sie in der Kopfzeile als
Umschalter, nach Bauart gruppiert. Eine Bauart mit einem Deck bekommt einen
Knopf, eine mit mehreren Decks eine Auswahlliste. Der Editor bearbeitet
immer genau eines. Unter *Einstellungen → Decks* kannst du Decks umbenennen.
Ein Hardware-Deck, das nicht mehr verbunden ist, lässt sich dort entfernen,
ebenso jedes virtuelle oder Netz-Deck, solange es mehr als ein Deck gibt.
Sein Profil bleibt erhalten.

Wer nur ein Deck hat, merkt von alldem nichts.

## Welches Stream Deck?

Die Oberfläche richtet sich nach dem angeschlossenen Gerät. Tastenzahl,
Rasteranordnung und ob es Dials gibt, kommen aus der Gerätemeldung und nicht
aus einer festen Annahme. Ein Stream Deck XL zeigt 8 × 4 Tasten, ein Mini
3 × 2, und ohne Dials fällt der Touchstrip-Bereich ganz weg.

Entwickelt und am Gerät getestet ist der **Stream Deck +**. Die übrigen
Modelle sind gegen vorgetäuschte Gerätemeldungen getestet, aber nie an echter
Hardware. Dazu gehören Original, Mini (auch die Discord-Ausgabe), Neo, XL,
Pedal, Studio und Stream Deck + XL. Der Studio hat zwei Dials ohne
Touchstrip, der + XL sechs Dials über einem durchgehenden Streifen.

Der **Neo** hat unter den acht Tasten eine kleine Infoleiste (248 × 58
Pixel) und links und rechts davon je eine Touch-Taste. Die Touch-Tasten
blättern eine Seite zurück und vor und leuchten nur, wenn es in diese
Richtung weitergeht. Die Infoleiste zeigt von sich aus Seite und Uhrzeit.
Im Editor steht sie unter den Tasten und lässt sich belegen wie eine Taste,
allerdings nur mit Aktionen, die etwas anzeigen: Lautstärke,
Systemmonitor, Seitenzahl und was Plugins dafür freigeben. Drücken lässt
sie sich nicht.

---

## Virtuelles Deck (Overlay)

Unter *Einstellungen → Decks → **+ Virtuelles Deck anlegen*** entsteht ein
Deck mit frei wählbarem Raster (Spalten, Reihen, Dials, Kachelgröße), das als
**Overlay** über dem Bildschirm liegt.

**Es ist mit Absicht kein Fenster.** Über `zwlr_layer_shell_v1` liegt die
Fläche auf der Overlay-Ebene: kein Eintrag in der Fensterleiste, kein
Alt-Tab, kein Rahmen, und vor allem **kein Fokus**. Daran scheitert so etwas
sonst. Würde ein Klick auf die Taste den Fokus stehlen, tippte die Aktion
*Text tippen* danach ins Deck und nicht in die Anwendung, aus der du kamst.
Unter KWin nachgemessen: Der Klick kommt an, der Fokus bleibt beim
Vordergrundfenster.

Wo es keine Layer-Surface gibt, unter GNOME oder ohne das Modul LayerShellQt
wie unter Ubuntu, läuft das Deck als X11-Fenster über XWayland und unter X11
direkt. Es bleibt über allen Fenstern und nimmt ebenfalls keinen Fokus, unter
Mutter 42 und 46 nachgemessen. Geht beides nicht, ist *+ Virtuelles Deck
anlegen* ausgegraut und nennt den Grund.

**Herbeirufen** kannst du es auf drei Wegen:

* über einen **globalen Kurzbefehl**, siehe unten
* über den Knopf *Overlay zeigen* in den Seiten-Eigenschaften des Editors
  (keine Taste ausgewählt)
* über die Aktion **Virtuelles Deck** (Plugin *Streamdeck*) auf einer Taste
  des echten Decks, wahlweise umschaltend und auf Wunsch **am Mauszeiger**

Wo der Zeiger steht, verrät unter Wayland kein Client-Protokoll, und das ist
Absicht. KWin weiß es aber und darf D-Bus rufen. Also fragen wir über ein
winziges KWin-Skript zurück an uns selbst. Ohne KDE erscheint das Overlay an
seiner gemerkten Stelle. Kein Fehler, nur weniger bequem.

### Verschieben und ablegen

Ist *Am Mauszeiger erscheinen* **aus**, kannst du das Overlay dorthin legen,
wo es hingehört. Die Stelle wird gespeichert und gilt bei jedem weiteren
Aufruf:

* **linke Maustaste** auf dem Rand rings um die Kacheln
* **rechte Maustaste** überall, auch auf den Kacheln. Das brauchst du, wenn
  bei durchsichtigem Grund und ausgeblendeten leeren Kacheln kaum freie
  Fläche übrig ist.

Während des Ziehens tritt das Overlay zurück. Als X11-Fenster (direkt oder
über XWayland) folgt es dem Zeiger. Als Layer-Shell-Fläche springt es beim
Loslassen an die neue Stelle, denn so eine Fläche lässt sich im Betrieb
nicht verschieben. `Window::setMargins` aus layer-shell-qt merkt sich den
Wert und meldet ihn als Signal, erreicht die laufende Wayland-Fläche damit
aber nicht. Deshalb baut die App sie an der neuen Stelle neu auf.

### Einstellungen

Im Editor stehen Raster und Overlay-Schalter rechts in den
Seiten-Eigenschaften. Spalten gehen von 1 bis 16, Reihen von 1 bis 8, Dials
von 0 bis 8, die Kachelgröße stufenlos von 48 bis 256 Pixel. Ein neues Deck
beginnt mit 4 × 2 Tasten und ohne Dials. Dazu gibt es drei Schalter:

* **Hintergrund transparent.** Ohne Platte darunter schweben nur die Kacheln
  über dem Bildschirm.
* **Leere Kacheln ausblenden.** Unbelegte Plätze bleiben unsichtbar und
  nehmen auch keine Klicks an. Ihr Platz bleibt aber frei, damit die übrigen
  Kacheln nicht bei jeder Belegung springen.
* **Deck nach Klick schließen.** Das Overlay verschwindet von selbst, sobald
  eine Kachel angeklickt wurde.

### Kurzbefehl

Darunter steht der **Kurzbefehl**, der genau dieses Overlay holt und wieder
wegschickt, von überall und ohne die Oberfläche zu öffnen. Wer nur ein
virtuelles Deck hat, braucht ihn: Ein Deck ohne Gehäuse hat sonst keinen
Griff. Drück *Aufnehmen* und tipp die Kombination. Das Feld kannst du auch
von Hand beschreiben (`ctrl+alt+d`), weil der Browser manche Kombinationen
abfängt, bevor die Seite sie sieht.

Unter KDE Plasma wird der Kurzbefehl bei `kglobalaccel` angemeldet. Das hat
drei Folgen, die du kennen solltest:

* Er steht danach auch in den **KDE-Systemeinstellungen** unter *Kurzbefehle
  → DECK//SWITCH* und lässt sich dort ändern.
* Eine **schon vergebene Kombination wird abgelehnt** und nicht weggenommen.
  Unter dem Feld steht dann, wem sie gehört. Wer sie trotzdem will, nimmt sie
  erst dort weg.
* Beendet sich das Backend, ist der Kurzbefehl wieder frei. Es bleibt nichts
  stehen, hinter dem kein Programm mehr steckt.

Ohne `kglobalaccel` läuft der Kurzbefehl über die Schnittstelle
GlobalShortcuts von `xdg-desktop-portal`. Dort ist deine Kombination nur ein
Wunsch. Der Desktop fragt nach einer Bestätigung und kann eine andere
Kombination vergeben. Dann steht unter dem Feld „Der Desktop hat dafür …
vergeben." Ändern kannst du die Kombination danach in den Einstellungen des
Desktops.

`AltGr` geht nicht. Bei Qt ist das keine Modifier-Stufe, die ein globaler
Kurzbefehl abbilden kann. Ein leeres Feld heißt: kein Kurzbefehl.

Die Kacheln bekommen **runde Ecken mit echter Transparenz**. Gerundet wird
schon beim Zeichnen und nicht im Overlay, weil Qt nur rechteckig zuschneiden
kann und die Ecken sonst als Quadrate stehen blieben.

Die **Helligkeit** gibt es hier nicht. Ein Overlay hat keine
Hintergrundbeleuchtung, die sich drosseln ließe, und beide denkbaren
Übertragungen wären schlechter als gar keine: Als Deckkraft wird die Kachel
durchscheinend und auf hellem Grund unlesbar, als Abdunkeln stimmen die
Farben nicht mehr mit der Vorschau überein. Der Regler in der Kopfzeile ist
deshalb ausgegraut, und in den Einstellungen fehlt das Feld für die
Helligkeit bei einem virtuellen Deck.

**Voraussetzungen:** `qt6-declarative` (bringt `qml6` mit). Ohne das Modul
LayerShellQt oder unter GNOME läuft das Overlay über X11 oder XWayland, wie
oben beschrieben. Fehlt etwas, sagt es die Oberfläche im Klartext.

---

## Netz-Deck

Ein Netz-Deck bedient **jemand anderes im selben Netz** im Browser. Gedacht
ist es für den Moderator, der während des Streams mitsteuern soll, ohne an
deinen Rechner zu müssen. Er sieht genau dieses eine Deck und kann nichts
daran ändern.

Anlegen kannst du es unter *Einstellungen → Decks → **+ Netz-Deck***. Belegt
wird es wie jedes andere Deck, und im Editor stehen rechts Raster, Passwort
und Adresse. Für das Raster gelten dieselben Grenzen wie beim virtuellen
Deck.

### Einrichten

1. Deck anlegen und die Tasten belegen.
2. Im Editor unter *Zugang* ein **Passwort** setzen, mindestens 4 Zeichen.
3. Die angezeigte **Adresse** an den Gast weitergeben, etwa
   `http://192.168.178.37:8771/deck/net-a1b2c3d4`.

Der Schalter *Im Netz anbieten* ist bei einem neuen Deck an. Ausgeschaltet
bleibt das Deck ein gewöhnliches Deck auf deinem Rechner. *Passwort
entfernen* löscht das Passwort, danach wird das Deck nicht mehr angeboten.
Die Adressen erscheinen nur, solange der Server wirklich lauscht, jede mit
einem Knopf *Kopieren* daneben.

Der Gast öffnet die Adresse, gibt das Passwort ein und hat das Deck vor sich.
Installieren muss er nichts. Die Seite ist eine einzelne Datei ohne
Bibliotheken und läuft auf Handy, Tablet und fremdem Laptop.

Drücken und Loslassen gehen einzeln ans Backend, damit Halten, Doppeldruck
und Push-to-Talk genau wie am Gerät greifen. Dials haben − und + mit
Wiederholung beim Halten.

Falls eine Firewall läuft, muss der Port frei sein. Lieber nur fürs eigene
Subnetz als pauschal:

```sh
sudo ufw allow from 192.168.178.0/24 to any port 8771 proto tcp
```

Voreingestellt ist Port 8771. Ändern lässt er sich nur in der
Konfigurationsdatei, als `network_port` im Abschnitt `app` von
`~/.config/deckswitch/config.json`.

### Wie es abgesichert ist

Der reguläre Server, der die Oberfläche bedient, bindet voreingestellt
**ausschließlich an `127.0.0.1`**. Ändern lässt sich das mit `--host` oder
mit `host` im Abschnitt `app` der Konfiguration. Er darf alles: Belegungen
ändern, Plugins installieren, die Konfiguration exportieren, samt der
Zugangsdaten in den Plugin-Einstellungen. So etwas gehört nicht ins Netz.
Außerdem beantwortet er nur Anfragen, deren `Host`-Kopf `127.0.0.1`,
`localhost`, `::1` oder den eingestellten Host nennt.

Ins Netz geht eine **zweite, absichtlich winzige Anwendung** auf einem
eigenen Port, voreingestellt 8771. Sie kann drei Dinge: anmelden, Kacheln
zeigen, Tasten drücken. Einen Endpunkt, mit dem sich etwas ändern ließe, gibt
es dort schlicht nicht. Der Schutz liegt in dem, was fehlt, und nicht in
einer Regel, die jemand später aufweicht.

Dazu:

* Das **Passwort** wird nur abgeleitet gespeichert (PBKDF2-HMAC-SHA256,
  210 000 Runden, eigenes Salz). In der Konfigurationsdatei steht kein
  Klartext.
* Nach dem Anmelden gilt ein **Token**, zwölf Stunden lang und an genau ein
  Deck gebunden.
* Ein **Passwortwechsel trennt alle**, die gerade verbunden sind.
* Nach fünf Fehlversuchen ist die Adresse fünf Minuten **gesperrt**, und
  jeder Fehlversuch kostet zusätzlich eine halbe Sekunde.
* **Ohne Passwort wird ein Deck gar nicht angeboten.** Ist kein Netz-Deck
  mehr aktiv, hört der Server ganz auf zu lauschen. Ein offener Port ohne
  Zweck ist eine Angriffsfläche ohne Gegenwert.

Was das **nicht** leistet: Die Verbindung ist unverschlüsselt. Im eigenen
Netz ist das vertretbar. Über fremde Netze oder gar das Internet gehört ein
Netz-Deck nicht.
