# Changelog

## Unreleased

### New

- **System tiles measure AMD graphics cards**: usage, temperature and memory,
  read from the `amdgpu` driver. With the NVIDIA driver loaded the NVIDIA card
  counts as before
- The page of an installed plugin has a button to uninstall it, below the
  ratings
- 678 new Tabler icons, 75 redrawn (Tabler 3.65)
- The port for network decks is in the settings under *Decks*. If another program
  uses it, the editor says so

### Changed

- The interface description at `/api/docs` is in English, sorted by topic and has
  a text for every endpoint
- The interface opens in its own window only. `http://127.0.0.1:8770` no longer
  shows it in a browser. The network deck still works in the browser
- The packages for Arch, Debian and Ubuntu start DECK//SWITCH at login from the
  first time it is opened, like the one-line installation. The switch in the
  settings turns it off. Existing installations stay as they are
- The window uses the port from the configuration instead of always 8770

### Fixed

- The window follows when the brightness is changed by scrolling over the tray
  icon or with the *Brightness* action
- Downloads on a plugin's page count every version. The number was that of the
  latest version only and started at zero with each release. The list of your
  own plugins shows the total as well
- A disk tile on a network drive whose server is gone no longer freezes the deck
- Programs started from the deck keep running when DECK//SWITCH restarts
- Volume stops at 150 % for a chosen device and for single applications too.
  The application volume reaches all streams of a program and shows when it is
  muted
- Two sounds in one multi action play at the same time. A sound that cannot be
  played is reported
- Screensavers work on decks without a touch strip and use the real number of
  columns
- Switching profiles finds the right one when two have the same name
- The hotkey switch keeps its position when you change the page
- Media keys for different players no longer show each other's title
- A monitor that was off at startup is found later
- "All interfaces" no longer counts VPN and container traffic twice
- `~` works in the path of a program
- A changed system time zone applies without a restart

## 1.5.0 · 27 December 2026

### New

- **Package for Debian and Ubuntu**: one `.deb` for Debian 12 and 13 and Ubuntu
  22.04, 24.04 and 25.04. It brings its own Python, and the window updates it
  like the other installations
- **Arch package without the AUR**: from 1.5.0-2 on the library for the deck is
  part of the package, and nobody has to join the `input` group. The package
  also installs the right multipart library. With the first build of 1.5.0 the
  backend did not start on a system that did not already have it
- **Updates from within the app**: DECK//SWITCH looks for new releases on
  GitHub twice a day, shows what is new and installs it with one click,
  both for the one-line installation and for the Arch package. If the new
  version does not start, the one-line installation goes back to the old
  one. The search can be switched off in the settings. A git checkout is
  only told about new versions, never changed. This starts working with the
  release after this one: 1.5.0 itself is installed the usual way
- **Discover**: the plugin page opens with a start page. The newest plugin
  stands large on top, rows below show new, popular, recently updated and
  top rated ones with a picture each, and the categories are one click away.
  The search there covers every type at once
- **Undo and redo** in the editor with `Ctrl+Z` and `Ctrl+Shift+Z`, for
  assignments, pages and background images. A deleted page comes back with
  its sub pages and the keys that led there
- **Find a key** with `Ctrl+F`: searches labels, actions and settings on all
  pages and in all profiles and jumps to the key
- `Ctrl+C`, `Ctrl+X`, `Ctrl+V` and `Del` work on the selected tile
- Plugins can bring their own images for each language
  (`screenshots_i18n`). Plugins without them look the same as before
- Each deck remembers its open page across a restart, separately for every
  profile. If the page no longer exists, the deck starts on the first one

### Changed

- The way back from a plugin's page leads to the same spot in the list
- The settings have a menu on the left, a click scrolls to the section
- Libraries of the window updated

### Fixed

- The bar with plugin updates names the plugins in the chosen language
- Before the first device was connected, choosing another profile in the
  editor had no visible effect
