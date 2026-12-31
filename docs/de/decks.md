# Decks: Hardware, Overlay und Netz

*[English version](../en/decks.md)* · Zurück zur [Übersicht](../../README.de.md).

Neben dem Stream Deck an deinem Rechner kannst du mit DECK//SWITCH auch Decks anlegen,
die du auf dem Bildschirm oder im Browser bedienst. Es gibt also drei Arten:

| Art | So bedienst du es | Praktisch, wenn |
| --- | --- | --- |
| **Hardware-Deck** | am Stream Deck, das per USB an deinem Rechner hängt | du eins hast |
| **Virtuelles Deck** | mit der Maus auf deinem Bildschirm | das Gerät nicht in Reichweite ist oder du keins hast |
| **Netz-Deck** | im Browser auf Handy, Tablet oder einem anderen Rechner | dir jemand beim Streamen helfen soll |

Belegen kannst du alle drei auf dieselbe Weise.

## Profile

Ein Profil ist ein eigener Satz Seiten, zum Beispiel eins fürs Streamen und eins
für die Arbeit. Jedes Deck zeigt immer genau ein Profil. Du wählst es über dem
Seitenbaum aus.

Mit dem Knopf daneben öffnest du die Profilverwaltung. Dort legst du Profile an,
kopierst sie, benennst sie um oder löschst sie.

**Weitergeben.** *Exportieren* speichert ein Profil mit seinen Bildern in einer
ZIP-Datei, *Profil importieren* liest sie wieder ein. Deine vorhandenen Profile
bleiben dabei, wie sie sind. Fehlt dir ein Plugin, das im Profil benutzt wird,
zeigt DECK//SWITCH dir eine Liste, und du kannst es gleich aus dem Store
installieren.

### Automatisch wechseln

Dein Deck kann von selbst das passende Profil zeigen, sobald ein bestimmtes
Programm vorn ist. Das geht zurzeit nur unter **KDE Plasma**.

Wähl in der Profilverwaltung ein Programm unter *Programm hinzufügen …* aus. Du
kannst auch selbst einen Namen eintippen. Ein Teil davon reicht: `obs` passt auch auf
`obs-studio`.

Wechselst du zu einem anderen Programm, kommt das vorherige Profil zurück. Wählst
du zwischendurch selbst ein Profil, bleibt es bei deiner Wahl, bis das nächste
Mal eines der Programme nach vorn kommt.

### Vom Deck aus wechseln

Leg dafür die Aktion *Profil wechseln* auf eine Taste. Lässt du das Profil in der
Aktion leer, führt die Taste zurück zum vorherigen.

## Mehrere Decks gleichzeitig

Steck einfach ein weiteres Stream Deck an. Es bekommt ein eigenes, leeres Profil
und eigene Einstellungen für Helligkeit und Bildschirmschoner. DECK//SWITCH
erkennt jedes Gerät an seiner Seriennummer. Deshalb kannst du es auch an einem anderen
USB-Anschluss einstecken und findest deine Belegung wieder.

Ab zwei Decks erscheint oben im Fenster ein Umschalter. Damit wählst du, welches
du gerade bearbeitest. Unter *Einstellungen → Decks* kannst du Decks umbenennen
und solche entfernen, die du nicht mehr benutzt. Ihre Belegung bleibt als Profil
erhalten.

## Welche Stream Decks gehen?

