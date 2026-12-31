"""Prüft das GitHub-Plugin gegen eine nachgebaute Schnittstelle.

Aufruf:

    cd backend
    d=$(mktemp -d); env XDG_CONFIG_HOME=$d XDG_DATA_HOME=$d \\
        ../.venv/bin/python tests/github_test.py
"""
import _wache  # bricht ab, statt in die echte Config zu schreiben
_wache.sichere_umgebung()

import asyncio
import json
import pathlib
import re
import sys
import tempfile
import threading
import time
from datetime import UTC, date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PLUGIN_DIR = pathlib.Path(__file__).resolve().parents[2] / "plugin-sources" / "github"
import _pluginlader  # noqa: E402
_pluginlader.ueberspringe_ohne(PLUGIN_DIR)

from deckswitch import texte  # noqa: E402
from deckswitch.config import Slot, default_config  # noqa: E402
from deckswitch.plugins.base import Manifest, Services, SlotContext  # noqa: E402
from deckswitch.services.icons import IconService  # noqa: E402
from deckswitch.services.render import RenderService  # noqa: E402

module = _pluginlader.lade(PLUGIN_DIR)
client = _pluginlader.nachbar(module, "client")
rules = _pluginlader.nachbar(module, "contributions")
source_module = _pluginlader.nachbar(module, "source")
drawing = _pluginlader.nachbar(module, "drawing")
language = ["de"]
texte.verbinde_sprache(lambda: language[0])

FAILS = []
TODAY = date.today()
DAY = timedelta(days=1)


def check(name, condition, detail=""):
    print(f"  {'✔' if condition else '✘'} {name}" + (f"  ({detail})" if detail != "" else ""))
    if not condition:
        FAILS.append(name)


