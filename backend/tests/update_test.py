"""Prüft das Update der Anwendung: finden, anbieten, installieren, zurückrollen.

GitHub ist ein Server auf diesem Rechner. ``get.sh``, ``systemctl``, ``curl``
und ``pkexec`` sind Attrappen in einem eigenen PATH, damit die Suite nichts
installiert und den laufenden Dienst nicht anfasst.

    cd backend
    d=$(mktemp -d); env XDG_CONFIG_HOME=$d XDG_DATA_HOME=$d \\
        ../.venv/bin/python tests/update_test.py
"""
import _wache  # bricht ab, statt in die echte Config zu schreiben
_wache.sichere_umgebung()

import asyncio
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from deckswitch import __version__, paths, texte
from deckswitch.events import EVT_UPDATE, EventBus
from deckswitch.services import update

FAILS = []
ROOT = Path(__file__).resolve().parents[2]
WORK = Path(tempfile.mkdtemp())
NEW = "99.1.0"
PACKAGE = b"package bytes"


def check(name, condition, detail=""):
    print(f"  {'✔' if condition else '✘'} {name}" + (f"  ({detail})" if detail else ""))
    if not condition:
        FAILS.append(name)


def refused(action):
    try:
        action()
    except update.UpdateError as exc:
        return getattr(exc.args[0], "code", str(exc))
    return ""


class GitHub(BaseHTTPRequestHandler):
    answer = {}

    def do_GET(self):  # noqa: N802
        body = PACKAGE if self.path == "/package" else json.dumps(self.answer).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args):
        pass


def release(version, *names, digest="sha256:" + hashlib.sha256(PACKAGE).hexdigest(), base=""):
    return {
        "tag_name": f"v{version}", "body": "## New\n\n- Something", "html_url": "https://example.org",
        "published_at": "2026-12-08T18:29:08Z",
        "assets": [{"name": n, "browser_download_url": f"{base}/package", "digest": digest,
                    "state": "uploaded"} for n in names],
    }


FOLDER_ASSET = f"deckswitch-{NEW}-x86_64-linux.tar.gz"
ARCH_ASSET = f"deckswitch-{NEW}-1-x86_64.pkg.tar.zst"
DEB_ASSET = f"deckswitch_{NEW}_amd64.deb"


def test_offer(base):
    print("\n== Finding and offering ==")
    service = update.UpdateService(EventBus(), lambda: True, directory=WORK / "offer")
    kind = ["folder"]
    update.install_kind = lambda: kind[0]

    def search(answer):
        GitHub.answer = answer
        return asyncio.run(service.check())

    status = search(release(NEW, FOLDER_ASSET))
    check("a newer release is offered", (status["available"] or {}).get("version") == NEW)
    check("with its notes", "Something" in status["available"]["notes"])
    check("no installation so far", status["job"] is None)
    check("notification once", service.claim_notification() == NEW
          and service.claim_notification() is None)

    check("the running version is not offered",
          search(release(__version__, FOLDER_ASSET))["available"] is None)
    check("an older version is not offered",
          search(release("0.9.9", FOLDER_ASSET))["available"] is None)
    check("not before the finished files are there",
          search(release(NEW, ARCH_ASSET))["available"] is None)
    kind[0] = "arch"
    check("the package is enough on Arch",
          search(release(NEW, ARCH_ASSET))["available"] is not None)
    check("a wrong checksum is refused", refused(lambda: (
        search(release(NEW, ARCH_ASSET, digest="sha256:" + "0" * 64, base=base)),
        service.install(NEW))) == "update.checksum_wrong")
    check("a missing checksum is refused", refused(lambda: (
        search(release(NEW, ARCH_ASSET, digest="", base=base)),
        service.install(NEW))) == "update.no_checksum")
    check("neither leaves a package behind", not list((WORK / "offer").glob("*.zst*")))
    kind[0] = "deb"
    check("Debian takes the .deb and nothing else",
          search(release(NEW, DEB_ASSET))["available"] is not None
          and search(release(NEW, FOLDER_ASSET, ARCH_ASSET))["available"] is None)
    kind[0] = "checkout"
    status = search(release(NEW, FOLDER_ASSET))
    check("a checkout is told, but not offered an installation",
          status["available"] is not None and not status["installable"])
    check("and refuses one", refused(lambda: service.install(NEW)) == "update.not_installable")
    kind[0] = "folder"
    search(release(NEW, FOLDER_ASSET))
    check("only the offered version installs",
          refused(lambda: service.install("99.2.0")) == "update.not_offered")
    for tag in ("latest", "1.0.0; rm -rf ~", "../../x", ""):
        check(f"unusable tag {tag!r} is refused",
              refused(lambda: search(release(tag, FOLDER_ASSET))) == "update.release_unreadable")
    check("so is an answer that is no release",
          refused(lambda: search([])) == "update.release_unreadable")