- Plugin descriptions show their paragraphs instead of one block of text
- Without a systemd user session the settings now say why start at login
  cannot be switched, instead of leaving the switch out

## 1.4.5 · 8 December 2026

### New

- **Stream Deck Neo**: the info bar can be assigned in the editor and shows
  page and time by default. The two touch keys page back and forward and
  only light up when there is a page in that direction
- **AI assistants (MCP)**: keys and dials can be released for an AI
  assistant such as Claude, with a description of what they do. The
  assistant can list and trigger exactly those, nothing else. Reachable at
  `http://127.0.0.1:8770/mcp` or through `deckswitch --mcp-stdio`
- Importing a profile or restoring a backup lists plugins that are missing,
  too old or disabled, and installs fitting versions from the store with
  one click. Exported profiles now name the plugins they use
- Stream Deck Studio, Stream Deck + XL and the Mini Discord edition are
  recognised (python-elgato-streamdeck 0.10)

### Changed

- D-Bus now goes through dbus-fast instead of the unmaintained dbus-next,
  which no longer works with Python 3.15. Plugins that still import
  `dbus_next` keep working
- The dial row adapts to the number of dials instead of assuming four
- All libraries updated

### Fixed

- The Stream Deck Pedal no longer gets images sent to it

## 1.4.2 · 8 November 2026

### New

- **openSUSE**: the installer knows Tumbleweed and Leap 15.6, and plugins
  can name their packages for it (`suse`). Tested in fresh images of Arch,
  Debian 12 and 13, Ubuntu 22.04, 24.04 and 25.04, Fedora 42 and 43 and
  both openSUSE versions
- Where sudo is missing or does not work, the installer asks through doas
- Clicking the author on a plugin page filters the list to that author
- `min_app_version` in a manifest is checked on every install: a plugin
  that needs a newer DECK//SWITCH is refused with a message naming the
  version

### Changed

- About half the CPU load when idle, for the backend and for PipeWire:
  the default output and the device lists are no longer asked for on
  every tick
- Images that did not change are no longer sent to the device again
- The window reloads less: a plugin status refreshes only the keys of
  that plugin, a changed key no longer fetches the whole plugin list
- Error messages from rejected input are readable instead of
  "[object Object]", and failed actions without feedback now show up in
  the error bar
- The window starts in your language even before the backend answers
- Stopping the backend is limited to 15 s and cleans up every part on
  its own, so one stuck plugin no longer keeps the deck lit
- The network deck page follows the language setting

### Fixed

- **Network deck**: a key could stay pressed forever when the release got
  lost or arrived first. Keys are now released on logout, session end and
  after a few seconds without contact
- **Network deck**: failed logins counted per address only, a successful
  login to another deck reset them. They now count per address and deck,
  with a limit per deck on top. The minimum password length is also
  checked by the backend
- Recorded key combinations stored the US key position. On a German
  layout Ctrl+Z was saved as Ctrl+Y. Already saved combinations keep
  working
- "Switch output device" also moved loopback and filter streams such as
  EasyEffects, and could feed a virtual sink into itself
- Two plugin installs at the same time could delete one of the plugins
- A repeating multi-action kept running after its key was removed
- Press and release of a key could run in the wrong order
- Two devices with the same serial reset each other every few seconds
- A config.json in the wrong encoding, a manifest that cannot be read or a
  port out of range stopped the backend from starting
- Restoring a backup did not end network deck sessions after a password
  change
- DDC: brightness changes no longer start a second write while the first
  is running, and monitor names no longer shift when ddcutil lists an
  invalid display first
- GPU, temperature and disk values recover after a single failed reading
- Soundboard: volume 0 played at full volume, and the fallback players
  ignored volume and output
- "ß" in an overlay shortcut stopped the shortcuts of all following decks
- Ctrl++ could not be used as a key combination
- Moving a key onto a dial (and back) is checked against what the action
  supports
- **Installer**: `get.sh` only touches an empty folder or an earlier
  installation, and stops while the files of a new release are not
  uploaded yet. `delete.sh` never removes the home folder
