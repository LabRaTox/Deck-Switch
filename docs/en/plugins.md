# Plugins

*[Deutsche Fassung](../de/plugins.md)* · Back to the [overview](../../README.md).

Everything your deck can do comes from plugins. The most important ones are already
included, and you'll find many more in the store. Open it in the app under *Plugins*.

## Already built in

| Plugin | What you do with it |
| --- | --- |
| **Audio** | adjust the volume or set it to a fixed value, mute the microphone (push-to-talk too), switch the output device, turn single programs up or down |
| **Multi action** | run several actions one after another |
| **Soundboard** | play and stop sounds |
| **System** | start and close programs, open folders, files and links, run shell commands, send hotkeys, type text, control music, switch windows and desktops, take screenshots, lock, log out and shut down, show system values, change the monitor brightness |
| **Streamdeck** | switch between pages, folders and profiles, change the brightness of the deck, show a virtual deck |
| **Tabler icons** | icons for your keys |

### Good to know

**Hotkey.** Click *Record* and press the combination. If it doesn't arrive because your
desktop uses it itself, type it into the field by hand.

**Type text.** This types every character you can reach directly on your keyboard.
Characters that need an accent key first are left out.

**Windows and desktops.** This works on KDE Plasma, Hyprland and Sway. On Plasma you
can use every global shortcut KDE knows, even if you never assigned a key to it. On
Hyprland and Sway there is a fixed selection for fullscreen, moving windows,
workspaces and the like.

**Session.** So that you don't shut down your computer by accident, you have to press
twice. After the first press the key shows "Sure?".

**Multimedia.** This controls whatever is playing, be it the browser or your music
program. You can also pick a certain program.

**Soundboard.** Every sound can have its own output device. Your viewers hear the
jingle while your headphones stay quiet.

**Switch output.** Whatever is playing moves to the new device too. If you don't
want that, switch off *Move running streams*.

**Level meter.** *Volume* and *Set volume* can show how loud it is right now. From
-12 dB the bar turns yellow, from -3 dB red. You can switch it off in the action.

**Monitor brightness.** Your monitor has to support DDC/CI. On many monitors you have
to switch it on in the monitor's own menu first.

**System values.** Graphics card values are available for NVIDIA and AMD, but not for
Intel.

### When an action is missing

Not every desktop can do everything. DECK//SWITCH doesn't offer actions that wouldn't
work for you. If such an action is already on a key, you see "Has no effect in this
session" and the reason on the right.

## Finding and installing plugins

Under *Plugins* you start on *Discover*. It shows what is new, popular or recently
updated. If you already know what you are looking for, type it in at the top. The other
tabs have everything sorted by type and category.

Click *Install*, and the plugin is there. You don't need an account for that. If it
needs other packages, they are installed along with it. Your system may ask for your
password then.

You don't have to worry about security here. We review every plugin before it appears in
the store.

Some plugins need an address or an account afterwards, such as OBS or Twitch. You enter
that on the plugin's card under *Plugin settings*. What you need for it is in the plugin's
description. Click its name to read it.

### Updating

When there is a new version, a button with the new version number appears on the
plugin's card. If there are several, use *Update all*. If it says "Needs DECK//SWITCH …
or newer", update the app first.

### Switching off and uninstalling

The switch on the card turns a plugin off without deleting it. *Uninstall* removes it
completely. The keys that use it disappear as well, so you are asked first. Built-in
plugins cannot be uninstalled.

### Rating

On a plugin's detail page you give a thumbs up or down to say whether you recommend it,
and you can add a few words. For that you sign in with your GitHub account (*Sign in to
the store*).

## Installing plugins

You have a plugin that isn't in the store? Under *Install plugins*, drop the ZIP file
into the field or enter an address. Only use plugins from people you trust. We haven't
reviewed these, and a plugin may do anything on your computer that you may do.

### streamdeck:// links

Some websites let you click a plugin directly. You then get a notification and confirm
the installation in the DECK//SWITCH window. Nothing happens unless you say yes.

Would you like to offer such a link yourself? It looks like this:

```
streamdeck://install?url=https://example.com/my-plugin.zip&sha256=…
```

You can leave out the checksum at the end. With it, people can be sure they install
exactly your file.

## Your own plugins

Is something missing? A plugin is a folder with a description and a bit of Python.
[Writing your own plugins](plugin-development.md) shows you how to build one.

When it is finished, submit it to the store under *Submit a plugin*. You can also see
there how far the review is and what the moderators have to say.
