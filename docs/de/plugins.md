# Plugins

*[English version](../en/plugins.md)* · Zurück zur [Übersicht](../../README.de.md).

Alles, was dein Deck kann, kommt aus Plugins. Die wichtigsten sind schon dabei,
viele weitere findest du im Store. Den öffnest du in der App unter *Plugins*.

## Schon eingebaut

| Plugin | Was du damit machst |
| --- | --- |
| **Audio** | Lautstärke regeln oder auf einen festen Wert setzen, Mikrofon stumm schalten (auch Push-to-Talk), Ausgabegerät wechseln, einzelne Programme lauter oder leiser stellen |
| **Multi-Aktion** | mehrere Aktionen nacheinander auslösen |
| **Soundboard** | Klänge abspielen und anhalten |
| **System** | Programme starten und beenden, Ordner, Dateien und Links öffnen, Shell-Befehle ausführen, Tastenkombinationen senden, Text tippen, Musik steuern, Fenster und Arbeitsflächen wechseln, Bildschirmfotos machen, sperren, abmelden und ausschalten, Systemwerte anzeigen, Monitorhelligkeit ändern |
| **Streamdeck** | zwischen Seiten, Ordnern und Profilen wechseln, Helligkeit des Decks ändern, virtuelles Deck zeigen |
| **Tabler-Icons** | Symbole für deine Tasten |

### Gut zu wissen

**Tastenkombination.** Klick auf *Aufnehmen* und drück die Kombination. Kommt sie
nicht an, weil dein Desktop sie selbst benutzt, tipp sie von Hand in das Feld.

**Text tippen.** Getippt werden alle Zeichen, die du auf deiner Tastatur direkt
erreichst. Zeichen, für die du erst eine Akzenttaste drücken musst, werden
ausgelassen.

**Fenster & Arbeitsfläche.** Das geht unter KDE Plasma, Hyprland und Sway. Unter
Plasma stehen dir alle globalen Kurzbefehle zur Verfügung, die KDE kennt, auch
wenn du ihnen nie eine Taste gegeben hast. Unter Hyprland und Sway gibt es eine
feste Auswahl für Vollbild, Verschieben, Arbeitsflächen und Ähnliches.

**Sitzung.** Damit du deinen Rechner nicht aus Versehen ausschaltest, musst du
zweimal drücken. Beim ersten Mal zeigt die Taste „Sicher?“.

**Multimedia.** Gesteuert wird, was gerade spielt, ob Browser oder Musikprogramm.
Du kannst auch ein bestimmtes Programm festlegen.

**Soundboard.** Jeder Klang kann ein eigenes Ausgabegerät haben. So hören deine
Zuschauer den Jingle, und auf deinen Kopfhörern bleibt es ruhig.

**Ausgabegerät wechseln.** Was gerade läuft, zieht mit auf das neue Gerät um.
Möchtest du das nicht, schalte *Laufende Streams mitziehen* aus.

**Pegelanzeige.** *Lautstärke* und *Lautstärke setzen* zeigen auf Wunsch, wie laut
es gerade ist. Ab -12 dB wird der Balken gelb, ab -3 dB rot. Abschalten kannst du
das in der Aktion.

**Monitorhelligkeit.** Dein Monitor muss dafür DDC/CI unterstützen. Bei vielen
schaltest du es erst im Menü des Monitors ein.

**Systemwerte.** Werte der Grafikkarte gibt es mit NVIDIA und AMD, mit Intel
nicht.

### Wenn eine Aktion fehlt

Nicht jeder Desktop kann alles. Aktionen, die bei dir nicht funktionieren würden,
zeigt DECK//SWITCH gar nicht erst an. Liegt so eine Aktion schon auf einer Taste,
steht rechts „Wirkungslos in dieser Sitzung“ und der Grund.

## Plugins finden und installieren

Unter *Plugins* landest du zuerst auf *Discover*. Dort siehst du, was neu, beliebt
oder gerade aktualisiert ist. Weißt du schon, was du suchst, tipp es oben ein. In
den übrigen Reitern findest du alles nach Art und Kategorie sortiert.

Klick auf *Installieren*, und das Plugin ist da. Ein Konto brauchst du dafür
nicht. Benötigt es weitere Pakete, werden die gleich mit installiert. Dabei kann
dein System nach deinem Passwort fragen.

Um die Sicherheit musst du dir dabei keine Sorgen machen. Wir prüfen jedes Plugin,
bevor es im Store erscheint.

Manche Plugins brauchen danach noch eine Adresse oder ein Konto, zum Beispiel OBS
oder Twitch. Das trägst du auf der Karte des Plugins unter *Plugin-Einstellungen*
ein. Was du dafür brauchst, steht in der Beschreibung des Plugins. Klick dazu auf
seinen Namen.

### Aktualisieren

Gibt es eine neue Fassung, erscheint auf der Karte des Plugins ein Knopf mit der
neuen Versionsnummer. Bei mehreren hilft *Alle aktualisieren*. Steht dort
„Braucht DECK//SWITCH … oder neuer“, aktualisiere zuerst die App.

### Abschalten und deinstallieren

Mit dem Schalter auf der Karte legst du ein Plugin still, ohne es zu löschen. Ganz
weg kommt es mit *Deinstallieren*. Dabei verschwinden auch die Tasten, die es
benutzen. Du wirst deshalb vorher gefragt. Eingebaute Plugins kannst du nicht
deinstallieren.

### Bewerten

Auf der Detailseite eines Plugins sagst du mit Daumen hoch oder runter, ob du es
empfiehlst, und kannst ein paar Worte dazuschreiben. Dafür meldest du dich mit
deinem GitHub-Konto an (*Im Store anmelden*).

## Nachinstallieren

Du hast ein Plugin, das nicht im Store ist? Unter *Plugins installieren* ziehst du
die ZIP-Datei in das Feld oder gibst eine Adresse ein. Nimm nur Plugins von
Leuten, denen du vertraust. Diese Plugins haben wir nicht geprüft, und ein Plugin darf
auf deinem Rechner alles, was du auch darfst.

### streamdeck://-Links

Auf manchen Webseiten kannst du ein Plugin direkt anklicken. Du bekommst dann eine
Benachrichtigung und bestätigst die Installation im Fenster von DECK//SWITCH. Ohne
dein Ja passiert nichts.

Du möchtest selbst so einen Link anbieten? Er sieht so aus:

```
streamdeck://install?url=https://example.com/mein-plugin.zip&sha256=…
```

Die Prüfsumme am Ende kannst du weglassen. Mit ihr ist sichergestellt, dass genau
deine Datei installiert wird.

## Eigene Plugins

Fehlt dir etwas? Ein Plugin ist ein Ordner mit einer Beschreibung und etwas
Python. Wie du eins baust, zeigt dir
[Eigene Plugins schreiben](plugin-development.md).

Ist es fertig, reichst du es unter *Plugin einreichen* beim Store ein. Dort siehst
du auch, wie weit die Prüfung ist und was dir die Moderation dazu schreibt.