class FakeGitHub:
    TOKEN = "ghp_test"

    def __init__(self):
        self.counts = {TODAY - DAY * i: 3 for i in range(1, 500)}
        self.login, self.requests, self.fault = "octo", [], None
        self.scopes = "read:user"
        self.inbox = {"pulls": 3, "reviews": 1, "issues": 0}
        self.stars, self.history_fails = 1247, False
        self.redirected, self.moved_to = 0, ""
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                fake.handle(self, "")

            def do_POST(self):
                fake.handle(self, json.loads(self.rfile.read(int(self.headers["Content-Length"])))["query"])

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def client(self, token=TOKEN):
        return client.Client(token, self.url)

    def handle(self, handler, query):
        self.requests.append(query or handler.path)
        status, headers, body = 200, {"X-OAuth-Scopes": self.scopes}, None
        if handler.path == "/elsewhere":
            self.redirected += 1
        if handler.headers.get("Authorization") != f"Bearer {self.TOKEN}":
            status, body = 401, {"message": "Bad credentials"}
        elif handler.path.startswith("/repos/octo/old/"):
            status = 301
            headers["Location"] = handler.path.replace("/repos/octo/old", f"{self.moved_to or self.url}/repositories/1")
        elif self.fault:
            status, extra, body = self.fault
            headers |= extra
        elif query:
            body = self.graphql(query)
        elif "/stargazers/history" in handler.path:
            if self.history_fails:
                status, body = 404, {}
            else:
                sunday = datetime.now(UTC).date()
                sunday -= DAY * ((sunday.weekday() + 1) % 7)
                body = []
                for week in range(int(handler.path.rsplit("=", 1)[1])):
                    start = sunday - DAY * 7 * week
                    stamp = int(datetime(start.year, start.month, start.day, tzinfo=UTC).timestamp())
                    days = [0 if start + DAY * i > datetime.now(UTC).date() else 2 for i in range(7)]
                    body.append({"week": stamp, "total": sum(days), "days": days})
        elif "/actions/runs" in handler.path:
            begun = (datetime.now(UTC) - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
            body = {"workflow_runs": [
                {"name": "CI", "run_number": 12 - i, "status": s, "conclusion": c, "created_at": begun,
                 "html_url": f"https://github.com/octo/rocket/actions/runs/{12 - i}"}
                for i, (s, c) in enumerate([("in_progress", None), ("completed", "failure"),
                                            ("completed", "success"), ("completed", "cancelled")])]}
        else:
            status, body = 404, {"message": "Not Found"}
        content = json.dumps(body).encode()
        handler.send_response(status)
        for key, value in headers.items():
            handler.send_header(key, value)
        handler.send_header("Content-Length", str(len(content)))
        handler.end_headers()
        handler.wfile.write(content)

    def graphql(self, query):
        if "search(" in query:
            return {"data": {k: {"issueCount": v} for k, v in self.inbox.items()}}
        if "repositories(" in query:
            return {"data": {"viewer": {"repositories": {"nodes": [
                {"nameWithOwner": "octo/rocket"}, {"nameWithOwner": "octo/small"}]}}}}
        if "repository(" in query:
            owner, name = re.search(r'owner: "([^"]+)", name: "([^"]+)"', query).groups()
            if name == "gone":
                return {"data": {"repository": None}, "errors": [{"type": "NOT_FOUND", "message": "x"}]}
            return {"data": {"repository": {
                "nameWithOwner": f"{owner}/{name}", "stargazerCount": self.stars, "forkCount": 89,
                "issues": {"totalCount": 12}, "pullRequests": {"totalCount": 4},
                "latestRelease": None if name == "small" else {
                    "tagName": "v1.2.3", "publishedAt": "2026-01-05T10:00:00Z"}}}}
        viewer = {"login": self.login}
        if "contributionYears" in query:
            viewer["contributionsCollection"] = {
                "contributionYears": sorted({d.year for d in self.counts}, reverse=True)}
        for year in map(int, re.findall(r"y(\d+):", query)):
            first = date(year, 1, 1)
            days = [first + DAY * i for i in range((date(year + 1, 1, 1) - first).days)]
            viewer[f"y{year}"] = {"contributionCalendar": {"weeks": [{"contributionDays": [
                {"date": d.isoformat(), "contributionCount": self.counts.get(d, 0),
                 "contributionLevel": "SECOND_QUARTILE" if self.counts.get(d) else "NONE"} for d in days]}]}}
        return {"data": {"viewer": viewer}}


def test_rules():
    print("\n== Streaks and ranges ==")
    monday = date(2026, 11, 16)
    days = lambda *offsets: {monday + DAY * o: 1 for o in offsets}
    streak = rules.streak
    s = streak(days(0, 1, 2), monday + DAY * 3)
    check("a day that is not over does not end the streak", (s.current, s.done, s.due) == (3, False, True))
    check("a missed day does", streak(days(0, 1, 2), monday + DAY * 4).current == 0)
    s = streak(days(0, 1, 2, 4, 5), monday + DAY * 5)
    check("the record survives", (s.current, s.longest) == (2, 3))
    s = streak(days(0, 1, 3, 4), monday + DAY * 4, grace=1)
    check("a day off is bridged and not counted", s.current == 4)
    check("but only as many as allowed", streak(days(0, 2, 4), monday + DAY * 4, grace=1).current == 1)
    check("days off are renewed every week",
          streak(days(0, 1, 2, 3, 4, 5, 7, 9), monday + DAY * 9, grace=1).current == 8)
    s = streak(days(4, 7), monday + DAY * 7, "weekdays")
    check("weekends are skipped when counting weekdays", s.current == 2)
    check("and nothing is due on them", not streak(days(4), monday + DAY * 5, "weekdays").due)
    s = streak(days(1, 9, 15), monday + DAY * 20, "weekly")
    check("weeks in a row", (s.current, s.done) == (3, True))
    check("a week is due on its last day", streak(days(1), monday + DAY * 13, "weekly").due
          and not streak(days(1), monday + DAY * 12, "weekly").due)
    check("no contributions at all", streak({}, monday).current == 0)
    check("days in the future do not count", streak(days(0, 1), monday).current == 1)
    check("the week can start on Sunday", rules.week_start(monday, 6) == monday - DAY
          and rules.week_start(monday, 0) == monday)
    check("eight weeks end with the current one", rules.span("8w", monday, 0) == (
        monday - DAY * 49, monday + DAY * 6))
    check("a month in December", rules.span("month", date(2026, 12, 5), 0) == (
        date(2026, 12, 1), date(2026, 12, 31)))
    check("milestones", [rules.milestone(n) for n in (0, 10, 99, 1247, 99_999)]
          == [10, 25, 100, 2500, 100_000])
    check("flame stages", [drawing.tier(n) for n in (0, 1, 6, 7, 364, 365)] == [-1, 0, 1, 2, 6, 7])


def error_kind(action):
    try:
        action()
    except client.GitHubError as exc:
        return exc.kind
    return ""


def test_client():
    print("\n== Client ==")
    fake = FakeGitHub()
    c = fake.client()
    overview = c.overview(TODAY.year)
    check("login and years", overview.login == "octo" and TODAY.year in overview.years)
    check("scopes are read", c.scopes == {"read:user"})
    check("several years go in small portions", len(c.years(list(range(2015, 2022)))) == 7
          and len(fake.requests) == 4)
    repo = c.repo("octo/rocket")
    check("repository", (repo.stars, repo.forks, repo.issues, repo.pulls, repo.release)
          == (1247, 89, 12, 4, "v1.2.3"))
    check("history by day", repo.gained[datetime.now(UTC).date()] == 2)
    fake.history_fails = True
    check("without a history the stars remain", c.repo("octo/rocket").stars == 1247
          and not c.repo("octo/rocket").gained)
    check("runs", [r.state for r in c.runs("octo/rocket")] == ["running", "failed", "success", "other"])
    check("a missing repository", error_kind(lambda: c.repo("octo/gone")) == "not_found")
    check("no token", error_kind(lambda: fake.client("").inbox()) == "setup")
    check("a wrong token", error_kind(lambda: fake.client("nope").inbox()) == "login")
    before = len(fake.requests)
    check("a token with a line break is not sent", error_kind(
        lambda: fake.client("a\nX-Evil: 1").inbox()) == "login" and len(fake.requests) == before)
    for name, fault, kind in (
            ("server error", (502, {}, {}), "unreachable"),
            ("rate limit", (403, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "0"}, {}), "limit"),
            ("secondary rate limit", (429, {"Retry-After": "120"}, {}), "limit"),
            ("missing rights", (403, {}, {}), "failed"),
            ("limit inside an answer", (200, {}, {"errors": [{"type": "RATE_LIMITED"}]}), "limit"),
            ("an answer that is a list", (200, {}, []), "failed"),
            ("an empty answer", (200, {}, {"data": None}), "failed"),
            ("a redirect", (302, {"Location": f"{fake.url}/elsewhere"}, {}), "failed")):
        fake.fault = fault
        check(name, error_kind(c.inbox) == kind)
    check("a redirect is not followed with the token", fake.redirected == 0)
    fake.fault = None
    fake.history_fails = False
    check("a renamed repository still has its runs", len(c.runs("octo/old")) == 4)
    check("and its history", bool(c.repo("octo/old").gained))
    other = FakeGitHub()
    fake.moved_to = other.url
    check("the token never goes to another server",
          error_kind(lambda: c.runs("octo/old")) == "failed" and not other.requests)
    other.close()
    fake.close()
    check("nobody there", error_kind(c.inbox) == "unreachable")
    names = {"cli/cli": "cli/cli", " https://github.com/cli/cli.git ": "cli/cli",
             "github.com/a-b/c.d/issues": "a-b/c.d", "cli": "", "a/..": "", 'a/b"c': "", "a b/c": ""}
    check("repository names", all(client.repo_name(k) == v for k, v in names.items()))


