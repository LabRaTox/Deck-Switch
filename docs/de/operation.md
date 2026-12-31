# Bedienung

*[English version](../en/operation.md)* · Zurück zur [Übersicht](../../README.de.md).

Hier erfährst du, wie du dein Deck einrichtest. Für den Anfang reicht der erste
Abschnitt. Alles andere kannst du nachlesen, wenn du es brauchst.

## Die erste Taste belegen

In der Mitte des Fensters siehst du dein Deck, links alle Aktionen und rechts
die Einstellungen der Taste, die du gerade ausgewählt hast.

Zieh eine Aktion von links auf eine Taste oder einen Dial. Rechts stellst du
ein, was sie tun soll und wie sie aussieht. Speichern musst du nicht, die
Änderung ist gleich auf dem Gerät.

In der App siehst du von einer Taste meistens nur eine Vorschau. Was sich laufend
ändert, zum Beispiel Uhrzeiten, Messwerte oder Animationen, verfolgst du am besten
direkt auf dem Deck.

Ein paar Handgriffe, die du oft brauchst:

* **Tauschen:** Zieh eine Belegung auf eine andere.
* **Ausprobieren:** ▶ auf der Kachel löst die Aktion aus, ohne dass du zum Deck
  greifen musst.
* **Entfernen:** ✕ auf der Kachel oder `Entf`.
* **Kopieren:** Rechtsklick auf die Kachel, oder wie gewohnt `Strg+C`, `Strg+X`
  und `Strg+V`.

Suchst du eine bestimmte Aktion, tipp einfach in *Aktion suchen …*. Manche
Aktionen gehen nur auf Tasten oder nur auf Dials, das steht dann dabei. Plugins,
die du selten brauchst, klappst du mit einem Klick auf ihren Namen zu. Am Griff
⠿ ziehst du sie in die Reihenfolge, die dir gefällt.

### Vertan?

`Strg+Z` nimmt die letzte Änderung zurück, `Strg+Umschalt+Z` oder `Strg+Y` holt
sie wieder. Die Pfeile über dem Deck machen dasselbe. Auch eine gelöschte Seite
bekommst du so zurück, samt ihren Unterseiten und den Tasten, die dorthin
führten.