- **Installer**: service, menu entry and `streamdeck://` handler work with
  spaces, `&` and `%` in the path and follow `XDG_DATA_HOME` and
  `XDG_CONFIG_HOME`. A second run no longer asks for the password every
  time
- The Arch package depends on `python-websockets`, without it the window
  got no events

## 1.4.1 · 1 November 2026

### New

- The plugin list has a search field and can be sorted by name, by newest
  release or by best rating. The counts on the tabs and categories follow
  the search
- A Help menu next to the settings, with links to the GitHub repository and
  the Discord community and a new About page
- Plugins can bring what they need: `dependencies` in the manifest names
  Python packages and packages of the distribution, on Arch, Debian, Ubuntu
  and Fedora. They show on the plugin page and install along with the plugin.
  Python packages need no rights and land in a folder of the plugin's own,
  system packages ask for the password. What cannot be installed stops the
  installation and names the command to run. The package now depends on `uv`
  and `python-packaging`
- `scripts/delete.sh` removes the program in one go, `--all` also deletes
  settings, images and plugins after a question
- **Level meter** on *Volume* and *Set volume*, on keys and dials: shows what is
  coming out of the device, with a peak mark. It can be turned off per
  assignment, only measures while visible and lets the output go to sleep
- **One-line install and update** for systems without the Arch package:
  `scripts/get.sh`. It needs no Node, Rust or compiler, and asks for the
  password once
- **More distributions**: the installer now runs through on Arch, Debian 13,
  Ubuntu 22.04 and 24.04 and Fedora 43. `scripts/install.sh` replaces
  `scripts/setup.sh`, starts the backend and sets up the autostart itself
- Every release carries the finished window, the interface and the Python
  packages that have no wheels, built on an old Ubuntu so they run on current
  distributions too

### Changed

- The version moved from the bottom of the settings to the About page
- The virtual deck now runs on GNOME and on Ubuntu: where there is no layer
  shell it goes through XWayland, and it no longer needs LayerShellQt at all
  on X11. Where it still cannot run, the button to add one is greyed out and
  says why
- The overlay finds Qt where Debian, Ubuntu and Fedora put it, and hints about
  missing programs name the packages of all of them

## 1.4.0 · 24 October 2026

### New

- Everything the backend shows in the window follows the language setting:
  error messages, hints, reasons why a feature is missing. Error responses
  carry a code next to the text
- Plugins translate their texts through `self.t()` with their own
  `locales/de.json` and `locales/en.json`. Plugins that use it need
  DECK//SWITCH 1.4.0 or newer
- A thumbs down in the store asks for a short reason first. On your own
  plugin the rating shows only the numbers

### Changed

- Sliders and text fields save while you drag or type, but no more often
  than needed, and the last value always arrives
- Closing a program by pattern counts programs instead of processes, so
  Discord, Steam or VS Code with their many helper processes can be closed
- The API answers only for 127.0.0.1, localhost and ::1. Network decks are
  not affected

### Fixed

- A busy port for network decks no longer takes the whole backend down
- After switching a network deck off, a restart of the service shut the
  backend down without resetting the device
- Moving over from the old `streamdeck-app` folders works again
- A broken configuration is reported instead of being replaced silently
- Typing fast into a label no longer loses characters
- A broken sound file no longer restarts the player in an endless loop
- Plugin updates load all modules and texts of the new version
- Forgotten decks stop running in the background
- A screensaver that crashes no longer freezes the deck
- Input devices like EasyEffects or Bluetooth microphones are recognised as
  inputs, and the keyboard layout is detected correctly without KDE
- Store archives with more than one plugin or with a different plugin ID are
  refused
- The AUR package ships the page for network decks. It was missing from the
  package before, so network decks only worked from the source tree

## 1.3.5 — 11 October 2026

### New

- Virtual decks can close themselves after a click on a tile. The switch
  **Close deck after click** stands with the other overlay settings and
  takes effect on release, so holding a key keeps working