def test_source():
    print("\n== Source ==")
    fake, now = FakeGitHub(), [0.0]
    folder = pathlib.Path(tempfile.mkdtemp())
    path = folder / "x" / "contributions.json"

    def make(token=FakeGitHub.TOKEN):
        return source_module.Source(fake.client(token), path, 900, clock=lambda: now[0])

    def run(s):
        names = s.due()
        for name in names:
            s.poll(name)
        return names

    s = make()
    told = []
    s.on_account = lambda: told.append((s.login, s.error("contributions")))
    check("nothing is asked that nobody shows", run(s) == [])
    s.want("contributions")
    run(s)
    check("everything is there", s.complete and s.days()[TODAY - DAY] == (3, 2))
    check("a new account is reported once", told == [("octo", "")], told)
    check("the file is private", path.stat().st_mode & 0o777 == 0o600)
    s.want("contributions")
    check("nothing before the interval is over", run(s) == [])
    now[0] = 901
    s.want("contributions")
    before = len(fake.requests)
    run(s)
    check("past years are read once a day", len(fake.requests) == before + 1)
    s.refresh()
    check("a second press right away asks nothing", run(s) == [])
    now[0] += 11
    s.refresh()
    check("a later one does", run(s) == ["contributions"])
    fake.fault = (502, {}, {})
    now[0] += 901
    s.want("contributions")
    run(s)
    check("an outage keeps the values", s.error("contributions") == "unreachable" and s.complete)
    now[0] += 31
    s.want("contributions")
    check("and is retried soon", run(s) == ["contributions"])
    fake.fault = (429, {"Retry-After": "600"}, {})
    now[0] += 100
    s.want("contributions")
    run(s)
    now[0] += 20
    s.refresh()
    check("a rate limit is respected even on a press", run(s) == [])
    fake.fault = None
    again = make()
    check("values survive a restart", again.complete and again.login == "octo")
    check("not without a token", not make("").ready)
    fake.login, fake.counts = "other", {TODAY: 1}
    again.want("contributions")
    run(again)
    check("another account replaces everything", again.login == "other" and set(again.years) == {TODAY.year})
    wrong = make("nope")
    wrong.want("inbox")
    run(wrong)
    now[0] += 99_999
    wrong.want("inbox")
    wrong.refresh()
    check("a rejected token is not repeated", run(wrong) == [])
    path.write_text('{"years": 3}')
    check("a broken file is no problem", not make().ready)
    fake.close()


