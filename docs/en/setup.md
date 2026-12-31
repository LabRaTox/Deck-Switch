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

GNOME and Ubuntu have no `layer-shell`, so the virtual deck runs over XWayland
there. It still stays out of your task list and won't steal the focus while you
type.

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
application menu, the backend starts with it. If you want your deck to work right
after you log in, without opening the window, turn on **Start at login** in the
settings.

The window lets you know about new versions here too (see [Updates](#updates)).

Did you install `python-elgato-streamdeck` from the AUR for an older version?
DECK//SWITCH no longer needs it. If no other program uses it, you can remove it.

You can build the package yourself as well, of course:

```sh
git clone https://github.com/LabRaTox/Deck-Switch.git
cd Deck-Switch/packaging/aur
makepkg -si
```

## Debian and Ubuntu

For Debian 12 and 13 and Ubuntu 22.04, 24.04 and 25.04 (x86-64) there is a `.deb`
file, the same one for all five. Download it from the
[latest release](https://github.com/LabRaTox/Deck-Switch/releases/latest) and
install it from the folder it ended up in:

```sh
sudo apt install ./deckswitch_*_amd64.deb
```

Then start DECK//SWITCH from your application menu like any other program, the
backend starts along with it. If you want your deck to work right after you log
in, without opening the window, turn on **Start at login** in the settings.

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

You then reach the interface in your browser at <http://127.0.0.1:8770>. To open
it as its own window:

```sh
./scripts/start-gui.sh
```

## Device access (udev)

Normally there is nothing to do here, the installation has already taken care of
it. If your deck isn't found, though, this is worth a look.

By default Linux only lets root talk to the Stream Deck. A small udev rule
changes that. This is how you set it up by hand:

```sh
sudo install -m 644 packaging/70-streamdeck.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules
sudo udevadm trigger --subsystem-match=usb --subsystem-match=hidraw --subsystem-match=misc
```

Then unplug the Stream Deck once and plug it back in.

The same rule looks after `/dev/uinput`. The virtual keyboard behind **hotkey**
and **type text** runs through it. The installation sets up what is needed. If
one of the two actions still does nothing, this helps:

```sh
groups | grep -q input || sudo usermod -aG input "$USER"
```

It takes effect once you have logged out and back in. If it still doesn't work,
open the settings of a hotkey action. They tell you what is missing.

## When the window does not open

The window flashes up and is gone after half a second? The terminal says
`Gdk-Message: Error 71 (protocol error) dispatching to Wayland display`? Then
WebKitGTK and Wayland don't get along on your system. With NVIDIA under KDE this
happens every time.

Usually you will hardly notice. If the first attempt fails, the window starts
again right away, this time without the DMABUF renderer.
`packaging/deckswitch-gui.sh` takes care of that. In the packages the same script
is called `deckswitch-gui`, and in a checkout `scripts/start-gui.sh` calls it.

So that you don't have to sit through the failed attempt every time, the script
remembers what worked:

```
~/.cache/deckswitch/fensterstart
```

The note is valid as long as the session type, the NVIDIA driver and the WebKit
version stay the same. If one of them changes, with a driver update for example,
the script tries again. It doesn't notice updates of Mesa or of the AMD or Intel
driver. If the window acts up after one of those, just delete the file. It is
written again once the window has been open for at least 5 seconds.

You can also switch the renderer off yourself:

```sh
export WEBKIT_DISABLE_DMABUF_RENDERER=1
```

## In the application menu

The installation creates the menu entry for you. If it is missing in a checkout,
you can add it, or take it out again:

```sh
./scripts/install-desktop-entry.sh            # add it
./scripts/install-desktop-entry.sh --remove   # take it out again
```

Entry and icon go to `~/.local/share`, so you don't need sudo. The packages for
Arch, Debian and Ubuntu bring their own entry.

If the backend isn't running yet when you open DECK//SWITCH from the menu, it is
started along with it. The launcher first tries
`systemctl --user start deckswitch.service`. If that doesn't work, it starts the
backend directly, from the `.venv` of the checkout or as `/usr/bin/deckswitch`. In
that case it keeps running until you log out, even if you close the window.

You are better off with the service from the next section. It starts the backend
as soon as you log in and brings it back after a crash.

## Start at login

The easiest way is the **Start at login** switch in the settings. It sets up the
systemd service and turns it on or off for you.

In a checkout you can use the terminal as well:

```sh
./scripts/install-service.sh               # set up, start now and at login
./scripts/install-service.sh --no-enable   # set up and start, but not at login
./scripts/install-service.sh --remove      # remove again
```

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