- The window brings the backend along. When it is not running, the launcher
  starts it through the systemd unit if there is one, otherwise directly,
  and waits for it briefly. Starting the app no longer ends at a note
  telling you to start the backend first
- Profile management picks programs from a dropdown of the installed ones.
  The list comes from the desktop entries of the Free Desktop standard,
  which every distribution fills the same way; names can still be entered
  by hand

### Changed

- Profile management is a split view: the names on the left, the details of
  the chosen one on the right, in a window of fixed height whose columns
  scroll when there is too much
- The deck switcher in the top bar groups by kind. One deck of a kind stays
  a single switch, several of a kind share a dropdown

### Fixed

- Links to the outside open in the browser again. Since the app has its own
  window, buttons like **Go to review**, the GitHub sign-in for the store or
  a plugin's source did nothing at all when clicked

## 1.3.0 — 8 September 2026

### New

- DECK//SWITCH has an entry in the application menu, with its icon. The
  setup script creates it; `install-desktop-entry.sh` adds or removes it
  on its own
- Backup archive: configuration *and* your uploaded images in one ZIP file,
  and a way back from it. The existing JSON export only ever held the
  configuration, so a key pointing at an uploaded icon came back empty
- Earlier states of the configuration are listed in the settings and can be
  restored — they were already being written to disk, but nothing led back
  to them
- A single profile can be exported and imported, together with the images
  used in it. It is always added on the other side, never replacing anything
- The tray icon opens the window instead of a browser tab, and a second
  start brings the existing window forward instead of opening another one
- The setup script now also offers the `input` group, registers the
  `streamdeck://` handler, builds the window and asks about autostart —
  everything the AUR package brings along

### Changed

- The key grid follows the window width. A Stream Deck XL needs 726 px and
  had only 564, so two of its eight columns were cut off; keys now shrink
  down to a readable size and the area scrolls below that
- The touchstrip is exactly as wide as the key grid above it and shrinks
  along with it, instead of standing at a fixed 532 px
- The window starts at 1760×980 and cannot be pulled below 1400×760 — a
  Stream Deck+ with its dials needs that much before anything has to scroll
- Old states are cleaned up automatically: kept for a week, the last day
  hourly, older days once each
- The **default icon set** setting is gone. The built-in symbols — folder,
  back, menu — belong to the program and always come from Tabler now.
  Uploaded icon sets are for the keys and are picked per assignment
- The background editor lost its **kind** dropdown; the tiles cover every
  kind, including a new one for your own image, and the active one is marked

### Fixed

- The window no longer fails to open on Wayland with NVIDIA. The first
  attempt is measured, and if it dies within seconds the window starts over
  with the DMABUF renderer off. The outcome is written down, so it happens
  only once per driver
- The AUR package installs the window through that same start script instead
  of calling the binary directly, and keeps the binary under `/usr/lib`
  where its file name still matches `StartupWMClass`
- Keys no longer draw a dark gap between the tile and its own coloured
  frame — the ring for hover, selection and drop no longer takes up space
- Empty keys drew two outlines at once

## 1.1.0 — 24 August 2026

### New

- Plugins are installed from the built-in store
- Store ratings: thumbs up or down, one vote per account
- Plugin cards show when a newer version is in the store, and can
  update all of them at once
- Profiles can be created, copied and switched. On KDE they follow the
  program in the foreground if you want them to
- Volume can be set to a fixed percentage

### Fixed

- On a fresh install the deck settings could not be changed while no
  device was plugged in
- Twitch and YouTube logins were lost after a restart
- Links in hint texts are clickable

## 1.0.0 — 19 August 2026

First release.

- Keys and dials, pages and folders, multi-actions
- Built-in plugins: audio, multimedia, soundboard, system, streamdeck
- Plugins to install: OBS, Spotify, Discord, weather, clock screensaver
- Screensavers, wallpapers, custom key images
- Virtual decks as an overlay, network decks
- Plugin store to browse, install and submit
- AUR package