class Runtime:
    def __init__(self):
        self.redraws, self.messages, self._loop = 0, [], None

    def request_redraw(self, ctx=None):
        self.redraws += 1

    def notify(self, level, message, **extra):
        self.messages.append(message)


def make_plugin(fake, token=FakeGitHub.TOKEN):
    manifest = Manifest.model_validate(json.loads((PLUGIN_DIR / "manifest.json").read_text("utf-8")))
    icons = IconService(None)
    services = Services(audio=None, icons=icons, render=RenderService(icons), runtime=Runtime(),
                        config=default_config(), plugin_dir=PLUGIN_DIR)
    plugin = module.GitHubPlugin(manifest, services)
    plugin.source = source_module.Source(fake.client(token))
    return plugin


SIZES = {"key": (120, 120), "dial": (200, 100), "infobar": (248, 58)}


def context(plugin, action, settings, kind="key", size=None, index=0, page="p", profile="x"):
    slot = Slot(plugin_id="github", action_id=action, settings=settings)
    return SlotContext(action_id=action, settings=settings, appearance=slot.appearance, input_type=kind,
                       index=index, page_id=page, profile_id=profile, size=size or SIZES[kind],
                       services=plugin.services, slot=slot)


CASES = [("graph", {"range": r}) for r in rules.RANGES] + [("graph", {"labels": False})] \
    + [("year", {}), ("goal", {}), ("goal", {"goal": 1, "period": "week"}), ("today", {})] \
    + [("streak", {"mode": m}) for m in ("daily", "weekdays", "weekly")] \
    + [("total", {"range": r}) for r in rules.TOTALS] \
    + [("inbox", {"which": w}) for w in module.INBOX_VIEWS] \
    + [("repository", {"repo": "octo/rocket", "show": v}) for v in module.REPO_VIEWS] \
    + [("repository", {"repo": "octo/small", "show": "release"}), ("repository", {}),
       ("repository", {"repo": "octo/gone"}), ("repository", {"repo": "nonsense"}),
       ("repositories", {}), ("repositories", {"repos": "octo/rocket, cli/cli"}),
       ("workflow", {}), ("workflow", {"repo": "octo/rocket"})]


