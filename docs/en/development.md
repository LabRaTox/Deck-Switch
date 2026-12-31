# Layout, development and limits

*[Deutsche Fassung](../de/development.md)* · Back to the
[overview](../../README.md).

Great that you want to have a look at the code! This page tells you where to find
things, how to start a development environment and what to watch out for. If you only
want to build a plugin, [Writing your own plugins](plugin-development.md) is all you
need. If you have questions, ask on our [Discord server](https://discord.gg/2ckNnCZ4wq).

## Project layout

```
backend/
  pyproject.toml         Python package and its dependencies
  deckswitch/            core: devices, runtime, rendering, HTTP/WebSocket
    __main__.py          entry point, starts runtime and local server together
    config.py            data model (decks → profiles → pages → assignments)
    runtime.py           shared things: config, plugins, services, discovery
    deck.py              one deck: page, key logic, drawing, screen saver
    device.py            HID handling, reconnecting
    page_state.py        remembers the last open page of each deck
    events.py            event bus between runtime, plugins and GUI
    paths.py             where configuration, data and bundled files live
    texte.py             texts for the interface in the chosen language
    locales/             the language files (de.json, en.json)
    server.py            REST + WebSocket for the window (127.0.0.1 only)
    api_docs.py          the descriptions for /api/docs
    netserver.py         network decks: second, tiny application for the LAN
    netauth.py           passwords, sessions, brake against guessing
    virtualdeck.py       deck without hardware, images go to memory
    mcp.py               interface for AI assistants (MCP)
    tray.py              tray icon (StatusNotifierItem)
    plugins/base.py      plugin API (the only file plugin authors need)
    plugins/loader.py    finds, loads and registers plugins
    plugins/installer.py installs and removes plugins
    plugins/abhaengigkeiten.py  what plugins bring along: Python and system packages
    services/            audio (PipeWire), level meter, icons, rendering,
                         backgrounds, touch strip wallpaper, screen saver,
                         autostart, app icon, input (uinput), media (MPRIS),
                         desktop (KDE), soundboard, overlay, global
                         shortcuts, automatic profile switching, program
                         list, session detection, portal, backup, plugin store,
                         notifications, updates of the application
    scripts/update.sh    installs a new version, runs as a unit of its own
    web/netdeck.html     the page a network guest gets in the browser
  plugins/               bundled plugins, ordinary ones technically
    audio/ system/ streamdeck/ multi/ sound/ iconset-tabler/
  tests/                 test suites (see below)
gui/                     Tauri + Vite/React
packaging/               udev rules, systemd units (checkout and package),
                         menu entry, window launcher (deckswitch-gui.sh),
                         URL handler
  aur/                   PKGBUILD for the Arch package
  deb/                   parts of the Debian package
  overlay/               the virtual deck as a QML overlay
scripts/                 installation, start, removal, release files (shell),
                         helpers for images and plugin archives (Python)
docs/                    this documentation
```

Not sure whether something is in `runtime.py` or `deck.py`? Everything several devices
share (config, plugins, services) is in the runtime. Everything that concerns a single
device (current page, pressed keys, screensaver, dial stack, running chains) is in the
deck.

## User data

| Path | Contents |
| --- | --- |
| `~/.config/deckswitch/config.json` | decks, profiles, assignments, settings |
| `~/.config/deckswitch/*-token.json` | sign-ins of plugins such as Discord, Twitch and YouTube (0600) |
| `~/.config/deckswitch/store-token` | sign-in for the plugin store (0600) |
| `~/.local/share/deckswitch/backups/` | earlier states of the configuration |
| `~/.local/share/deckswitch/uploads/` | your own icons and key backgrounds |
| `~/.local/share/deckswitch/wallpapers/` | touch strip wallpapers (800 × 100) |
| `~/.local/share/deckswitch/plugins/` | plugins installed afterwards |
| `~/.local/share/deckswitch/app/` | the application itself after the one-command install |
| `~/.local/share/deckswitch/update/` | state and log of the last update |
| `~/.local/share/deckswitch/deckswitch.log` | backend log |
| `~/.cache/deckswitch/fensterstart` | how the window starts on this system ([setup.md](setup.md#when-the-window-does-not-open)) |
| `~/.config/systemd/user/deckswitch.service` | service for start at login, only in a checkout or one-command install (the package brings its own) |

The plugin folders have running numbers (`0001`, `0002`, …), so that an archive can't
decide what a folder on the disk is called. Which plugin is inside is in its
`manifest.json`. In older installations the folders are still named after the plugin id,
and that keeps working.

Before writing, the previous state of the configuration goes into the backup folder, at
most once per hour. After 24 hours only the last state of each day is kept, and after 7
days that one is deleted too. There are never more than 30 states.

## Development

If DECK//SWITCH is already running, stop it first. Only one backend can use the port and
the Stream Deck:

```sh
systemctl --user stop deckswitch
./scripts/dev.sh     # backend + Vite with hot reload (GUI on :5173)
```

Ctrl+C stops it, `systemctl --user start deckswitch` starts the app again. The script
works with your real configuration.

This is the only way to get the interface in a browser, the regular backend doesn't
serve it. The script starts the backend with `--dev`, and only then may the Vite server
access it. Leave the switch out in everyday use. Otherwise anything running on port 5173
could read the whole interface, including the credentials in the plugin settings.

The HTTP interface is documented at <http://127.0.0.1:8770/api/docs>. If you add an
endpoint, put its description into `api_docs.py`.

Backend log: `~/.local/share/deckswitch/deckswitch.log`, or
`journalctl --user -u deckswitch -f` with the systemd service.

### Tests

The suites under `backend/tests/` create real decks, profiles and pages. Give each one a
fresh config directory, otherwise it sees the pages of the previous one:

```sh
cd backend
for f in tests/*_test.py; do
    d=$(mktemp -d)
    env XDG_CONFIG_HOME=$d XDG_DATA_HOME=$d ../.venv/bin/python "$f"
done
```

If you forget `XDG_CONFIG_HOME`, they abort by themselves and leave your real
configuration alone. `XDG_DATA_HOME` keeps backups, uploads and the log out of your real
data folder.

Some suites need something you may not have. They skip themselves in that case:

* Suites for store plugins load the plugin from `plugin-sources/` next to `backend/`.
  That folder is not part of the repository.
* `hotkey_test.py` needs a running Plasma session. The suite unregisters its shortcuts at
  the end.
* `store_test.py` starts a real plugin store and needs its source code next to this
  repository.

### GUI

Check the types with `npm run build`. A `tsc --noEmit` never reports an error in this
project, because `tsconfig.json` only points to other projects.

### Version

The version in `backend/deckswitch/__init__.py` is the one that counts. `pyproject.toml`
reads it from there, and Tauri takes the number from `Cargo.toml`. To raise it:

1. Change it in `backend/deckswitch/__init__.py`, `gui/src-tauri/Cargo.toml` and
   `gui/package.json`.
2. Run `backend/tests/version_test.py`. The suite checks that all three match.

For a release you also change:

* `pkgver` in `packaging/aur/PKGBUILD`
* the versioned download address in the Arch section of
  [setup.md](setup.md#arch-and-cachyos), in both languages
* the `sha256sums` in the PKGBUILD, once the tarball for the tag exists

`bundled-library.patch` next to the PKGBUILD is for 1.5.0 only. Delete it with the next
version, together with its call in `prepare()`.

Two things are counted separately: `CONFIG_VERSION` in `config.py`, which only goes up
when the configuration is migrated, and the versions of the plugins in their manifests.

### About the scripts

`get.sh`, `install.sh`, `fetch-release.sh`, `build-release-files.sh` and `build-deb.sh`
need `bash`, the other shell scripts run with any POSIX shell. You don't have to activate
the venv, the scripts call `.venv/bin/python` directly.

For images and plugin archives there are helpers in Python:

| Script | What it does |
| --- | --- |
| `make-icon.py` | the app icon |
| `make-plugin-icons.py` | icons of the bundled plugins, only one of them if you add a name |
| `make-plugin-screenshots.py` | images for the detail view of the plugins |
| `make-wallpapers.py` | eight ready-made wallpapers for the touch strip, straight into your picker |
| `package_plugins.py` | packs plugin sources into ZIP archives |

## On security

The server for the window only listens on `127.0.0.1`. That keeps out everyone on the
network. A web page you have open runs on your computer too, though. So there are more
checks:

* **Host:** Only requests to `127.0.0.1`, `localhost`, `::1` or the configured host are
  answered.
* **CORS** only allows a fixed list of origins.
* **Origin:** Requests that change something are rejected if they come from a foreign
  origin. CORS alone only stops a web page from reading the answer, the request itself
  still arrives.
* **WebSocket:** The origin is checked separately here, because CORS doesn't apply to it.

Requests without an `Origin`, for example from your own scripts, are allowed.

**Network decks** run in a small application of their own (`netserver.py`) on a separate
port. All it can do is sign in, show tiles and press keys. There are no endpoints for
changing anything. If you work on it, please keep it that way.

* The password is derived with PBKDF2-HMAC-SHA256 (210,000 rounds, its own salt) and never
  stored in plain text.
* After signing in, a token is valid for twelve hours and for exactly one deck. A new
  password disconnects everyone.
* After five failed attempts the address is locked for five minutes. Every failed attempt
  also costs half a second.
* Without a password a deck is not offered. If there is no active network deck, the port is
  closed.
* The connection is not encrypted.

**Plugins and imports:** A plugin from the store is only unpacked if the checksum from the
catalogue matches. Even so, a plugin is program code with the user's rights, and an
imported configuration can contain shell commands. That is why the app asks first. It
doesn't check the content.

## Known limits

* **Automatic profile switching only works under KDE Plasma.** A key with
  the *Switch profile* action works on every desktop. Following the
  foreground application needs a KWin script (`services/smartprofile.py`),
  because Wayland does not tell an ordinary application which window has the
  focus.
* **Push-to-talk does not mix with double press or hold** on the same key.
  Assigning both inevitably moves the trigger to the release.
* **Type text** only manages characters directly reachable on the active
  layout. Anything produced by dead keys is skipped.
* **Global shortcuts take your combination as given only under Plasma.**
  There they go through `kglobalaccel` (`services/shortcuts.py`). Elsewhere
  they go through `org.freedesktop.portal.GlobalShortcuts`
  (`services/portal.py`), if the desktop offers it. The desktop then shows a
  dialog, treats your combination as a suggestion and may assign a
  different one. The app shows the combination that really applies. When
  the list of overlay decks changes, the dialog comes again.
* **Check for new plugins** only loads plugins that are new, were removed or
  carry a new version number in the manifest. After changing a plugin's code
  without a new number, restart the backend.
* **systemd and PipeWire are taken as given.** `install.sh` knows Arch, Debian,
  Ubuntu, Fedora and openSUSE. On an image-based Fedora such as Bazzite it installs no
  packages and names the `rpm-ostree` command instead. Developed and tested on
  the device on CachyOS only, the other distributions are checked in
  containers.
* **DDC/CI depends on the monitor.** Brightness control needs a device that
  permits DDC/CI, and many have to be unlocked in the on-screen menu first.
  On top of that `ddcutil` is slow by nature, so the app keeps the value
  locally and only writes it debounced.
* **GPU readings with NVIDIA and AMD only.** They come from `nvidia-smi` or
  from the `amdgpu` driver through `/sys/class/drm`. With the NVIDIA driver
  loaded its card counts, otherwise the AMD card with the most memory. Intel
  graphics are not measured.

## Built on

| | |
| --- | --- |
| **Backend** | Python 3, [`streamdeck`](https://github.com/abcminiuser/python-elgato-streamdeck), FastAPI with uvicorn |
| **Rendering** | Pillow for key images, cairosvg for SVG icons |
| **GUI** | Tauri + Vite/React, using the system WebView |
| **Audio** | PipeWire via `wpctl`/`pactl`, level meter via `parec`, soundboard via `pw-play` |
| **Input** | virtual keyboard via `/dev/uinput` with `evdev`, layout via libxkbcommon (`xkbcommon`) |
| **Desktop** | D-Bus via `dbus-fast` for MPRIS, tray and KWin. Global shortcuts and screenshots via KDE, otherwise via `xdg-desktop-portal` |
| **Overlay** | `zwlr_layer_shell_v1` via layer-shell-qt, window hints on X11 and XWayland |
| **Installation** | [`uv`](https://github.com/astral-sh/uv) for the Python environment and the packages of plugins |
| **Icons** | [Tabler Icons](https://tabler.io/icons) (MIT), wired in as an ordinary icon set plugin |

## About the name

What you see everywhere is **DECK//SWITCH**, with the slashes in the accent colour. In file
names and in the code the project is called `deckswitch`:

| | |
| --- | --- |
| systemd service | `deckswitch.service` |
| configuration | `~/.config/deckswitch/` |
| data | `~/.local/share/deckswitch/` |
| Python package | `backend/deckswitch/` |