Entwickelt und am Gerät getestet wird DECK//SWITCH mit einem **Stream Deck +**.
Unterstützt werden auch Original, Mini, Neo, XL, Pedal, Studio und Stream Deck
+ XL. Diese Modelle haben wir selbst nicht hier und testen sie nur simuliert. Hast
du eins davon? Dann freuen wir uns, wenn du uns auf
[Discord](https://discord.gg/2ckNnCZ4wq) erzählst, wie es läuft.

**Stream Deck Neo:** Die beiden Touch-Tasten blättern eine Seite zurück und vor.
Sie leuchten, wenn es in diese Richtung weitergeht. Die Infoleiste zeigt von
Haus aus Seite und Uhrzeit. Du kannst sie im Editor auch selbst belegen, mit
Aktionen, die etwas anzeigen, zum Beispiel Lautstärke oder Systemwerte.

## Virtuelles Deck

Ein virtuelles Deck liegt als Overlay über deinen Fenstern. Klickst du darauf,
bleibt das Programm aktiv, in dem du gerade arbeitest. So landet auch ein Text,
den eine Taste tippt, an der richtigen Stelle.

Du legst es unter *Einstellungen → Decks → **+ Virtuelles Deck anlegen*** an.
Ist der Knopf ausgegraut, steht darunter, was auf deinem System fehlt.

### Ein- und ausblenden

Dafür gibt es drei Wege:

* mit einem [Kurzbefehl](#kurzbefehl), der überall funktioniert
* mit einer Taste auf deinem echten Deck. Leg dafür die Aktion *Virtuelles Deck*
  darauf
* mit *Overlay zeigen* im Editor. Klick dafür links eine Seite an, dann steht der
  Knopf rechts

Unter KDE Plasma kann das Deck auch direkt am Mauszeiger erscheinen. Den Schalter
*Am Mauszeiger erscheinen* findest du in der Aktion.

### Verschieben

Zieh das Deck am Rand mit der linken Maustaste dorthin, wo du es haben möchtest.
Mit der rechten Maustaste kannst du es überall anfassen, auch auf den Kacheln.
Beim nächsten Mal erscheint es wieder an dieser Stelle, solange *Am Mauszeiger
erscheinen* aus ist.

### Anpassen

Klick im Editor links eine Seite an, dann stehen rechts die Einstellungen des
Decks. Es kann bis zu 16 Spalten, 8 Reihen und 8 Dials haben, die Kacheln sind zwischen
48 und 256 Pixel groß.

* **Hintergrund transparent:** Nur die Kacheln schweben über dem Bildschirm.
* **Leere Kacheln ausblenden:** Unbelegte Plätze sind unsichtbar und
  reagieren nicht auf Klicks.
* **Deck nach Klick schließen:** Das Deck verschwindet, sobald du etwas
  angeklickt hast.

Eine Helligkeit gibt es beim virtuellen Deck nicht.

### Kurzbefehl

Klick bei *Kurzbefehl* auf *Aufnehmen* und drück die Kombination, zum Beispiel
`Strg+Alt+D`. Kommt sie nicht an, tipp sie von Hand in das Feld: `ctrl+alt+d`.
Mit `AltGr` geht es nicht.

Ist die Kombination schon vergeben, siehst du unter dem Feld, wer sie benutzt.
Nimm dann eine andere oder gib sie dort erst frei.

Auf manchen Desktops außerhalb von KDE Plasma musst du den Kurzbefehl einmal
bestätigen. Dabei kann der Desktop dir auch eine andere Kombination geben. Welche
gilt, steht unter dem Feld. Ändern kannst du sie danach in den Einstellungen
deines Desktops.

## Netz-Deck

Mit einem Netz-Deck gibst du jemandem in deinem Heimnetz ein paar Tasten in die
Hand, zum Beispiel deinem Moderator beim Streamen. Dein Gast öffnet eine Adresse
im Browser und kann loslegen, ohne etwas zu installieren. Er sieht nur dieses
eine Deck und kann nichts daran ändern.

### Einrichten

1. Leg das Deck unter *Einstellungen → Decks → **+ Netz-Deck*** an und beleg die
   Tasten.
2. Vergib rechts unter *Zugang* ein **Passwort** mit mindestens 4 Zeichen.
3. Schick deinem Gast das Passwort und die **Adresse**, die dort steht. Sie sieht
   ungefähr so aus: `http://192.168.178.37:8771/deck/net-a1b2c3d4`

Halten, Doppeldruck und Push-to-Talk funktionieren im Browser wie am Gerät. Dials
haben dort die Knöpfe − und +.

Möchtest du das Deck eine Weile nicht anbieten, schalte *Im Netz anbieten* aus.

### Dein Gast kommt nicht drauf?

Meistens blockiert dann die Firewall auf deinem Rechner. Mit `ufw` gibst du den
Port für dein Heimnetz so frei. Passe die Adresse an dein Netz an:

```sh
sudo ufw allow from 192.168.178.0/24 to any port 8771 proto tcp
```

Benutzt schon ein anderes Programm den Port 8771, stell unter *Einstellungen → Decks*
bei *Port für Netz-Decks* einen anderen ein. Die Adresse für deinen Gast ändert sich
dadurch auch, und in der Firewall musst du dann den neuen Port freigeben.

### Ist das sicher?

Über das Netz kann man sich nur anmelden, das Deck sehen und Tasten drücken. An
deine Einstellungen und deine anderen Decks kommt so niemand. Ohne Passwort wird
ein Deck gar nicht erst angeboten, und nach fünf falschen Versuchen ist fünf
Minuten Pause. Änderst du das Passwort, müssen sich alle neu anmelden.

Die Verbindung ist nicht verschlüsselt. Benutze Netz-Decks deshalb nur in deinem
eigenen Netz und gib den Port nicht im Router frei.

Wie das technisch gelöst ist, steht unter
[Aufbau und Entwicklung](development.md#zur-sicherheit).