def test_job():
    print("\n== State of an installation ==")
    service = update.UpdateService(EventBus(), lambda: True, directory=WORK / "job")
    service.dir.mkdir()

    def job(**state):
        service.state_file.write_text(json.dumps({"from": "1.0.0", "to": NEW, **state}))
        return service.job()

    check("running", job(phase="running", pid=os.getpid())["phase"] == "running")
    ended = subprocess.Popen(["true"])
    ended.wait()
    check("a dead installer counts as failed", job(phase="running", pid=ended.pid)["phase"] == "failed")
    check("just started, no pid yet", job(phase="running", pid=0)["phase"] == "running")
    service.release = {**release(NEW), "version": NEW, "notes": "", "url": "", "assets": [
        {"name": FOLDER_ASSET, "url": "", "digest": ""}]}
    service.kind = "folder"
    check("no second one meanwhile", refused(lambda: service.install(NEW)) == "update.already_running")
    service.dismiss()
    check("a running one cannot be dismissed", service.state_file.exists())
    check("done, but still the old backend", job(phase="done")["restart_needed"])
    service.dismiss()
    check("dismissed", service.job() is None)
    service.state_file.write_text("{broken")
    check("a broken file counts as none", service.job() is None)

    script = paths.UPDATE_SCRIPT.read_text()
    errors = set(re.findall(r"state failed (\w+)", script)) | set(re.findall(r"error=(\w+)", script))
    missing = sorted(errors - set(update.ERROR_TEXTS))
    check("every error of the script has a text", len(errors) > 4 and not missing, str(missing))
    get = (ROOT / "scripts/get.sh").read_text()
    dirs = re.compile(r"^CODE_DIRS=\((.+)\)$", re.M)
    check("the script saves what get.sh replaces", dirs.search(script)[1] == dirs.search(get)[1])


def stub(folder, name, text):
    path = folder / name
    path.write_text("#!/usr/bin/env bash\n" + text)
    path.chmod(0o755)


def install(name, *, get="", answers=True, kind="folder", pkexec="exit 0", service="1", enabled="1"):
    """Lässt das echte ``update.sh`` gegen eine Attrappe der Installation laufen."""
    base = WORK / name
    target, work, bin_ = base / "app", base / "update", base / "bin"
    for folder in (*(target / d for d in ("backend/deckswitch", "gui", "scripts", ".venv")), work, bin_):
        folder.mkdir(parents=True)
    init = target / "backend/deckswitch/__init__.py"
    init.write_text('__version__ = "1.0.0"\n')
    (target / "gui/old").write_text("old")
    (target / ".venv/kept").write_text("kept")
    calls = base / "calls"
    calls.write_text("")
    stub(bin_, "systemctl", f'echo "systemctl $*" >> "{calls}"\n')
    stub(bin_, "pkexec", f'echo "pkexec $*" >> "{calls}"\n{pkexec}\n')
    stub(bin_, "curl", f'echo \'{{"current":"{NEW if answers else "1.0.0"}","kind":"folder"}}\'\n')
    (work / "get.sh").write_text(
        f'echo "get $* $DECKSWITCH_VERSION" >> "{calls}"\ncd "$DECKSWITCH_INSTALL_DIR"\n{get}\n')
    package = work / "package.zst"
    package.write_bytes(PACKAGE)
    subprocess.run(["bash", str(paths.UPDATE_SCRIPT)], check=False, capture_output=True, timeout=30, env={
        **os.environ, "PATH": f"{bin_}:{os.environ['PATH']}",
        "UPDATE_KIND": kind, "UPDATE_FROM": "1.0.0", "UPDATE_TO": NEW, "UPDATE_DIR": str(work),
        "UPDATE_TARGET": str(target), "UPDATE_PACKAGE": str(package), "UPDATE_URL": "http://x",
        "UPDATE_SERVICE": service, "UPDATE_ENABLED": enabled, "UPDATE_WAIT": "1",
    })
    state = json.loads((work / "state.json").read_text())
    return state, target, work, calls.read_text()


