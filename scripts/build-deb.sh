#!/usr/bin/env bash
#
# Builds the package for Debian and Ubuntu, one file for every release from
# Debian 12 and Ubuntu 22.04 on:
#
#   scripts/build-deb.sh <finished files> <output folder>
#
# The first folder holds what build-release-files.sh made: deckswitch, dist/
# and wheels/. The package carries its own Python with everything installed
# into it, so it depends on system libraries only and loads nothing later.

set -euo pipefail

FILES=$(cd "$1" && pwd)
OUT=$(mkdir -p "$2" && cd "$2" && pwd)
REPO=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
VERSION=$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' "${REPO}/backend/deckswitch/__init__.py")
#: The wheels in there fit one Python only.
PYTHON_VERSION="3.13"
PACKAGE="deckswitch_${VERSION}_amd64.deb"

WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
ROOT="${WORK}/root"
LIB="${ROOT}/usr/lib/deckswitch"
SHARE="${ROOT}/usr/share/deckswitch"
DOC="${ROOT}/usr/share/doc/deckswitch"
mkdir -p "$LIB" "$SHARE" "$DOC"

# ---------------------------------------------------------------- Python

uv python install --quiet --install-dir "${WORK}/python" --no-bin "$PYTHON_VERSION"
cp -a "$(find "${WORK}/python" -mindepth 1 -maxdepth 1 -type d -name 'cpython-*' | head -1)" "${LIB}/python"
PYTHON="${LIB}/python/bin/python3"
SITE="${LIB}/python/lib/python${PYTHON_VERSION}/site-packages"

# Ohne Umweg über den Checkout: setuptools legte dort sonst build/ ab, und beim
# nächsten Mal käme gelöschter Code daraus wieder mit.
cp -a "${REPO}/backend" "${WORK}/backend"
rm -rf "${WORK}/backend/build" "${WORK}/backend"/*.egg-info
uv pip install --quiet --python "$PYTHON" --break-system-packages --no-deps "${FILES}/wheels"/*.whl
uv pip install --quiet --python "$PYTHON" --break-system-packages "${WORK}/backend"

# Was zur Laufzeit niemand braucht.
(cd "${LIB}/python" && rm -rf include share "lib/pkgconfig" lib/tcl* lib/tk* lib/itcl* lib/thread* lib/libtcl* lib/libtk* \
    "lib/python${PYTHON_VERSION}"/{test,idlelib,tkinter,turtledemo,ensurepip,config-*} \
    "lib/python${PYTHON_VERSION}"/lib-dynload/_tkinter* "${SITE}"/pip "${SITE}"/pip-*)
# In bin/ stehen Skripte mit dem Pfad dieses Ordners. Gebraucht werden nur der
# Interpreter und uv, das die Pakete der Plugins holt.
find "${LIB}/python/bin" -mindepth 1 ! -name 'python*' ! -name uv -delete
rm -f "${LIB}/python/bin"/python*-config
find "${LIB}/python" -name __pycache__ -type d -prune -exec rm -rf {} +
# Der Ordner gehört später root, zur Laufzeit ließe sich nichts mehr ablegen.
"$PYTHON" -m compileall -q -s "$ROOT" -p / "${LIB}/python/lib/python${PYTHON_VERSION}" || true

# ---------------------------------------------------------- Program files

install -m755 "${FILES}/deckswitch" "${LIB}/deckswitch"
cp -r "${REPO}/backend/plugins" "${SHARE}/plugins"
find "$SHARE" -name __pycache__ -type d -prune -exec rm -rf {} +
cp -r "${FILES}/dist" "${SHARE}/gui"
install -Dm644 -t "${SHARE}/overlay" "${REPO}"/packaging/overlay/*.qml

install -Dm755 "${REPO}/packaging/deb/deckswitch" "${ROOT}/usr/bin/deckswitch"
install -Dm755 "${REPO}/packaging/deckswitch-gui.sh" "${ROOT}/usr/bin/deckswitch-gui"
# Ein schlankes Debian hat kein python3, der Handler nimmt deshalb unseres.
sed '1s|.*|#!/usr/lib/deckswitch/python/bin/python3 -s|' "${REPO}/packaging/streamdeck-url-handler.py" \
    > "${ROOT}/usr/bin/deckswitch-url-handler"
chmod 755 "${ROOT}/usr/bin/deckswitch-url-handler"

# uaccess gibt die virtuelle Tastatur dem, der am Rechner sitzt. Die Gruppe
# input kann ein Paket niemandem geben, und sie dürfte mehr: mitlesen.
mkdir -p "${ROOT}/usr/lib/udev/rules.d"
# Die Kommentare dort beschreiben die Einrichtung von Hand und bleiben weg.
sed -e '/^#/d' -e '/^KERNEL=="uinput"/s/, OPTIONS/, TAG+="uaccess", OPTIONS/' "${REPO}/packaging/70-streamdeck.rules" \
    > "${ROOT}/usr/lib/udev/rules.d/70-streamdeck.rules"
grep -q '^KERNEL=="uinput".*uaccess' "${ROOT}/usr/lib/udev/rules.d/70-streamdeck.rules"
install -Dm644 "${REPO}/packaging/deckswitch-system.service" "${ROOT}/usr/lib/systemd/user/deckswitch.service"

mkdir -p "${ROOT}/usr/share/applications"
sed 's|__EXEC__|deckswitch-gui|' "${REPO}/packaging/deckswitch.desktop" \
    > "${ROOT}/usr/share/applications/deckswitch.desktop"
sed 's|__HANDLER__|/usr/bin/deckswitch-url-handler|' "${REPO}/packaging/streamdeck-url-handler.desktop" \
    > "${ROOT}/usr/share/applications/deckswitch-url-handler.desktop"
for size in 32 128; do
    install -Dm644 "${REPO}/gui/src-tauri/icons/${size}x${size}.png" \
        "${ROOT}/usr/share/icons/hicolor/${size}x${size}/apps/deckswitch.png"
done

install -m644 "${REPO}/LICENSE" "${DOC}/copyright"
install -m644 "${REPO}/README.md" "${REPO}/README.de.md" "$DOC"
cp -r "${REPO}/docs" "${DOC}/docs"

# --------------------------------------------------------------- Package

chmod -R u+rwX,go+rX,go-w "$ROOT"
mkdir "${ROOT}/DEBIAN"
sed -e "s/__VERSION__/${VERSION}/" -e "s/__SIZE__/$(du -sk "${ROOT}/usr" | cut -f1)/" \
    "${REPO}/packaging/deb/control.in" > "${ROOT}/DEBIAN/control"
install -m755 "${REPO}/packaging/deb/postinst" "${REPO}/packaging/deb/prerm" "${ROOT}/DEBIAN/"
(cd "$ROOT" && find usr -type f -print0 | sort -z | xargs -0 md5sum > DEBIAN/md5sums)

dpkg-deb --root-owner-group -Zxz --build "$ROOT" "${OUT}/${PACKAGE}" >/dev/null
(cd "$OUT" && sha256sum "$PACKAGE" > "${PACKAGE}.sha256")
echo "${OUT}/${PACKAGE}"