def test_plugin():
    print("\n== Plugin ==")
    fake = FakeGitHub()
    p = make_plugin(fake)

    def update():
        for name in p.source.due():
            p.source.poll(name)

    def again():
        for topic in p.source._topics.values():
            topic.due = 0.0
        update()

    empty = [p.render(a, s, context(p, a, s)) for a, s in CASES]
    check("every tile draws before there is data", all(i.size == (120, 120) for i in empty))
    update()
    for action, settings in CASES:
        p.render(action, settings, context(p, action, settings))
    update()
    wrong = []
    for lang in ("de", "en"):
        language[0] = lang
        for action, settings in CASES:
            for size in ((120, 120), (200, 100), (248, 58), (72, 72), (120, 60), (40, 40), (60, 160)):
                ctx = context(p, action, settings, size=size)
                p.on_tick(action, settings, ctx)
                if p.render(action, settings, ctx).size != size:
                    wrong.append((action, settings, size))
    language[0] = "de"
    check("every tile draws in every size", not wrong, wrong or "")

    streak = lambda **s: p._fire("streak", s, context(p, "streak", s))
    check("a streak longer than a year", streak().value == "499" and streak().level == 7)
    p.now = lambda: datetime(TODAY.year, TODAY.month, TODAY.day, 19)
    check("the warning comes at the chosen hour", streak(warn="18").warn and not streak(warn="20").warn
          and not streak(warn="0").warn and streak(warn="18").unit == "noch offen")
    fake.counts[TODAY] = 4
    again()
    check("and ends with the first contribution", not streak(warn="18").warn and streak().value == "500")

    settings = {"goal": 5}
    ctx = context(p, "goal", settings)
    p.on_tick("goal", settings, ctx)
    fake.counts[TODAY] = 6
    again()
    p.on_tick("goal", settings, ctx)
    check("reaching the goal is celebrated", p._celebration(ctx) is not None and p._moving)
    p.render("goal", settings, ctx)
    ctx.scratch["celebrating"] -= 60
    p.on_tick("goal", settings, ctx)
    check("once", p._celebration(ctx) is None and not p._moving)
    fresh = context(p, "goal", settings)
    p.on_tick("goal", settings, fresh)
    check("a goal already reached is not", p._celebration(fresh) is None)

    settings = {"repo": "octo/rocket"}
    ctx = context(p, "repository", settings)
    p.on_tick("repository", settings, ctx)
    fake.stars += 1
    again()
    p.on_tick("repository", settings, ctx)
    check("a new star is celebrated", p._celebration(ctx) is not None)
    fake.stars = 10
    quiet = context(p, "repository", settings)
    p.on_tick("repository", settings, quiet)
    again()
    p.on_tick("repository", settings, quiet)
    check("a lost one is not", p._celebration(quiet) is None)
    fake.stars = 1247
    again()

    tile = lambda **s: p._repo_tile("repository", s, context(p, "repository", s))
    check("stars with today's gain", (tile().value, tile().detail) == ("1.247", "+2 heute"))
    check("seven days", tile(show="week").value == "+14" and len(tile(show="week").bars) == 7)
    check("thirty days", tile(show="month").detail == "2,0 am Tag")
    check("next milestone", tile(show="milestone").detail == "noch 1.253 bis 2.500")
    check("too many issues are highlighted", tile(show="issues", limit=10).state
          and not tile(show="issues", limit=12).state and not tile(show="issues").state)
    check("short numbers", [p.compact(n) for n in (9_999, 12_345, 20_000, 123_456, 999_700, 1_250_000)]
          == ["9.999", "12,3k", "20k", "123k", "1M", "1,2M"], p.compact(1_250_000))
    check("an unknown repository says so", p._problem("repository", {"repo": "octo/gone"}, context(
        p, "repository", {"repo": "octo/gone"})).detail == "nicht gefunden")
    check("and so does a typo", p._problem("repository", {"repo": "x"}, context(
        p, "repository", {"repo": "x"})).detail == "Name prüfen")

    ctx = context(p, "repositories", {}, "dial")
    p.on_dial_rotate("repositories", {}, 1, ctx)
    check("a dial turns to the next repository", p.view("repositories", {}, ctx) == "octo/small")
    ctx = context(p, "workflow", {}, "dial")
    p.on_dial_rotate("workflow", {}, 1, ctx)
    check("there is nothing newer than the newest run", p._run({}, ctx).number == 12)
    p.on_dial_rotate("workflow", {}, -1, ctx)
    check("turning back goes back in time", p._run({}, ctx).number == 11
          and p._run_tile({}, ctx).marked == 2)
    ctx = context(p, "graph", {"range": "month"})
    p.on_key_down("graph", {"range": "month"}, ctx)
    first = p.view("graph", {"range": "month"}, ctx)
    p.on_key_down("graph", {"range": "month"}, ctx)
    check("a key goes through the weeks", (first, p.view("graph", {"range": "month"}, ctx)) == ("4w", "8w"))

    opened = []
    real, module.subprocess.Popen = module.subprocess.Popen, lambda command, **k: opened.append(command[-1])
    try:
        for action, settings in (("inbox", {"which": "reviews"}), ("goal", {}), ("workflow", {}),
                                 ("repository", {"show": "issues"}), ("inbox", {"which": "all"})):
            p.on_key_down(action, settings, context(p, action, settings))
        p.on_touch("graph", {}, 5, 5, context(p, "graph", {}, "dial"))
    finally:
        module.subprocess.Popen = real
    check("the right pages open", opened == [
        "https://github.com/pulls?q=is%3Aopen+is%3Apr+review-requested%3A%40me+archived%3Afalse",
        "https://github.com/octo", "https://github.com/octo/rocket/actions/runs/12",
        "https://github.com/octo/rocket/issues", "https://github.com/pulls", "https://github.com/octo"],
        opened)

    profile_id, profile = next(iter(p.services.config.profiles.items()))
    page_id, page = next(iter(profile.pages.items()))
    for i in range(4):
        page.dials[i] = Slot(plugin_id="github", action_id="year", settings={})
    parts = [context(p, "year", {}, "dial", index=i, page=page_id, profile=profile_id) for i in range(4)]
    check("four dials form one year", p._group(parts[2]) == (0, 4))
    images = [p.render("year", {}, c) for c in parts]
    check("each one shows its own part", len({i.tobytes() for i in images}) == 4
          and all(i.size == (200, 100) for i in images))
    p.on_dial_rotate("year", {}, -1, parts[3])
    check("turning one changes all", {p.view("year", {}, c) for c in parts} == {str(TODAY.year - 1)})
    p.on_dial_rotate("year", {}, -9, parts[0])
    check("not beyond the first year", int(p.view("year", {}, parts[0])) == min(p.source.known_years))
    p.on_dial_push("year", {}, parts[1])
    check("a press returns to this year", p.view("year", {}, parts[0]) == str(TODAY.year))
    page.dials.clear()

    ctx = context(p, "total", {})
    p.on_tick("total", {}, ctx)
    before = p.services.runtime.redraws
    for _ in range(5):
        p.on_tick("total", {}, ctx)
    check("an unchanged tile is not drawn again", p.services.runtime.redraws == before)
    check("status names the account", p.get_status() == {"connected": True, "detail": "octo"})
    fake.scopes = "gist"
    again()
    check("and a missing right", "read:user" in p.get_status()["detail"])
    fine = p.render("total", {}, context(p, "total", {})).tobytes()
    fake.fault = (502, {}, {})
    again()
    check("an outage only adds a mark", p.render("total", {}, context(p, "total", {})).tobytes() != fine
          and p._problem("total", {}, context(p, "total", {})) is None)
    fake.fault = None

    async def life():
        path = p.cache_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}")
        p.plugin_config["token"] = "ghp_new"
        await p.setup()
        first = p._task
        p.plugin_config["interval"] = "5"
        await p._restart()
        check("a changed interval keeps the values", first.done() and path.exists()
              and p.source.interval == 300)
        p.plugin_config["token"] = "ghp_other"
        await p._restart()
        check("a changed token discards them", not path.exists())
        ctx = context(p, "streak", {})
        p._moving[("", "k")] = (ctx, time.monotonic())
        before = p.services.runtime.redraws
        await asyncio.sleep(0.6)
        check("a moving tile gets its own beat", p.services.runtime.redraws - before >= 3)
        p._moving[("", "k")] = (ctx, time.monotonic() - 10)
        await asyncio.sleep(0.3)
        check("until it is out of sight", not p._moving)
        await p.teardown()
        check("teardown stops everything", p._task is None and p._animation is None)

    asyncio.run(life())
    fake.close()