REPLACE = f"""rm -rf backend gui
mkdir -p backend/deckswitch gui; echo '__version__ = "{NEW}"' > backend/deckswitch/__init__.py"""


def version_in(target):
    return re.search(r'"(.+)"', (target / "backend/deckswitch/__init__.py").read_text())[1]


def test_script():
    print("\n== Installing into a folder ==")
    state, target, work, calls = install("good", get=REPLACE)
    check("done", state["phase"] == "done", str(state))
    check("the new version is there", version_in(target) == NEW)
    check("get.sh was asked for exactly this version", f"get  {NEW}" in calls, calls.strip())
    check("the copy of the old one is gone", not (work / "previous").exists())

    state, target, _, calls = install("no_autostart", get=REPLACE, enabled="0")
    check("a switched off autostart stays off", "get --no-autostart" in calls)
    state, target, _, calls = install("no_service", get=REPLACE, service="0")
    check("without a service nothing is started", state["phase"] == "done"
          and "get --no-start" in calls and "systemctl" not in calls)

    state, target, _, calls = install("offline", get="exit 1")
    check("failed before anything was replaced", (state["phase"], state["error"]) == ("failed", "install"))
    check("the running backend is left alone", "systemctl" not in calls and version_in(target) == "1.0.0")

    state, target, work, calls = install("half", get="rm -rf backend gui; exit 1")
    check("failed halfway", (state["phase"], state["error"]) == ("failed", "install"))
    check("the old version is back", version_in(target) == "1.0.0" and (target / "gui/old").exists())
    check("and started again", "restart deckswitch.service" in calls)
    check("the virtualenv was not touched", (target / ".venv/kept").exists())

    state, target, _, calls = install("dead", get=REPLACE, answers=False)
    check("a new version that does not answer is undone",
          state["error"] == "start" and version_in(target) == "1.0.0"
          and "restart deckswitch.service" in calls, str(state))

    print("\n== Installing the Arch package ==")
    state, _, work, calls = install("arch", kind="arch")
    check("done", state["phase"] == "done", str(state))
    check("through pacman", "pkexec pacman -U --noconfirm" in calls)
    check("the service was restarted", "restart deckswitch.service" in calls)
    check("the package file is gone", not (work / "package.zst").exists())
    state, _, _, calls = install("arch_cancelled", kind="arch", pkexec="exit 126")
    check("a cancelled password prompt changes nothing",
          state["error"] == "pacman" and "systemctl" not in calls)

    print("\n== Installing the Debian package ==")
    state, _, work, calls = install("deb", kind="deb")
    check("done", state["phase"] == "done", str(state))
    check("through apt", "apt-get install -y" in calls and str(work / "package.zst") in calls, calls.strip())
    check("the service was restarted", "restart deckswitch.service" in calls)
    state, _, _, calls = install("deb_cancelled", kind="deb", pkexec="exit 126")
    check("a cancelled password prompt changes nothing",
          state["error"] == "apt" and "systemctl" not in calls)


async def test_event():
    print("\n== Telling the window ==")
    bus = EventBus()
    bus.bind_loop(asyncio.get_running_loop())
    service = update.UpdateService(bus, lambda: True, directory=WORK / "event")
    GitHub.answer = release(NEW, FOLDER_ASSET)
    async with bus.subscribe() as queue:
        await service.check()
        event = await asyncio.wait_for(queue.get(), 2)
    check("the search reports its result", event.type == EVT_UPDATE
          and event.data["available"]["version"] == NEW)


def main():
    server = HTTPServer(("127.0.0.1", 0), GitHub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    update.RELEASE_URL = f"{base}/latest"
    texte.verbinde_sprache(lambda: "en")

    print("\n== Origin ==")
    check("this checkout is recognised as one",
          not (ROOT / ".git").exists() or update.install_kind() == "checkout")
    real_root = paths.REPO_ROOT
    app = WORK / "installed"
    for folder in ("scripts", ".venv"):
        (app / folder).mkdir(parents=True)
    paths.REPO_ROOT = app
    check("a folder without get.sh cannot update", update.install_kind() == "other")
    (app / "scripts/get.sh").write_text("")
    check("the folder of the installer can", update.install_kind() == "folder")
    paths.REPO_ROOT = real_root

    test_offer(base)
    test_job()
    test_script()
    asyncio.run(test_event())
    server.shutdown()

    print()
    if FAILS:
        print(f"{len(FAILS)} failed: " + ", ".join(FAILS))
        sys.exit(1)
    print("All good")


if __name__ == "__main__":
    main()