Das klappt für die letzten 100 Schritte, bis du das Fenster schließt. Spielst du
eine Sicherung ein oder importierst ein Profil, beginnt der Verlauf neu.
Änderungen in den Einstellungen und gelöschte Profile holt `Strg+Z` nicht zurück,
dafür gibt es die
[Sicherungen](setup.md#sichern-wiederherstellen-weitergeben).

### Eine Taste wiederfinden

Bei vielen Seiten verliert man leicht den Überblick. Mit `Strg+F` oder der Lupe
über dem Deck durchsuchst du alle Seiten und Profile, zum Beispiel nach einer
Beschriftung, einer Aktion oder einem Programm. Wähl den Treffer mit den
Pfeiltasten aus und drück `Enter`, dann springt der Editor zur Taste.

## Seiten und Ordner

Reichen die Tasten nicht, legst du weitere Seiten an. Links neben dem Deck siehst
du sie alle als Baum:

* **+** oben legt eine Seite an, **↳** eine Unterseite.
* Ein Doppelklick oder F2 benennt eine Seite um.
* Zum Sortieren ziehst du eine Seite an ihren neuen Platz. Lässt du sie mitten
  auf einer anderen los, wird sie deren Unterseite. Mit der Tastatur geht es mit
  `Alt` und den Pfeiltasten.
* Der Papierkorb löscht eine Seite mit allen Unterseiten und fragt vorher nach.
  Nur die Startseite bleibt immer da.

Unterseiten sind praktisch, wenn mehrere Seiten zusammengehören, zum Beispiel alles
für OBS. Beim Wischen und Blättern bleibst du dann unter diesen Seiten, und *Zurück*
bringt dich wieder eine Ebene nach oben.

Damit du die Seiten auch am Deck erreichst, bringt das Plugin *Streamdeck*
passende Aktionen mit: *Ordner*, *Home*, *Zurück*, *Gehe zu Seite*, *Nächste
Seite*, *Vorherige Seite* und *Seitenanzeige*. Ziehst du *Ordner* auf eine Taste,
wird die Unterseite gleich mit angelegt.

Hat dein Deck einen Touchstrip, kannst du auch wischen: nach links zur nächsten
Seite, nach rechts zur vorherigen. Wie weit du wischen musst, stellst du in den
Einstellungen unter *Touchstrip* ein. Dort kannst du das Wischen auch abschalten.

## Drücken, Doppeldruck, Halten

Eine Taste kann bis zu drei Aktionen haben, eine für jede Art zu drücken. Du
wechselst rechts über die drei Reiter zwischen ihnen. Ein Punkt am Reiter zeigt
dir, wo schon etwas liegt.

Hat eine Taste nur eine Aktion, löst sie sofort beim Drücken aus. Mit einem
Doppeldruck wartet sie einen kurzen Moment, ob du noch einmal drückst. Mit einer
Aktion auf Halten löst sie erst beim Loslassen aus.

Beide Zeiten kannst du in den Einstellungen für jedes Deck anpassen:
*Doppeldruck-Fenster* (280 ms) und *Schwelle für langen Druck* (500 ms).

> **Tipp für Push-to-Talk:** Leg es auf eine Taste ohne Doppeldruck und ohne
> Halten. Nur dann ist dein Mikrofon genau so lange offen, wie du drückst.

## Multi-Aktionen

Mit einer *Multi-Aktion* erledigt eine Taste mehrere Dinge nacheinander, zum
Beispiel ein Programm starten, kurz warten und dann einen Text tippen.

Zieh *Multi-Aktion* auf eine Taste. Rechts erscheint eine leere Liste, in die du
weitere Aktionen von links hineinziehst. *+ Aktion* geht auch. Mit *+ Pause*
fügst du eine Wartezeit ein, und die Reihenfolge änderst du durch Ziehen.

Jeder Schritt hat einen Haken. Nimmst du ihn weg, wird der Schritt übersprungen.
Das hilft, wenn du herausfinden willst, an welcher Stelle etwas hakt.

Soll die Kette immer wieder laufen, schalte *Wiederholen, bis erneut gedrückt
wird* ein.

*Multi-Aktion (Umschalter)* hat zwei Ketten. Der erste Druck startet die eine,
der nächste die andere. Eine Multi-Aktion in einer anderen geht nicht.

## Dials

Die meisten Aktionen auf einem Dial regeln beim Drehen etwas, zum Beispiel die
Lautstärke.

**Links und rechts getrennt belegen.** Unter *Dial-Belegung* kannst du jeder
Drehrichtung eine eigene Aktion geben, etwa links „vorheriger Titel“ und rechts
„nächster Titel“. Damit ein schneller Dreh nicht gleich zehn Titel überspringt,
löst die Aktion nur alle zwei Rasten aus. Das änderst du unter *Auslösen alle …
Rasten*. Soll beim Drücken gar nichts passieren, leg dort die Aktion *Leer* ab.

**Mehrere Belegungen auf einem Dial.** Mit *+ Eintrag* legst du weitere
Belegungen auf denselben Dial. Am Gerät kommst du mit einem langen Druck zur
nächsten, ein kurzer Druck löst die aktuelle aus. Im Editor wählst du oben, welche
du gerade bearbeitest.

## Aussehen einer Taste

Rechts unter *Aussehen* stellst du Symbol, Beschriftung und Hintergrund ein. In der
Vorschau siehst du gleich, wie das aussieht.

**Beschriftung.** Du kannst jede Schriftart nehmen, die auf deinem Rechner
installiert ist, und Größe, Farbe, Position und Ausrichtung wählen.

**Hintergrund.** Zur Auswahl stehen Farbe, Verlauf, Textur, Akzent, Transparent
und ein eigenes Bild. Transparent lohnt sich auf dem Touchstrip, weil dort das
Hintergrundbild der Seite durchscheint. Auf einer Taste ist es einfach schwarz.

**Animierte Bilder.** GIFs und animierte WebP- und PNG-Dateien laufen auf der
Taste ab. In den Einstellungen kannst du die Bildrate ändern oder Animationen
ganz abschalten.

**Eigene Tastenbilder.** *Tastenbild gestalten* öffnet einen kleinen Bildeditor.
Dort schneidest du ein Bild zu, drehst es und schreibst Text darauf. Das Ergebnis
übernimmst du als ganzes Tastenbild oder nur als Symbol.

## Bildschirmschoner

In den Einstellungen unter *Bildschirmschoner* wählst du ein Bild oder ein
Plugin, das nach einer Weile über das ganze Deck läuft. Voreingestellt sind
600 Sekunden ohne Eingabe und 40 % Helligkeit. Mit *Jetzt zeigen* siehst du
sofort, wie es aussieht. Sobald du eine Taste drückst, ist deine Belegung wieder
da.

## Hintergrundbild für den Touchstrip

Jede Seite kann ein eigenes Hintergrundbild für den Touchstrip haben. Klick die
Seite links im Seitenbaum an, dann findest du rechts den Abschnitt
*Hintergrundbild Touchstrip*.

Am schärfsten wird es beim Stream Deck + mit 800 × 100 Pixeln. Sind Symbole und
Texte darauf schlecht zu lesen, nimm die Deckkraft etwas zurück. Dials, denen du
einen eigenen Hintergrund gegeben hast, behalten ihn.

## KI-Assistenten (MCP)

Wenn du magst, kann ein KI-Assistent wie Claude Tasten für dich drücken.
Voreingestellt darf er das bei keiner. Du gibst jede einzeln frei: Taste
auswählen, rechts unten *Für KI-Assistenten freigeben* einschalten und
dazuschreiben, wofür sie da ist, etwa „Schaltet das Mikrofon in Discord stumm“.

Der Assistent sieht von einer freigegebenen Taste nur diese Beschreibung, die
Beschriftung und den Namen der Aktion. Er erreicht die Tasten der Profile, die
gerade auf einem Deck liegen.

Die Adresse zum Verbinden steht in den Einstellungen unter *KI-Assistenten
(MCP)*. Für Claude Code sieht das so aus:

```sh
claude mcp add --transport http deckswitch http://127.0.0.1:8770/mcp
```

Will dein Programm lieber einen Befehl starten, findest du ihn an derselben
Stelle. Erreichbar ist das alles nur von deinem eigenen Rechner aus.

## Das Symbol in der Leiste

Solange DECK//SWITCH läuft, siehst du in der Leiste ein kleines Symbol. Ist es
farbig, ist dein Deck verbunden. Ist es grau, wurde keins gefunden.

* **Klick** öffnet das Fenster.
* **Scrollen** ändert die Helligkeit des Decks.
* **Rechtsklick** öffnet ein Menü, über das du das Deck neu verbinden oder
  DECK//SWITCH beenden kannst.

Unter GNOME brauchst du für solche Symbole eine Erweiterung. Ohne sie fehlt nur
das Symbol, dein Deck funktioniert trotzdem.
