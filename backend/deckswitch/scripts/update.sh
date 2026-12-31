#!/usr/bin/env bash
#
# Installs a new version while the backend is running. Started by
# services/update.py as a unit of its own: installing restarts the backend,
# and everything that belongs to its service would be stopped along with it.
#
# The caller copies this file and get.sh out of the program folder first,
# because the update replaces that folder. Everything comes in through the
# environment:
#
#   UPDATE_KIND      folder (installed by get.sh), arch or deb (package)
#   UPDATE_FROM      version that is running
#   UPDATE_TO        version to install
#   UPDATE_DIR       working folder, holds state.json and the copies
#   UPDATE_TARGET    program folder, folder only
#   UPDATE_PACKAGE   package file, arch and deb only
#   UPDATE_URL       address of the running backend
#   UPDATE_SERVICE   1 if the backend runs as the systemd user service
#   UPDATE_ENABLED   1 if that service starts at login

set -uo pipefail

#: What get.sh replaces, see CODE_DIRS there.
CODE_DIRS=(backend docs gui packaging scripts)
SERVICE=deckswitch.service

# Only fixed words and version numbers end up in here, nothing to escape.
state() {
    printf '{"phase": "%s", "from": "%s", "to": "%s", "pid": %s, "error": "%s"}\n' \
        "$1" "$UPDATE_FROM" "$UPDATE_TO" "$$" "${2:-}" > "${UPDATE_DIR}/state.json.new"
    mv -f "${UPDATE_DIR}/state.json.new" "${UPDATE_DIR}/state.json"
}

installed_version() {
    sed -n 's/^__version__ = "\(.*\)"$/\1/p' "${UPDATE_TARGET}/backend/deckswitch/__init__.py" 2>/dev/null
}

# Ein laufender Dienst heißt noch nicht, dass die neue Fassung arbeitet.
# Gefragt wird deshalb sie selbst.
answers() {
    local tries
    for ((tries = 0; tries < ${UPDATE_WAIT:-60}; tries++)); do
        if curl -fs --max-time 2 "${UPDATE_URL}/api/update" 2>/dev/null |
           grep -qF "\"current\":\"${UPDATE_TO}\""; then
            return 0
        fi
        sleep 1
    done
    return 1
}

rollback() {
    echo "restoring version ${UPDATE_FROM}"
    local dir
    for dir in "${CODE_DIRS[@]}"; do
        [ -d "${UPDATE_DIR}/previous/${dir}" ] || continue
        rm -rf "${UPDATE_TARGET:?}/${dir}"
        cp -a "${UPDATE_DIR}/previous/${dir}" "${UPDATE_TARGET}/${dir}" || return 1
    done
    [ "$UPDATE_SERVICE" = 0 ] || systemctl --user restart "$SERVICE"
}

update_folder() {
    local dir options=()
    rm -rf "${UPDATE_DIR}/previous"
    mkdir -p "${UPDATE_DIR}/previous"
    for dir in "${CODE_DIRS[@]}"; do
        [ -d "${UPDATE_TARGET}/${dir}" ] || continue
        if ! cp -a "${UPDATE_TARGET}/${dir}" "${UPDATE_DIR}/previous/"; then
            state failed backup
            return
        fi
    done

    if [ "$UPDATE_SERVICE" = 0 ]; then
        options=(--no-start)
    elif [ "$UPDATE_ENABLED" = 0 ]; then
        options=(--no-autostart)
    fi

    local error=""
    if ! DECKSWITCH_INSTALL_DIR="$UPDATE_TARGET" DECKSWITCH_VERSION="$UPDATE_TO" \
         bash "${UPDATE_DIR}/get.sh" "${options[@]}"; then
        error=install
    elif [ "$UPDATE_SERVICE" = 1 ] && ! answers; then
        error=start
    fi

    if [ -z "$error" ]; then
        rm -rf "${UPDATE_DIR}/previous"
        state done
    elif [ "$(installed_version)" = "$UPDATE_FROM" ]; then
        # Abgebrochen, bevor etwas ersetzt wurde: Die alte Fassung läuft noch.
        rm -rf "${UPDATE_DIR}/previous"
        state failed "$error"
    elif rollback; then
        rm -rf "${UPDATE_DIR}/previous"
        state failed "$error"
    else
        # Die Kopie bleibt liegen, sie ist jetzt die einzige alte Fassung.
        state failed rollback
    fi
}

# $1 is the error to report, the rest installs the package.
update_package() {
    local error="$1"
    shift
    if ! pkexec "$@" "$UPDATE_PACKAGE"; then
        state failed "$error"
        return
    fi
    rm -f "$UPDATE_PACKAGE"
    if [ "$UPDATE_SERVICE" = 1 ]; then
        systemctl --user daemon-reload
        systemctl --user restart "$SERVICE"
        if ! answers; then
            state failed start_arch
            return
        fi
    fi
    state done
}

main() {
    echo "== ${UPDATE_FROM} -> ${UPDATE_TO} (${UPDATE_KIND}), $(date '+%F %T')"
    state running
    trap 'state failed interrupted; exit 1' TERM INT HUP
    # The program folder is about to be replaced, do not stand in it.
    cd "$UPDATE_DIR" || exit 1
    case "$UPDATE_KIND" in
        folder) update_folder ;;
        arch) update_package pacman pacman -U --noconfirm ;;
        # Wartet, falls gerade die automatischen Updates laufen.
        deb) update_package apt env DEBIAN_FRONTEND=noninteractive \
                 apt-get install -y -o DPkg::Lock::Timeout=120 ;;
        *) state failed install ;;
    esac
    cat "${UPDATE_DIR}/state.json"
}

main
exit