def test_texts():
    print("\n== Texts ==")
    de, en = (json.loads((PLUGIN_DIR / f"locales/{c}.json").read_text("utf-8")) for c in ("de", "en"))
    check("both languages have the same keys", de.keys() == en.keys())
    fields = lambda t: set(re.findall(r"{(\w+)}", t))
    check("and the same placeholders", all(fields(de[k]) == fields(en[k]) for k in de))
    used = set(re.findall(r'self\.t\("([\w.]+)"', (PLUGIN_DIR / "plugin.py").read_text("utf-8")))
    used |= {f"{g}.{k}" for g in ("error", "status")
             for k in ("setup", "login", "unreachable", "limit", "not_found", "failed")}
    used |= {f"range.{r}" for r in rules.RANGES} | {f"total.{r}" for r in rules.TOTALS}
    used |= {f"repo.{v}" for v in module.REPO_VIEWS} | {f"run.{s}" for s in module.RUN_COLORS}
    used |= {f"inbox{g}.{k}" for g in ("", ".short", ".detail") for k in client.INBOX}
    manifest = json.loads((PLUGIN_DIR / "manifest.json").read_text("utf-8"))
    used |= {f"title.{a['id']}" for a in manifest["actions"]}
    check("every key used in the code exists", used <= de.keys(), str(used - de.keys() or ""))
    check("no long dash in visible texts",
          "—" not in json.dumps([de, en, manifest], ensure_ascii=False))


test_rules()
test_client()
test_source()
test_plugin()
test_texts()
print(f"\n{len(FAILS)} failed" if FAILS else "\nAll good")
sys.exit(1 if FAILS else 0)
