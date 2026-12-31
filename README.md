# DECK//SWITCH

*[Deutsche Fassung](README.de.md)*

[![Discord](https://img.shields.io/badge/Discord-Community-5865F2?logo=discord&logoColor=white)](https://discord.gg/2ckNnCZ4wq)

![The DECK//SWITCH editor](docs/screenshots/editor.png)

DECK//SWITCH lets you use your **Elgato Stream Deck** on Linux. You assign keys and
dials by drag and drop, and whatever is still missing you get as a plugin from the
store right inside the app.

## Where it runs

On CachyOS, Arch Linux, Debian 12 and 13, Ubuntu 22.04, 24.04 and 25.04, Fedora 42
and 43, openSUSE Tumbleweed and Leap 15.6, and Bazzite, each on x86_64.

It is developed and tested on the device with a **Stream Deck +** on
[CachyOS](https://cachyos.org/) with KDE Plasma on Wayland. On the other
distributions we check the installation in containers. Other Stream Decks are
supported too, more about that under
[Decks](docs/en/decks.md#which-stream-decks-work).

Wayland or X11, both are fine. Two things depend on your desktop, though:

| Desktop | Virtual deck | Window control |
|---|---|---|
| KDE Plasma | yes | yes |
| Hyprland, Sway | yes | yes |
| GNOME | yes | no |
| XFCE, Cinnamon, MATE, i3 and others on X11 | yes | no |

The app doesn't offer actions that wouldn't work for you.

## What it can do

- **One key, three actions:** Press, double press and hold can each do something
  different.
- **Dials and touch strip:** Adjust the volume, skip through your music or swipe to
  the next page.
- **Pages and folders:** Add as many as you need and sort them by drag and drop.
- **Multi actions:** One key does several steps in a row, with pauses in between if you
  like.
- **Your look:** Icons, texts, colours, your own images and animated GIFs, plus
  screensavers and wallpapers.
- **Several decks:** Each has its own profile and its own brightness.
- **Virtual deck:** Bring a deck up on your screen with a shortcut, even without any
  device.
- **Network deck:** Your moderator presses keys for you in the browser, protected by a
  password. They can't change anything.

The app is available in English and German.

<p align="center">
  <img src="docs/screenshots/netzdeck-login.png" alt="Network deck login" width="300">
  <img src="docs/screenshots/netzdeck.png" alt="Network deck in the browser" width="300">
</p>

## Plugins

<p align="center">
  <img src="docs/screenshots/plugins.png" alt="Plugin overview with store cards" width="49%">
  <img src="docs/screenshots/store.png" alt="A plugin from the store" width="49%">
</p>

The essentials are already built in: audio, system, soundboard, multi actions and a
large set of icons. You'll find more in the store, which you open in the app under
**Plugins**. One click on **Install** is enough, and everything the plugin needs comes
along. When there is a new version later, you see that there too.

Would you like to build a plugin yourself? Here is how:
[Writing your own plugins](docs/en/plugin-development.md).

## Installation

**Best with one command.** This is the way we recommend, because it works on
every supported distribution:

```sh
curl -fsSL https://raw.githubusercontent.com/LabRaTox/Deck-Switch/main/scripts/get.sh | bash
```

It installs `uv` if you don't have it, along with the newest release. You are
asked for your password once, for system packages, the udev rule and the `input`
group. After that you'll find DECK//SWITCH in your application menu, and the
backend starts every time you log in. When there is a new version, the window
tells you and installs it with one click. Your settings stay.

Would you rather manage your programs with pacman or apt? There are ready-made
packages at the
[latest release](https://github.com/LabRaTox/Deck-Switch/releases/latest).

**Arch and CachyOS**:

```sh
sudo pacman -U ./deckswitch-*-x86_64.pkg.tar.zst
```

**Debian and Ubuntu**:

```sh
sudo apt install ./deckswitch_*_amd64.deb
```

**From the repository**, if you want to help with development:

```sh
git clone https://github.com/LabRaTox/Deck-Switch.git
cd Deck-Switch
./scripts/install.sh
```

Everything else is under [Installation and setup](docs/en/setup.md). If something
is stuck, the log often helps: `journalctl --user -u deckswitch -f`.

## More

- [Installation and setup](docs/en/setup.md): all the ways to install, updates, backups
  and help when something is stuck
- [Using DECK//SWITCH](docs/en/operation.md): assigning keys, pages, multi actions,
  dials and looks
- [Decks](docs/en/decks.md): profiles, several devices, virtual deck and network deck
- [Plugins](docs/en/plugins.md): what is included and how to get more
- [Writing your own plugins](docs/en/plugin-development.md)
- [Layout and development](docs/en/development.md): for everyone who wants to work on
  the code

Do you have a question or an idea, or want to show your layout? Come and join our
[Discord server](https://discord.gg/2ckNnCZ4wq). You can also report bugs and wishes on
[GitHub](https://github.com/LabRaTox/Deck-Switch/issues).

A big thank you goes to Dean Camera. The whole connection to the device builds on
[`python-elgato-streamdeck`](https://github.com/abcminiuser/python-elgato-streamdeck).

MIT, see [LICENSE](LICENSE). Not affiliated with Elgato or Corsair. "Stream
Deck" is a trademark of Corsair Memory, Inc.
