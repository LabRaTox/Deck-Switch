# Installation and setup

*[Deutsche Fassung](../de/setup.md)* · Back to the
[overview](../../README.md).

Great that you want to give DECK//SWITCH a try! Your best bet is to install it
[with one command](#with-one-command-all-distributions). That works on every
supported distribution, and there is nothing you need to gather first. For Arch,
Debian and Ubuntu there are ready-made packages too, in case you like to keep
all your programs in pacman or apt.

## With one command (all distributions)

**This is the way we recommend.** Open a terminal, paste this line, done:

```sh
curl -fsSL https://raw.githubusercontent.com/LabRaTox/Deck-Switch/main/scripts/get.sh | bash
```

It installs `uv` if you don't have it, unpacks the newest release into
`~/.local/share/deckswitch/app` and sets everything up. You don't need Node, Rust
or a compiler, because the window and the interface are already built in the
release.

Along the way you are asked for your password once. It is used to install missing
system packages, to set up access to the deck (the udev rule) and to add your
user to the `input` group. After that the backend is running, it comes back every
time you log in, and you'll find DECK//SWITCH in your application menu.

You don't have to keep an eye out for new versions, the window tells you about
them (more under [Updates](#updates)). Running the same command again works too.
Your settings stay either way.

If you have questions, have a look at the *Help* menu. It takes you to the
repository and to our Discord community, and *About* shows which version you are
running.

### Where it runs

We have tried the installation on Arch, Debian 12 and 13, Ubuntu 22.04, 24.04 and
25.04, Fedora 42 and 43, openSUSE Tumbleweed and Leap 15.6.

On an image-based Fedora such as Bazzite there is one step you do yourself: the
installer shows you the right `rpm-ostree` command, and the packages are there
after the next reboot.

### Removing it

If DECK//SWITCH turns out not to be for you:

```sh
~/.local/share/deckswitch/app/scripts/delete.sh
```

Your settings in `~/.config/deckswitch/` and your images and plugins in
`~/.local/share/deckswitch/` are left alone, in case you change your mind. With
`--all` they go too, but you are asked once more before that happens.

## Arch and CachyOS

If you like to manage your programs with pacman, there is a package attached to
the GitHub release. Download it and install it:

```sh
curl -fLO https://github.com/LabRaTox/Deck-Switch/releases/download/v1.5.0/deckswitch-1.5.0-2-x86_64.pkg.tar.zst
sudo pacman -U ./deckswitch-1.5.0-2-x86_64.pkg.tar.zst
```

That's it. Everything DECK//SWITCH needs comes along. Now just open it from your
application menu.

The window lets you know about new versions here too (see [Updates](#updates)).

Did you install `python-elgato-streamdeck` from the AUR for an older version?
DECK//SWITCH no longer needs it. If no other program uses it, you can remove it.

## Debian and Ubuntu

For Debian 12 and 13 and Ubuntu 22.04, 24.04 and 25.04 (x86-64) there is a `.deb`
file, the same one for all five. Download it from the
[latest release](https://github.com/LabRaTox/Deck-Switch/releases/latest) and
install it from the folder it ended up in:

```sh
sudo apt install ./deckswitch_*_amd64.deb
```

Then open DECK//SWITCH from your application menu as usual.

Did you install DECK//SWITCH with the one command before? Then please remove that
version first, otherwise the old one keeps running. Your settings stay:

```sh
~/.local/share/deckswitch/app/scripts/delete.sh
```

And if you want to get rid of the package again: `sudo apt remove deckswitch`.
Settings, images and plugins stay in your home folder.

## Updates

Shortly after it starts, and every twelve hours after that, DECK//SWITCH checks
GitHub for a new release. If there is one, you get a notification and the button
**Update available** shows up next to *Help*. Go ahead and click it, at first it
only shows you what is new. Nothing gets installed until you press
**Install now**.

Your deck goes dark for a moment during the installation. Then the window
restarts on its own, and all your settings are still there.

What happens behind the scenes depends on how you installed it:

| Installation | What an update does |
| --- | --- |
| with one command | The installer runs again. If the new version does not start, you get the old one back |
| Arch package | The new package is downloaded, checked against its SHA-256 and installed with pacman. Your system asks for your password |
| Debian package | The same with apt |
| git checkout | You are only told about it and update with git yourself |

Would you rather check yourself? Under *Settings → Updates* you can switch the
automatic search off and search by hand. If something went wrong, the log of the
last installation is in `~/.local/share/deckswitch/update/update.log`.

## From the repository

You want to help out, or just have a look at the code? You're welcome to:

```sh
git clone https://github.com/LabRaTox/Deck-Switch.git
cd Deck-Switch
./scripts/install.sh
```

`install.sh` does the same as the one command above, except that it doesn't
install `uv` for you. If `uv` is missing, the script stops and shows you how to
get it. If you have `npm` and `cargo`, the window is built from your checkout
right away. You can run the script as often as you like, it won't break anything.

There are a few switches as well:

| Option | |
| --- | --- |
| `--no-root` | leaves everything alone that needs root and shows you what is left to do |
| `--no-download` | takes nothing from the release and builds everything on your machine |
| `--no-start` | installs everything but doesn't start the service |
| `--no-autostart` | starts now, but not at the next login |

Then open DECK//SWITCH from your application menu as usual.

## When your deck is not found

Unplug the Stream Deck once and plug it back in. After the first installation
that is usually all it takes.

If that doesn't help, run the command from above again. It adds whatever is
still missing. If you used one of the packages, just install it again.

Is there other Stream Deck software running, StreamController for example? Then
close it. Only one program can use the deck at a time.

## When hotkeys do nothing

Log out and back in once. After the first installation, *Hotkey* and *Type text*
often only work after that. If still nothing happens, open the settings of the
action. They tell you what is missing.

## When the window does not open

The window flashes up and is gone right away? Usually DECK//SWITCH sorts this out
itself and opens it again immediately. If it stays closed anyway, after an update
of the graphics driver for example, delete this file and start again:

```sh
rm ~/.cache/deckswitch/fensterstart
```

If it still doesn't open, try this:

```sh
WEBKIT_DISABLE_DMABUF_RENDERER=1 ~/.local/share/deckswitch/app/scripts/start-gui.sh
```

If you installed one of the packages, use this command instead:

```sh
WEBKIT_DISABLE_DMABUF_RENDERER=1 deckswitch-gui
```

## Start at login

DECK//SWITCH starts by itself when you log in. If you don't want that, turn off
**Start at login** in the settings.

## Backup, restore, hand over

Sooner or later there is a lot of work in your deck. You can back it up in the
settings under **Backup & restore**:

| | |
| --- | --- |
| **Export configuration** | Saves your configuration as a small, readable JSON file. Uploaded images are not in it |
| **Backup archive** | Packs the configuration *and* all your images into one ZIP file. This is the right one for a backup or for moving to another computer |
| **Earlier states** | This is your way back after a wrong click. DECK//SWITCH keeps a copy before it overwrites anything, at most one per hour. After 24 hours only the last one of each day stays, and after 7 days that one is deleted too. There are never more than thirty copies |

You only want to share a single profile? Click **Export** next to it in the
profile manager. The images it uses go into the file as well. **Import profile**
*adds* it on the other side. Nothing is overwritten, and if the name is already
taken, it gets a number.

Two things are not part of any backup:

- **Sounds from the soundboard.** The files stay where you put them, and
  DECK//SWITCH only remembers the path. Back them up together with your other
  files.
- **Plugins you installed later.** Get them from the store again after restoring.
