# Decks: hardware, overlay and network

*[Deutsche Fassung](../de/decks.md)* · Back to the [overview](../../README.md).

Besides the Stream Deck connected to your computer, DECK//SWITCH lets you create decks
that you use on your screen or in a browser. So there are three kinds:

| Kind | How you use it | Handy when |
| --- | --- | --- |
| **Hardware deck** | on the Stream Deck connected to your computer by USB | you own one |
| **Virtual deck** | with the mouse on your screen | the device is out of reach or you don't have one |
| **Network deck** | in the browser on a phone, a tablet or another computer | someone is helping you while you stream |

You assign keys the same way on all three.

## Profiles

A profile is a set of pages of its own, for example one for streaming and one for
work. Every deck always shows exactly one profile. You choose it above the page
tree.

The button next to it opens the profile management. That is where you create, copy,
rename or delete profiles.

**Passing one on.** *Export* saves a profile with its images in a ZIP file, *Import
profile* reads it back in. Your existing profiles stay as they are. If you are
missing a plugin the profile uses, DECK//SWITCH shows you a list, and you can
install it from the store right there.

### Switching automatically

Your deck can show the right profile by itself as soon as a certain program is in
front. For now this only works on **KDE Plasma**.

In the profile management, pick a program under *Add program …*. You can also type a
name yourself. Part of it is enough: `obs` also matches `obs-studio`.

When you switch to another program, the previous profile comes back. If you choose a
profile yourself in between, your choice stays until one of the programs comes to
the front again.

### Switching from the deck

Put the *Switch profile* action on a key. If you leave the profile empty in the
action, the key takes you back to the previous one.

## Several decks at once

Just plug in another Stream Deck. It gets its own empty profile and its own settings
for brightness and screensaver. DECK//SWITCH recognises each device by its serial
number, so you can plug it into a different USB port and still find your layout.

With two or more decks, a switch appears at the top of the window. It selects the
deck you are editing. Under *Settings → Decks* you can rename decks and remove the
ones you no longer use. Their layout stays as a profile.

## Which Stream Decks work?

DECK//SWITCH is developed and tested on a **Stream Deck +**. The Original, Mini,
Neo, XL, Pedal, Studio and Stream Deck + XL are supported as well. We don't have
those models here and only test them in simulation. Do you own one? Then we'd love to
hear on [Discord](https://discord.gg/2ckNnCZ4wq) how it works for you.

**Stream Deck Neo:** The two touch keys go back and forward one page. They light up
when there is a page in that direction. The info bar shows the page and the time by
default. You can also assign it yourself in the editor, with actions that display
something, such as volume or system values.

## Virtual deck

A virtual deck floats above your windows as an overlay. When you click it, the
program you are working in stays active. That way a text typed by a key also ends up
in the right place.

You create one under *Settings → Decks → **+ Add virtual deck***. If the button is
greyed out, the text below it tells you what is missing on your system.

### Showing and hiding it

There are three ways:

* with a [shortcut](#shortcut) that works everywhere
* with a key on your real deck. Put the *Virtual deck* action on it
* with *Show overlay* in the editor. Click a page on the left, and the button is on
  the right

On KDE Plasma the deck can also appear right at the mouse pointer. The switch
*Appear at the mouse pointer* is in the action.

### Moving it

Drag the deck by its edge with the left mouse button to where you want it. With the
right mouse button you can grab it anywhere, even on the tiles. Next time it appears
in the same spot, as long as *Appear at the mouse pointer* is off.

### Adjusting it

Click a page on the left in the editor, and the settings of the deck are on the
right. It can have up to 16 columns, 8 rows and 8 dials, and the tiles can be between
48 and 256 pixels in size.

* **Transparent background:** Only the tiles float above the screen.
* **Hide empty tiles:** Unassigned slots are invisible and don't react to clicks.
* **Close deck after click:** The deck disappears as soon as you have clicked
  something.

A virtual deck has no brightness setting.

### Shortcut

Next to *Shortcut*, click *Record* and press the combination, for example
`Ctrl+Alt+D`. If it doesn't arrive, type it into the field by hand: `ctrl+alt+d`.
`AltGr` does not work.

If the combination is already taken, you see below the field who is using it. Choose
another one or free it there first.

On some desktops other than KDE Plasma you have to confirm the shortcut once. The
desktop may also give you a different combination. The one that applies is shown
below the field. After that you change it in the settings of your desktop.

## Network deck

A network deck hands a few keys to someone on your home network, for example your
moderator while you stream. Your guest opens an address in the browser and can start
right away, without installing anything. They only see this one deck and cannot
change anything about it.

### Setting it up

1. Create the deck under *Settings → Decks → **+ Network deck*** and assign the
   keys.
2. Set a **password** with at least 4 characters on the right under *Access*.
3. Send your guest the password and the **address** shown there. It looks something
   like this: `http://192.168.178.37:8771/deck/net-a1b2c3d4`

Hold, double press and push-to-talk work in the browser just like on the device.
Dials have − and + buttons there.

If you don't want to offer the deck for a while, switch off *Offer on the network*.

### Your guest can't connect?

Then the firewall on your computer is usually in the way. With `ufw` you open the
port for your home network like this. Adjust the address to your network:

```sh
sudo ufw allow from 192.168.178.0/24 to any port 8771 proto tcp
```

If another program is already using port 8771, set a different one under *Settings →
Decks* at *Port for network decks*. The address for your guest changes as well, and you
then need to open the new port in the firewall.

### Is it safe?

Over the network, all anyone can do is sign in, see the deck and press keys. Nobody
gets to your settings or your other decks that way. Without a password a deck is not
offered at all, and after five wrong attempts there is a five-minute break. If you
change the password, everyone has to sign in again.

The connection is not encrypted. So only use network decks on your own network, and
don't open the port in your router.

How this works technically is described under
[Layout, development and limits](development.md#on-security).
