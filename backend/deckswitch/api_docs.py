"""English texts for the interface description at ``/api/docs``.

Swagger UI only exists in English, so the descriptions are English as well.
They live here instead of in the docstrings: those explain the code to people
who read it, this explains the interface to people who call it.

A new endpoint needs an entry in ``ENDPOINTS``. ``tests/api_docs_test.py``
reports a missing one.
"""
from __future__ import annotations

import re
from typing import Any

from fastapi import FastAPI

INTRO = """\
The interface the DECK//SWITCH window uses. It only answers on this computer.

* Many calls take an optional `deck`, the id from `GET /api/decks`. Without it they
  apply to the main deck.
* Error messages in `detail` are in the language set in the app. `code` stays the same
  in every language.
* The interface belongs to the app and can change with any version.
"""

#: Section → "METHOD path" → (title, description)
ENDPOINTS: dict[str, dict[str, tuple[str, str]]] = {
    "General": {
        "GET /api/state": ("Get everything the window needs at startup", "`plugins=false` leaves out the plugin list, which is most of the answer."),
        "GET /api/session": ("Get what this session can do", "Shows which features work on this desktop and why others don't."),
        "POST /api/session/refresh": ("Check the session again", "Needed after installing a missing program or joining the `input` group."),
        "GET /api/errors": ("List errors", "The errors the window shows at the top."),
        "DELETE /api/errors": ("Clear errors", ""),
        "GET /api/fonts": ("List installed fonts", "Font families for labels."),
        "GET /api/programs": ("List installed programs", "Taken from the menu entries. Used to pick programs for automatic profile switching."),
        "GET /api/input/status": ("Get the state of the virtual keyboard", "Tells whether the app can send key presses, and with which keyboard layout."),
        "GET /api/autostart": ("Get autostart", ""),
        "POST /api/autostart": ("Switch autostart on or off", "Send `{\"enabled\": true}` or `{\"enabled\": false}`."),
    },
    "Decks": {
        "GET /api/device": ("Get the connected device", ""),
        "GET /api/decks": ("List decks", "Hardware, virtual decks and network decks."),
        "PATCH /api/decks/{key}": ("Change a deck", "Name, order, profile and device settings. Only the fields you send are changed."),
        "DELETE /api/decks/{key}": ("Remove a deck", "Guests of a network deck are disconnected."),
        "POST /api/device/brightness": ("Set the brightness", "`value` from 0 to 100."),
        "POST /api/device/reconnect": ("Reconnect the device", "Closes the connection, the app then opens it again."),
        "POST /api/decks/{key}/input": ("Press a key or turn a dial", "Works like the same input on a real device."),
        "GET /api/decks/{key}/tiles": ("Get the tiles of a virtual deck", "`versions` counts the changes of each tile, so only new images have to be loaded."),
        "GET /api/decks/{key}/tile/{input_type}/{index}.png": ("Get the image of a tile", "For decks without hardware."),
    },
    "Virtual decks": {
        "POST /api/decks/virtual": ("Create a virtual deck", "It appears as an overlay on the screen."),
        "POST /api/decks/{key}/overlay": ("Show or hide the overlay", "Without `visible` it is toggled."),
        "POST /api/decks/{key}/overlay/position": ("Move the overlay", "Saves the position in screen coordinates."),
    },
    "Network decks": {
        "POST /api/decks/network": ("Create a network deck", "It is offered on the network once it has a password."),
        "POST /api/decks/{key}/password": ("Set or remove the password", "An empty password removes it and takes the deck off the network. Every change disconnects all guests."),
        "PUT /api/network/port": ("Change the port for network decks", "Applies to all network decks at once. If another program uses the port, the old one stays and the answer is 409."),
    },
    "Profiles": {
        "GET /api/profiles": ("List profiles", ""),
        "POST /api/profiles": ("Create a profile", "Empty or as a copy of an existing one. A copy gets new page ids."),
        "PATCH /api/profiles/{profile_id}": ("Change a profile", "Its name and the programs that switch to it."),
        "DELETE /api/profiles/{profile_id}": ("Delete a profile", "Decks using it move to another profile. The last profile can't be deleted."),
        "GET /api/profiles/automatik": ("Get the state of automatic switching", "Tells whether it is running and which window it saw last."),
        "GET /api/profiles/{profile_id}/export": ("Export a profile", "With its images."),
        "POST /api/profiles/import": ("Import a profile", "It is always added and never replaces an existing one."),
    },
    "Pages": {
        "GET /api/pages": ("List the pages of a deck", "Also names the page that is open."),
        "POST /api/pages": ("Create a page", "It goes to the end of its level."),
        "PATCH /api/pages/{page_id}": ("Change a page", "Name, parent page and touch strip wallpaper."),
        "DELETE /api/pages/{page_id}": ("Delete a page", "Subpages are deleted too. The start page can't be deleted."),
        "POST /api/pages/{page_id}/move": ("Move a page", "To another position or below another page."),
        "POST /api/pages/restore": ("Restore deleted pages", "They keep their old ids, so folder keys still find them."),
        "POST /api/navigate/{page_id}": ("Open a page on the deck", ""),
    },
    "Keys and dials": {
        "PUT /api/pages/{page_id}/slots/{input_type}/{index}": ("Assign a key or dial", "`input_type` is `key`, `dial` or `infobar`. An empty `slot` clears the assignment."),
        "DELETE /api/pages/{page_id}/slots/{input_type}/{index}": ("Clear a key or dial", ""),
        "POST /api/pages/{page_id}/slots/{input_type}/{index}/trigger": ("Trigger an assignment", "Runs the action, even without a device."),
        "POST /api/pages/{page_id}/slots/dial/{index}/cycle": ("Switch a dial stack to the next entry", "Like holding the dial."),
        "GET /api/preview/{page_id}/{input_type}/{index}.png": ("Get the preview of a key or dial", ""),
    },
    "Configuration and backup": {
        "GET /api/config": ("Get the configuration", ""),
        "PUT /api/config": ("Replace the whole configuration", "Overwrites everything, including changes made in the meantime. For single app settings use `PATCH /api/config/app`."),
        "PATCH /api/config/app": ("Change app settings", "Language and the search for updates. Only the fields you send are changed."),
        "GET /api/export": ("Export the configuration", "As JSON, without images."),
        "POST /api/import": ("Import a configuration", "Replaces the current one. With `merge_profiles=true` only the profiles are added, profiles with the same id are overwritten."),
        "GET /api/backup": ("Download a backup", "A ZIP with the configuration and your own images."),
        "POST /api/backup/restore": ("Restore a backup", "Replaces the current configuration. `missing_plugins` names plugins the backup needs."),
        "GET /api/backup/snapshots": ("List automatic backups", "The app creates them before it overwrites the configuration."),
        "POST /api/backup/snapshots/{name}/restore": ("Restore an automatic backup", ""),
    },
    "Images and icons": {
        "GET /api/icons/sets": ("List icon sets", ""),
        "GET /api/icons/sets/{set_id}": ("List the icons of a set", "`query` searches the names, `limit` caps the list."),
        "GET /api/icons/svg/{set_id}/{name}": ("Get an icon as SVG", ""),
        "GET /api/uploads": ("List your own images", "Without touch strip wallpapers, those are at `/api/wallpapers`."),
        "POST /api/uploads": ("Upload an image", "`kind=wallpaper` stores it as a touch strip wallpaper."),
        "GET /api/uploads/{filename}": ("Get one of your own images", ""),
        "GET /api/wallpapers": ("List touch strip wallpapers", "Your own images and wallpaper plugins."),
        "GET /api/wallpapers/preview": ("Preview a touch strip wallpaper", "Fit and opacity are parameters, so you can try them before saving."),
        "GET /api/screensavers": ("List screensavers", "Your own images and screensaver plugins."),
        "GET /api/screensavers/preview": ("Preview a screensaver", "With the gaps between the keys."),
        "POST /api/screensavers/test": ("Show the screensaver now", ""),
    },
    "Plugins": {
        "GET /api/plugins": ("List plugins", ""),
        "PUT /api/plugins/order": ("Set the order of the plugins", ""),
        "PUT /api/plugins/{plugin_id}/config": ("Save the settings of a plugin", "Replaces all settings of this plugin."),
        "POST /api/plugins/{plugin_id}/enabled": ("Switch a plugin on or off", ""),
        "POST /api/plugins/{plugin_id}/options/{source}": ("Get the choices for a field", "`context` holds the settings made so far, for lists that depend on another field."),
        "POST /api/plugins/{plugin_id}/command/{command}": ("Run a command of a plugin", "For example connecting. Waits up to 60 seconds."),
        "GET /api/plugins/{plugin_id}/icon": ("Get the icon of a plugin", ""),
        "GET /api/plugins/{plugin_id}/screenshot/{index}": ("Get a screenshot of a plugin", "In `language`, if the plugin has one for it."),
        "POST /api/plugins/reload": ("Check for new plugins", "Only loads plugins that are new, were removed or have another version."),
        "POST /api/plugins/reload-all": ("Reload all plugins", "Restarts every plugin, connections are lost."),
        "POST /api/plugins/install": ("Install a plugin from a ZIP file", ""),
        "POST /api/plugins/install-url": ("Install a plugin from an address", "If you send a checksum, it has to match."),
        "POST /api/plugins/install-request": ("Ask to install a plugin", "Used by `streamdeck://` links. Nothing is installed until someone confirms it in the window."),
        "GET /api/plugins/install-requests": ("List open installation requests", ""),
        "POST /api/plugins/install-requests/{request_id}": ("Confirm an installation request", "Downloads and installs the plugin."),
        "DELETE /api/plugins/install-requests/{request_id}": ("Dismiss an installation request", ""),
        "DELETE /api/plugins/{plugin_id}": ("Uninstall a plugin", "Its keys are cleared. Built-in plugins can't be uninstalled."),
    },
    "Store": {
        "GET /api/store/catalog": ("Search the store", "`q` searches, `kind` filters by plugin type."),
        "GET /api/store/popular": ("List popular plugins", ""),
        "GET /api/store/updates": ("List updates for installed plugins", ""),
        "GET /api/store/plugins/{slug}": ("Get a plugin from the store", ""),
        "GET /api/store/plugins/{slug}/{version}/icon": ("Get the icon of a store plugin", ""),
        "GET /api/store/plugins/{slug}/{version}/screenshot/{index}": ("Get a screenshot of a store plugin", ""),
        "POST /api/store/install": ("Install a plugin from the store", "Only if the checksum matches."),
        "GET /api/store/plugins/{slug}/rating": ("Get the rating of a plugin", "Including your own."),
        "PUT /api/store/plugins/{slug}/rating": ("Rate a plugin", "`value` is `1` or `-1`, `comment` is optional."),
        "DELETE /api/store/plugins/{slug}/rating": ("Remove your rating", ""),
        "GET /api/store/account": ("Get the account you are signed in with", ""),
        "POST /api/store/login": ("Start signing in", "Returns the code to enter on GitHub."),
        "POST /api/store/login/poll": ("Check whether signing in is finished", ""),
        "POST /api/store/logout": ("Sign out", ""),
        "GET /api/store/mine": ("List your submissions", ""),
        "DELETE /api/store/mine/{slug}/{version}": ("Delete or withdraw a submission", "A version that was already approved is withdrawn from the catalogue."),
        "GET /api/store/slugs/{slug}": ("Check whether a plugin id is free", ""),
        "POST /api/store/upload": ("Submit an installed plugin", ""),
        "POST /api/store/upload-archive": ("Submit a plugin as an archive", ""),
    },
    "Updates": {
        "GET /api/update": ("Get the state of app updates", ""),
        "POST /api/update/check": ("Look for a new version of the app", ""),
        "POST /api/update/install": ("Install an app update", "`version` has to be the version that was offered."),
        "POST /api/update/dismiss": ("Clear the result of the last update", ""),
    },
    "AI assistants": {
        "GET /api/mcp": ("Get the MCP address and the shared keys", ""),
        "POST /mcp": ("Send an MCP request", "JSON-RPC for AI assistants. They only see keys that were shared with them."),
    },
}


def describe(app: FastAPI) -> None:
    """Lets ``app`` describe itself with the texts from this file."""
    app.description = INTRO
    app.openapi_tags = [{"name": section} for section in ENDPOINTS]
    generate = app.openapi
    texts = {
        call: (section, title, text)
        for section, calls in ENDPOINTS.items()
        for call, (title, text) in calls.items()
    }

    def openapi() -> dict[str, Any]:
        if app.openapi_schema is not None:
            return app.openapi_schema
        schema = generate()
        for path, operations in schema["paths"].items():
            for method, operation in operations.items():
                call = f"{method.upper()} {path}"
                section, title, text = texts.get(call, ("General", call, ""))
                operation["tags"] = [section]
                operation["summary"] = title
                operation["operationId"] = re.sub(r"\W+", "_", call).strip("_").lower()
                operation.pop("description", None)
                if text:
                    operation["description"] = text
        # The models carry the docstrings of the code.
        for model in schema.get("components", {}).get("schemas", {}).values():
            model.pop("description", None)
        return schema

    app.openapi = openapi  # type: ignore[method-assign]
