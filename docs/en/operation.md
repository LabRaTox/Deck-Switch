# Using DECK//SWITCH

*[Deutsche Fassung](../de/operation.md)* · Back to the
[overview](../../README.md).

This page shows you how to set up your deck. The first section is enough to get
going. You can look up the rest when you need it.

## Your first key

In the middle of the window you see your deck, on the left all the actions, and on
the right the settings of the key you have selected.

Drag an action from the left onto a key or a dial. On the right you choose what it
does and what it looks like. There is no need to save, the change is on the device
right away.

In the app you mostly see just a preview of a key. Anything that keeps changing, such as
clocks, readings or animations, is best watched on the deck itself.

A few things you will do often:

* **Swap:** Drag one assignment onto another.
* **Try it out:** ▶ on the tile runs the action, so you don't have to reach for the
  deck.
* **Remove:** ✕ on the tile, or `Del`.
* **Copy:** Right-click the tile, or use `Ctrl+C`, `Ctrl+X` and `Ctrl+V` as usual.

If you are looking for a certain action, just type into *Search actions …*. Some
actions only work on keys or only on dials, and it says so next to them. Plugins
you rarely use can be collapsed with a click on their name. Drag the ⠿ handle to
put them in the order you like.

### Made a mistake?

`Ctrl+Z` takes back the last change, `Ctrl+Shift+Z` or `Ctrl+Y` brings it back. The
arrows above the deck do the same. You can even get a deleted page back this way,
along with its sub-pages and the keys that led there.

This works for the last 100 steps, until you close the window. Restoring a backup
or importing a profile starts the history over. Changes in the settings and deleted
profiles are not covered by `Ctrl+Z`, that is what the
[backups](setup.md#backup-restore-hand-over) are for.

### Finding a key again

With many pages it is easy to lose track. `Ctrl+F` or the magnifier above the deck
searches all pages and profiles, for example for a label, an action or a program.
Pick a result with the arrow keys and press `Enter`, and the editor jumps to the
key.

## Pages and folders

When you run out of keys, add more pages. You see all of them as a tree to the left
of the deck:

* **+** at the top adds a page, **↳** adds a sub-page.
* A double click or F2 renames a page.
* To sort, drag a page to its new place. Drop it onto the middle of another page and
  it becomes a sub-page of that one. On the keyboard, use `Alt` and the arrow keys.
* The trash icon deletes a page with all its sub-pages, and asks first. Only the
  home page always stays.

Sub-pages are handy when several pages belong together, for example everything for OBS.
Swiping and paging then stay among those pages, and *Back* takes you up one level again.

To get to your pages from the deck, use the actions of the *Streamdeck* plugin:
*Folder*, *Home*, *Back*, *Go to page*, *Next page*, *Previous page* and *Page
indicator*. When you drag *Folder* onto a key, the sub-page is created along with
it.

If your deck has a touch strip, you can swipe as well: left for the next page, right
for the previous one. How far you have to swipe is in the settings under *Touch
strip*. You can also switch swiping off there.

## Press, double press, hold

A key can have up to three actions, one for each way of pressing it. Switch between
them with the three tabs on the right. A dot on a tab shows you where something is
already assigned.

If a key has only one action, it fires the moment you press it. With a double press
it waits briefly to see whether you press again. With an action on hold it fires
when you let go.

You can change both times for each deck in the settings: *Double press window*
(280 ms) and *Long press threshold* (500 ms).

> **Tip for push-to-talk:** Put it on a key without double press and without hold.
> Only then is your microphone open exactly as long as you press.

## Multi actions

With a *Multi action*, one key does several things in a row, for example start a
program, wait a moment and then type a text.

Drag *Multi action* onto a key. An empty list appears on the right, and you drag
more actions from the left into it. *+ Action* works too. *+ Delay* adds a pause,
and you change the order by dragging.

Every step has a checkbox. Clear it and the step is skipped. That helps when you
want to find out where something gets stuck.

If the chain should keep running, switch on *Repeat until pressed again*.

*Multi action switch* has two chains. The first press starts one, the next press
the other. You cannot put a multi action inside another one.

## Dials

Most actions on a dial adjust something when you turn it, such as the volume.

**Separate actions for left and right.** Under *Dial assignment* you can give each
direction its own action, say "previous track" on the left and "next track" on the
right. So that a quick turn doesn't skip ten tracks at once, the action fires only
every two detents. You change that under *Trigger every … detents*. If pressing the
dial should do nothing at all, put the *Empty* action there.

**Several assignments on one dial.** *+ Entry* adds more assignments to the same
dial. On the device, a long press takes you to the next one and a short press runs
the current one. In the editor you pick at the top which one you are editing.

## The look of a key

Icon, label and background are on the right under *Appearance*. The preview shows you right
away what it looks like.

**Label.** You can use any font installed on your computer and choose size, colour,
position and alignment.

**Background.** You can pick a colour, a gradient, a texture, the accent colour,
transparent or an image of your own. Transparent is useful on the touch strip,
because the page's wallpaper shows through there. On a key it is simply black.

**Animated images.** GIFs and animated WebP and PNG files play on the key. In the
settings you can change the frame rate or switch animations off.

**Your own key images.** *Design key image* opens a small image editor. You crop and
rotate a picture there and write text on it. Use the result as the whole key image
or just as the icon.

## Screensaver

In the settings under *Screensaver* you choose an image or a plugin that covers the
whole deck after a while. The defaults are 600 seconds without input and 40 %
brightness. *Show now* lets you see it right away. As soon as you press a key, your
layout is back.

## Wallpaper for the touch strip

Every page can have its own wallpaper for the touch strip. Click the page in the
page tree on the left, and you'll find the *Touch strip wallpaper* section on the
right.

On the Stream Deck + it looks sharpest at 800 × 100 pixels. If icons and text are
hard to read on it, lower the opacity a bit. Dials you have given a background of
their own keep it.

## AI assistants (MCP)

If you like, an AI assistant such as Claude can press keys for you. By default it
may not press any. You release each one yourself: select the key, switch on *Release
for AI assistants* at the bottom right and write down what it is for, for example
"Mutes the microphone in Discord".

Of a released key the assistant sees only this description, the label and the name
of the action. It can reach the keys of the profiles that are currently on a deck.

The address to connect to is in the settings under *AI assistants (MCP)*. For Claude
Code it looks like this:

```sh
claude mcp add --transport http deckswitch http://127.0.0.1:8770/mcp
```

If your program would rather start a command, you'll find that in the same place.
All of this can only be reached from your own computer.

## The tray icon

While DECK//SWITCH is running, you see a small icon in the system tray. When it is
coloured, your deck is connected. When it is grey, none was found.

* **Click** opens the window.
* **Scrolling** changes the brightness of the deck.
* **Right-click** opens a menu where you can reconnect the deck or quit
  DECK//SWITCH.

GNOME needs an extension for icons like this. Without it only the icon is missing,
your deck still works.
