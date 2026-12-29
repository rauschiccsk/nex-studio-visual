"""DEV-978 — Skúšač UAT's browser opens one customer's UAT and nothing else.

Director 28.12.2026: „Skúšky UAT robíš ty … chcel by som aby sme to zabudovali do kokpitu“ — step 1 of six: a browser
the agent drives step by step, fenced to the names of one customer's UAT installations. Measured on ANDROS the same day:
a container reaches the UAT apps only through the Traefik on ``nex-proxy-net``, a network that also carries every
installation's database — so the browser sits alone on an internal network behind a proxy that passes the allowed
names and closes the connection for any other.
"""

from __future__ import annotations

import asyncio
import base64
import datetime
import io
import json
import sys
import types
import uuid
from pathlib import Path

import pytest

from backend.config.settings import settings
from backend.db.models.customers import Customer
from backend.db.models.projects import Project
from backend.services import deploy
from backend.services.skusac import browser, fence

HOSTS = ["uat-mager-inbox.icc.sk", "uat-mager-manager.icc.sk"]


# --- which names ----------------------------------------------------------------------------------------------------


def test_the_names_are_lower_case_sorted_and_once() -> None:
    assert fence.checked_hosts([" UAT-mager-manager.icc.sk", "uat-mager-inbox.icc.sk", "uat-mager-inbox.icc.sk"]) == [
        "uat-mager-inbox.icc.sk",
        "uat-mager-manager.icc.sk",
    ]


@pytest.mark.parametrize(
    "bad", ["", "localhost", "a b.icc.sk", "x;y.icc.sk", "-a.icc.sk", "a.icc.sk;\n server_name *", "uat_x.icc.sk"]
)
def test_an_empty_or_malformed_name_never_reaches_the_proxy(bad: str) -> None:
    with pytest.raises(fence.FenceError):
        fence.checked_hosts([bad])


def test_the_browser_may_open_the_installation_and_the_customers_manager(monkeypatch: pytest.MonkeyPatch) -> None:
    customer = Customer(slug="MAGER", subdomain=None, name="MÁGERSTAV s.r.o.")
    project = Project(slug="nex-inbox", type="standard", auth_mode="token", frontend_port=None, web_port=None)
    monkeypatch.setattr(
        deploy,
        "manager_urls",
        lambda db, env: {"mager": "https://uat-mager-manager.icc.sk", "icc": "https://uat-icc-manager.icc.sk"},
    )
    assert fence.allowed_hosts(_Rows([]), customer, project) == HOSTS  # type: ignore[arg-type]


def test_without_a_manager_on_uat_only_the_installation(monkeypatch: pytest.MonkeyPatch) -> None:
    customer = Customer(slug="icc", subdomain=None, name="ICC s.r.o.")
    project = Project(slug="nex-archive", type="web", auth_mode="email", frontend_port=9100, web_port=9101)
    monkeypatch.setattr(deploy, "manager_urls", lambda db, env: {"mager": "https://uat-mager-manager.icc.sk"})
    found = fence.allowed_hosts(_Rows([]), customer, project)  # type: ignore[arg-type]
    assert found == sorted({h.split("//")[1] for h in deploy.uat_addresses(customer, project).values()})
    assert len(found) == 2 and all(h.startswith("uat-icc-archive") for h in found)


class _Rows:
    """A stand-in session: every query answers the given rows."""

    def __init__(self, rows: list) -> None:
        self.rows = rows

    def execute(self, statement: object) -> "_Rows":
        return self

    def all(self) -> list:
        return self.rows


def test_the_browser_may_open_the_customers_other_apps_on_uat_and_nothing_of_another_customer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """DEV-983 — a card goes across the customer's apps (NEX Legal Watch takes its areas from NEX Knowledge). 29.12.2026
    NEX Knowledge did not even resolve behind the fence, and Skúšač took a card's real error for an app not running."""

    def project(slug: str, name: str) -> Project:
        return Project(id=uuid.uuid4(), slug=slug, name=name, type="standard", auth_mode="token")

    legal, knowledge, archive, manager = (
        project("nex-legal-watch", "NEX Legal Watch"),
        project("nex-knowledge", "NEX Knowledge"),
        project("nex-archive", "NEX Archive"),
        project("nex-manager", "NEX Manager"),
    )
    me = Customer(id=uuid.uuid4(), slug="icc", subdomain=None, name="ICC s.r.o.")
    knowledge_at_icc = Customer(id=uuid.uuid4(), slug="ICC", subdomain=None, name="ICC s.r.o.")
    knowledge_at_mager = Customer(id=uuid.uuid4(), slug="MAGER", subdomain=None, name="MÁGERSTAV s.r.o.")
    archive_at_icc = Customer(id=uuid.uuid4(), slug="icc", subdomain=None, name="ICC s.r.o.")
    manager_at_icc = Customer(id=uuid.uuid4(), slug="icc", subdomain=None, name="ICC s.r.o.")
    rows = [
        (me, legal),
        (knowledge_at_icc, knowledge),
        (knowledge_at_mager, knowledge),
        (archive_at_icc, archive),
        (manager_at_icc, manager),
    ]
    on_uat = {me.id, knowledge_at_icc.id, knowledge_at_mager.id, manager_at_icc.id}
    monkeypatch.setattr(
        deploy, "current_version", lambda db, cid, env: "1.0" if env == "uat" and cid in on_uat else None
    )
    monkeypatch.setattr(deploy, "manager_urls", lambda db, env: {"icc": "https://uat-icc-manager.icc.sk"})
    db = _Rows(rows)

    assert fence.other_apps(db, me, legal) == {"NEX Knowledge": deploy.uat_addresses(knowledge_at_icc, knowledge)}  # type: ignore[arg-type]
    hosts = fence.allowed_hosts(db, me, legal)  # type: ignore[arg-type]
    own = {h.split("//")[1] for h in deploy.uat_addresses(me, legal).values()}
    knowledge_hosts = {h.split("//")[1] for h in deploy.uat_addresses(knowledge_at_icc, knowledge).values()}
    assert hosts == sorted(own | knowledge_hosts | {"uat-icc-manager.icc.sk"})
    assert not any("mager" in h or "archive" in h for h in hosts)


# --- the proxy ------------------------------------------------------------------------------------------------------


def test_the_proxy_passes_exactly_the_allowed_names_and_closes_the_rest() -> None:
    config = fence.proxy_config(HOSTS, "nex-uat-traefik", 80)
    servers = config.split("server {")[1:]
    assert len(servers) == 2
    default, allowed = servers
    assert "default_server" in default and "return 444;" in default and "proxy_pass" not in default
    assert "listen 443 ssl default_server;" in default and "listen 80 default_server;" in default
    names = next(line for line in allowed.splitlines() if "server_name" in line)
    assert names.strip() == f"server_name {' '.join(HOSTS)};"
    assert "proxy_pass http://nex-uat-traefik:80;" in allowed
    assert "proxy_set_header Host $host;" in allowed
    assert config.count("proxy_pass") == 1


def test_a_bad_name_stops_the_proxy_configuration() -> None:
    with pytest.raises(fence.FenceError):
        fence.proxy_config(["uat-x.icc.sk; return 200"], "nex-uat-traefik", 80)


def test_the_certificate_is_made_for_one_day_and_nobody_else() -> None:
    from cryptography import x509
    from cryptography.hazmat.primitives import serialization

    now = datetime.datetime(2026, 12, 28, 20, 0, tzinfo=datetime.timezone.utc)
    cert_pem, key_pem = fence.throwaway_certificate(now)
    cert = x509.load_pem_x509_certificate(cert_pem.encode())
    key = serialization.load_pem_private_key(key_pem.encode(), password=None)
    assert cert.subject.rfc4514_string() == f"CN={fence.CERTIFICATE_NAME}"
    assert cert.not_valid_after_utc - now == datetime.timedelta(days=1)
    assert cert.public_key().public_numbers() == key.public_key().public_numbers()  # type: ignore[union-attr]
    assert fence.throwaway_certificate(now)[1] != key_pem


# --- how the containers are started ---------------------------------------------------------------------------------


def _flags(argv: list[str], flag: str) -> list[str]:
    return [argv[i + 1] for i, arg in enumerate(argv) if arg == flag]


def test_the_browser_is_alone_on_the_internal_network_unprivileged_and_mounts_nothing() -> None:
    argv = browser.browser_argv("skusac-ab-browser", "ab", "skusac-ab", HOSTS)
    image = argv.index(browser.browser_image())
    options = argv[:image]
    assert _flags(options, "--network") == ["skusac-ab"]
    assert _flags(options, "--user") == [browser.BROWSER_USER]
    assert {"--read-only", "--cap-drop=ALL", "-i", "--rm"} <= set(options)
    assert _flags(options, "--security-opt") == ["no-new-privileges"]
    assert _flags(options, "--memory") == [settings.skusac_browser_memory]
    assert _flags(options, "--cpus") == [settings.skusac_browser_cpus]
    assert _flags(options, "--pids-limit") == [str(settings.skusac_browser_pids)]
    assert not {"-v", "--volume", "--mount", "--privileged", "--cap-add", "--pid", "--ipc"} & set(options)
    assert not [o for o in options if "docker.sock" in o]
    assert _flags(options, "--label") == [f"{browser.LABEL}=ab"]
    assert argv[image + 1 : image + 3] == ["python3", "-c"]
    assert argv[image + 3] == Path(browser.__file__).with_name("browser_worker.py").read_text(encoding="utf-8")
    config = json.loads(argv[image + 4])
    assert config["allowed"] == HOSTS
    assert config["step_ms"] == settings.skusac_browser_step_seconds * 1000
    assert config["action_ms"] == settings.skusac_browser_action_seconds * 1000


def test_the_proxy_is_unprivileged_read_only_and_on_the_traefiks_network() -> None:
    argv = browser.proxy_argv("skusac-ab-proxy", "ab", "CERT", "KEY", "CONF")
    image = argv.index(settings.skusac_proxy_image)
    options = argv[:image]
    assert _flags(options, "--network") == [settings.this_machine.network]
    assert _flags(options, "--user") == [browser.PROXY_USER] and not browser.PROXY_USER.startswith("0")
    assert {"--read-only", "--cap-drop=ALL", "-d", "--rm"} <= set(options)
    assert not {"-v", "--volume", "--mount", "--privileged", "--cap-add", "-p", "--publish"} & set(options)
    assert _flags(options, "-e") == ["FENCE_CONF=CONF", "FENCE_CERT=CERT", "FENCE_KEY=KEY"]
    assert "exec nginx -c /tmp/nginx.conf" in argv[-1]


def test_the_browser_runs_in_the_image_the_deploy_built_for_this_version(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "skusac_browser_image", "")
    monkeypatch.setattr(settings, "app_version", "6.0.0")
    assert browser.browser_image() == "nex-studio-visual-skusac-browser:v6.0.0"
    assert "nex-studio-visual-skusac-browser:v6.0.0" in browser.browser_argv("b", "r", "n", HOSTS)
    monkeypatch.setattr(settings, "skusac_browser_image", "pinned:1")
    assert browser.browser_image() == "pinned:1"


def test_the_deploy_builds_that_image_and_prunes_its_old_tags() -> None:
    root = Path(__file__).resolve().parents[1]
    deploy_script = (root / "scripts" / "deploy-prod.sh").read_text(encoding="utf-8")
    prune_script = (root / "scripts" / "prune-cockpit-images.sh").read_text(encoding="utf-8")
    assert f'SKUSAC_IMAGE="{browser.BROWSER_IMAGE_REPO}"' in deploy_script
    assert f'SKUSAC_IMAGE="{browser.BROWSER_IMAGE_REPO}"' in prune_script
    assert 'docker build -t "${SKUSAC_IMAGE}:v${VERSION}" docker/skusac-browser' in deploy_script
    assert "${SKUSAC_IMAGE}):v" in prune_script
    recipe = (root / "docker" / "skusac-browser" / "Dockerfile").read_text(encoding="utf-8")
    assert "FROM mcr.microsoft.com/playwright/python:v${PLAYWRIGHT_VERSION}-noble" in recipe
    assert '"playwright==${PLAYWRIGHT_VERSION}"' in recipe
    assert recipe.rstrip().endswith("USER pwuser")


def test_the_fence_is_asked_about_the_internet_the_traefik_and_this_machine() -> None:
    urls = browser.forbidden_urls()
    assert set(browser.INTERNET_PROBES) <= set(urls)
    assert any(settings.uat_traefik_host in u for u in urls)
    assert any(settings.this_machine.address in u for u in urls)


# --- one run, with docker faked -------------------------------------------------------------------------------------


class _FakeStdin:
    def __init__(self, proc: "_FakeProcess") -> None:
        self.proc = proc

    def write(self, data: bytes) -> None:
        self.proc.steps.append(json.loads(data))
        self.proc.feed_next()

    async def drain(self) -> None:
        return None

    def close(self) -> None:
        return None


class _FakeProcess:
    """The browser container: answers the start, then one prepared answer per step."""

    def __init__(self, answers: list[dict | None], stderr: bytes = b"") -> None:
        self.answers = list(answers)
        self.steps: list[dict] = []
        self.returncode: int | None = None
        self.stdout = asyncio.StreamReader()
        self.stderr = asyncio.StreamReader()
        self.stderr.feed_data(stderr)
        self.stderr.feed_eof()
        self.stdin = _FakeStdin(self)
        self.feed_next()  # the ready line

    def feed_next(self) -> None:
        if not self.answers:
            return
        answer = self.answers.pop(0)
        if answer is None:  # the browser dies
            self.returncode = 1
            self.stdout.feed_eof()
        elif answer == {"silent": True}:
            pass
        else:
            self.stdout.feed_data((json.dumps(answer) + "\n").encode())

    async def wait(self) -> int:
        self.returncode = 0 if self.returncode is None else self.returncode
        return self.returncode

    def kill(self) -> None:
        self.returncode = -9


@pytest.fixture
def docker(monkeypatch: pytest.MonkeyPatch):
    calls: list[tuple[str, ...]] = []
    failing: set[str] = set()
    started: dict[str, object] = {}

    async def fake_docker(*args: str, timeout: float = 60.0) -> tuple[int, str]:
        calls.append(args)
        key = " ".join(args[:2])
        return (1, "boom") if key in failing else (0, "")

    def program(answers: list[dict | None], stderr: bytes = b"") -> None:
        started["answers"] = answers
        started["stderr"] = stderr

    async def fake_exec(*argv: str, **kwargs: object) -> _FakeProcess:
        started["argv"] = argv
        proc = _FakeProcess(started["answers"], started["stderr"])  # type: ignore[arg-type]
        started["proc"] = proc
        return proc

    monkeypatch.setattr(browser, "_docker", fake_docker)
    monkeypatch.setattr(browser.asyncio, "create_subprocess_exec", fake_exec)
    monkeypatch.setattr(settings, "skusac_browser_start_seconds", 2)
    monkeypatch.setattr(settings, "skusac_browser_step_seconds", 0)
    return types.SimpleNamespace(calls=calls, failing=failing, program=program, started=started)


READY = {"ok": True, "ready": True, "browser": "145.0"}
FENCE_HOLDS = {"ok": True, "reached": [], "blocked": ["https://www.google.com/"]}


def _cleaned(calls: list[tuple[str, ...]], run: str) -> bool:
    return ("rm", "-f", f"skusac-{run}-browser", f"skusac-{run}-proxy") in calls and (
        "network",
        "rm",
        f"skusac-{run}",
    ) in calls


def test_a_run_builds_the_fence_proves_it_and_takes_steps(docker) -> None:
    docker.program([READY, FENCE_HOLDS, {"ok": True, "url": "https://uat-mager-inbox.icc.sk/"}, {"ok": True}])

    async def run() -> dict:
        async with browser.FencedBrowser(HOSTS, run="ab") as b:
            assert b.version == "145.0"
            return await b.step("open", url="https://uat-mager-inbox.icc.sk/")

    assert asyncio.run(run())["url"] == "https://uat-mager-inbox.icc.sk/"
    calls = docker.calls
    assert calls[0] == ("network", "create", "--internal", "--label", f"{browser.LABEL}=ab", "skusac-ab")
    assert calls[1][0] == "run" and "skusac-ab-proxy" in calls[1]
    connect = calls[2]
    assert connect[:2] == ("network", "connect") and connect[-2:] == ("skusac-ab", "skusac-ab-proxy")
    assert _flags(list(connect), "--alias") == HOSTS
    steps = docker.started["proc"].steps
    assert steps[0] == {"op": "fence_check", "urls": browser.forbidden_urls()}
    assert steps[1] == {"op": "open", "url": "https://uat-mager-inbox.icc.sk/"}
    assert steps[-1] == {"op": "close"}
    assert _cleaned(calls, "ab")


def test_a_fence_that_lets_something_through_gives_the_run_up_before_its_first_step(docker) -> None:
    leak = {"ok": True, "reached": [{"url": "http://1.1.1.1/", "status": 301}], "blocked": []}
    docker.program([READY, leak])

    async def run() -> None:
        async with browser.FencedBrowser(HOSTS, run="cd"):
            pytest.fail("the run must not begin")

    with pytest.raises(browser.FenceBroken, match="1.1.1.1"):
        asyncio.run(run())
    assert [s["op"] for s in docker.started["proc"].steps] == ["fence_check", "close"]
    assert _cleaned(docker.calls, "cd")


def test_a_fence_check_that_failed_is_not_a_fence_that_holds(docker) -> None:
    docker.program([READY, {"ok": False, "error": "request context gone"}])
    with pytest.raises(browser.FenceBroken, match="request context gone"):
        asyncio.run(browser.FencedBrowser(HOSTS, run="ef").start())
    assert _cleaned(docker.calls, "ef")


def test_a_fence_that_cannot_be_built_says_why_and_leaves_nothing(docker) -> None:
    docker.failing.add("network connect")
    docker.program([READY])
    with pytest.raises(browser.BrowserUnavailable, match="network.*boom"):
        asyncio.run(browser.FencedBrowser(HOSTS, run="gh").start())
    assert "argv" not in docker.started
    assert _cleaned(docker.calls, "gh")


def test_a_browser_that_dies_on_start_says_what_it_wrote(docker) -> None:
    docker.program([None], stderr=b"Error: image not found\n")
    docker.started["answers"] = [None]

    async def run() -> None:
        b = browser.FencedBrowser(HOSTS, run="ij")
        await b.start()

    with pytest.raises(browser.BrowserUnavailable, match="image not found"):
        asyncio.run(run())
    assert _cleaned(docker.calls, "ij")


def test_a_step_without_an_answer_is_given_up(docker) -> None:
    docker.program([READY, FENCE_HOLDS, {"silent": True}])

    async def run() -> None:
        async with browser.FencedBrowser(HOSTS, run="kl") as b:
            await b.step("click", selector="text=Uložiť")

    with pytest.raises(browser.BrowserUnavailable, match="neodpovedal na click"):
        asyncio.run(run())
    assert _cleaned(docker.calls, "kl")


def test_a_closed_browser_takes_no_step(docker) -> None:
    docker.program([READY, FENCE_HOLDS, {"ok": True}])

    async def run() -> None:
        b = browser.FencedBrowser(HOSTS, run="mn")
        await b.start()
        await b.close()
        await b.close()
        await b.step("read")

    with pytest.raises(browser.BrowserUnavailable, match="nebeží"):
        asyncio.run(run())


def test_the_sweep_removes_what_a_stopped_backend_left(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, ...]] = []

    async def fake_docker(*args: str, timeout: float = 60.0) -> tuple[int, str]:
        calls.append(args)
        if args[:2] == ("ps", "-aq"):
            return 0, "c1\nc2\n"
        if args[:2] == ("network", "ls"):
            return 0, "n1\n"
        return 0, ""

    monkeypatch.setattr(browser, "_docker", fake_docker)
    assert asyncio.run(browser.sweep()) == 3
    assert ("ps", "-aq", "--filter", f"label={browser.LABEL}") in calls
    assert ("rm", "-f", "c1", "c2") in calls and ("network", "rm", "n1") in calls
    assert calls.index(("rm", "-f", "c1", "c2")) < calls.index(("network", "rm", "n1"))


def test_without_docker_the_sweep_removes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "skusac_browser_start_seconds", 1)
    assert asyncio.run(browser.sweep()) == 0


# --- the script inside the container, with Playwright faked ---------------------------------------------------------


class _PwError(Exception):
    pass


class _Locator:
    def __init__(self, page: "_Page", selector: str) -> None:
        self.page, self.selector = page, selector

    def click(self) -> None:
        self.page.did.append(("click", self.selector))

    def set_input_files(self, path: str) -> None:
        with open(path, "rb") as given:
            self.page.did.append(("upload", self.selector, path, given.read()))

    def fill(self, value: str) -> None:
        self.page.did.append(("fill", self.selector, value))
        self.page.typed.append(value)

    def evaluate(self, expression: str) -> bool:
        assert expression == "e => e.type === 'password'"
        return "password" in self.selector

    def inner_text(self) -> str:
        return "x" * 50

    def aria_snapshot(self, timeout: int) -> str:
        typed = "".join(f"\n- textbox: {value}" for value in self.page.typed)
        return '- button "Uložiť"' + typed

    def screenshot(self, type: str) -> bytes:
        return b"PNG"


class _Page:
    def __init__(self) -> None:
        self.did: list[tuple] = []
        self.typed: list[str] = []
        self.url = "about:blank"
        self.handlers: dict[str, object] = {}
        self.shown: list[object] = []

    def on(self, event: str, handler: object) -> None:
        self.handlers[event] = handler

    def locator(self, selector: str) -> _Locator:
        return _Locator(self, selector)

    def get_by_label(self, text: str) -> _Locator:
        return _Locator(self, f"[label] {text}")

    def get_by_placeholder(self, text: str) -> _Locator:
        return _Locator(self, f"[placeholder] {text}")

    def goto(self, url: str, wait_until: str) -> None:
        self.did.append(("goto", url))
        self.url = url

    def wait_for_load_state(self, state: str, timeout: int) -> None:
        raise _PwError("still busy")

    def title(self) -> str:
        return "NEX Inbox"

    def set_viewport_size(self, size: dict) -> None:
        self.did.append(("viewport", size))

    def emulate_media(self, color_scheme: str) -> None:
        self.did.append(("theme", color_scheme))

    def wait_for_timeout(self, ms: int) -> None:
        self.did.append(("wait", ms))

    def screenshot(self, type: str, full_page: bool) -> bytes:
        return b"PNG"

    def evaluate(self, expression: str, arg: object = None) -> str:
        if arg is not None:
            self.shown.append(arg)
        return "Tajne-heslo-42 v titulku"

    def bring_to_front(self) -> None: ...

    def is_closed(self) -> bool:
        return False


class _Request:
    def get(self, url: str, timeout: int, max_redirects: int):
        if "uat-mager-inbox" in url:
            return types.SimpleNamespace(status=200)
        raise _PwError("net::ERR_NAME_NOT_RESOLVED")


class _Context:
    def __init__(self) -> None:
        self.pages: list[_Page] = []
        self.request = _Request()

    def new_page(self) -> _Page:
        page = _Page()
        self.pages.append(page)
        return page

    def add_init_script(self, script: str) -> None:
        self.init_scripts = [*getattr(self, "init_scripts", []), script]

    def on(self, event: str, handler: object) -> None:
        self.on_page = handler

    def set_default_timeout(self, ms: int) -> None:
        self.action_ms = ms

    def set_default_navigation_timeout(self, ms: int) -> None:
        self.step_ms = ms

    def close(self) -> None:
        self.closed = True


@pytest.fixture
def worker_module(monkeypatch: pytest.MonkeyPatch):
    """The worker's source run as the container runs it — against a stand-in for Playwright."""
    context = _Context()

    class _Browser:
        version = "145.0"

        def new_context(self, **kwargs: object) -> _Context:
            context.kwargs = kwargs  # type: ignore[attr-defined]
            return context

        def close(self) -> None: ...

    class _Pw:
        chromium = types.SimpleNamespace(launch=lambda args: _Browser())

        def __enter__(self) -> "_Pw":
            return self

        def __exit__(self, *exc: object) -> None: ...

    sync_api = types.ModuleType("playwright.sync_api")
    sync_api.Error = _PwError  # type: ignore[attr-defined]
    sync_api.sync_playwright = _Pw  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "playwright", types.ModuleType("playwright"))
    monkeypatch.setitem(sys.modules, "playwright.sync_api", sync_api)
    path = Path(browser.__file__).with_name("browser_worker.py")
    module = types.ModuleType("skusac_worker_under_test")
    exec(compile(path.read_text(encoding="utf-8"), str(path), "exec"), module.__dict__)
    module.context = context  # type: ignore[attr-defined]
    return module


CONFIG = {
    "allowed": HOSTS,
    "width": 1440,
    "height": 900,
    "step_ms": 1000,
    "action_ms": 500,
    "text_limit": 20,
    "download_limit": 64,
    "engine": "chromium",
}


def _worker(module):
    """The worker on the stand-in: its first window is ``module.context``, each next one a new stand-in context."""
    first = iter([module.context])
    module.contexts = []

    def open_context(locale: str) -> _Context:
        context = next(first, None) or _Context()
        module.contexts.append(context)
        return context

    return module.Worker(open_context, CONFIG)


def test_the_script_opens_only_an_allowed_name(worker_module) -> None:
    worker = _worker(worker_module)
    for url in ("https://uat-icc-manager.icc.sk/", "https://www.google.com/", "file:///etc/passwd", "javascript:1"):
        with pytest.raises(worker_module.Refused):
            worker.op_open(url)
    assert worker.page.did == []
    worker.op_open("https://uat-mager-inbox.icc.sk/inbox")
    assert worker.page.did == [("goto", "https://uat-mager-inbox.icc.sk/inbox")]


def test_the_window_and_the_theme_stay_within_what_a_card_needs(worker_module) -> None:
    worker = _worker(worker_module)
    for width, height in ((319, 900), (3841, 900), (390, 479)):
        with pytest.raises(worker_module.Refused):
            worker.op_viewport(width, height)
    assert worker.op_viewport(390, 844) == {"viewport": {"width": 390, "height": 844}}
    with pytest.raises(worker_module.Refused):
        worker.op_theme("sepia")
    assert worker.op_theme("dark") == {"theme": "dark"}
    worker.op_wait(ms=60000)
    assert worker.page.did == [("viewport", {"width": 390, "height": 844}), ("theme", "dark"), ("wait", 10000)]


def test_a_dialog_is_dismissed_unless_the_next_one_is_to_be_accepted(worker_module) -> None:
    worker = _worker(worker_module)
    seen: list[str] = []

    def dialog(message: str):
        accept, dismiss = (lambda: seen.append("accept")), (lambda: seen.append("dismiss"))
        return types.SimpleNamespace(type="confirm", message=message, accept=accept, dismiss=dismiss)

    worker._dialog(dialog("Naozaj?"))
    worker.op_dialog(accept=True)
    worker._dialog(dialog("Vymazať?"))
    worker._dialog(dialog("Znovu?"))
    assert seen == ["dismiss", "accept", "dismiss"]
    assert worker.state(with_tree=False)["dialogs"] == ["confirm: Naozaj?", "confirm: Vymazať?", "confirm: Znovu?"]
    assert "dialogs" not in worker.state(with_tree=False)


def test_the_events_of_one_step_are_capped(worker_module) -> None:
    worker = _worker(worker_module)
    for i in range(worker_module.EVENTS_LIMIT + 5):
        worker._note("console_errors", f"chyba {i}")
    assert len(worker.state(with_tree=True)["console_errors"]) == worker_module.EVENTS_LIMIT


def test_a_new_tab_becomes_the_page_the_steps_go_to(worker_module) -> None:
    worker = _worker(worker_module)
    first = worker.page
    tab = worker_module.context.new_page()
    tab.url = "https://uat-mager-inbox.icc.sk/?ticket=x"
    worker_module.context.on_page(tab)
    assert worker.page is tab
    state = worker.state(with_tree=False)
    assert state["tab"] == 1 and state["new_tabs"] == ["https://uat-mager-inbox.icc.sk/?ticket=x"]
    worker.op_tab(0)
    assert worker.page is first
    with pytest.raises(worker_module.Refused):
        worker.op_tab(2)


def test_each_account_signs_in_in_a_window_of_its_own_and_the_others_stay(worker_module) -> None:
    """DEV-983 — a window is a browser context of its own. 29.12.2026 the user's sign-in found the administrator still
    signed in and failed, and a card for two people at once ended as a false „Nefunguje“."""
    worker = _worker(worker_module)
    first = worker.page
    worker.op_window("skusac", fresh=True)
    admin_page = worker.page
    worker.op_window("skusac-pouzivatel", fresh=True)
    assert len(worker_module.contexts) == 3 and worker.context is worker_module.contexts[2]
    assert worker.page is worker_module.contexts[2].pages[0] and worker.page is not admin_page

    worker.op_window("skusac")
    assert worker.page is admin_page and worker.context is worker_module.contexts[1]
    state = worker.state(with_tree=False)
    assert state["window"] == "skusac" and state["windows"] == ["úvod", "skusac", "skusac-pouzivatel"]

    old = worker_module.contexts[1]
    worker.op_window("skusac", fresh=True)
    assert getattr(old, "closed", False) and worker.page is worker_module.contexts[3].pages[0]
    assert list(worker.windows) == ["úvod", "skusac-pouzivatel", "skusac"]
    assert worker_module.contexts[0].pages == [first] and not getattr(worker_module.contexts[2], "closed", False)

    with pytest.raises(worker_module.Refused, match="nie je otvorené"):
        worker.op_window("nikto")
    worker.op_window("štvrté", fresh=True)
    with pytest.raises(worker_module.Refused, match="Viac ako 4 okien"):
        worker.op_window("piate", fresh=True)
    assert "windows" not in _worker(worker_module).state(with_tree=False)


def test_only_the_page_the_steps_go_to_is_visible_and_going_elsewhere_hides_the_one_left(worker_module) -> None:
    """DEV-983 — a browser without a screen never hides a tab, so an app that checks access again when its tab comes
    back never asked: 29.12.2026 NEX Legal Watch kept a report open for a member taken out of Vedenie — a false
    „Nefunguje“. Every window's pages get the visibility script before their own; going to a tab or a window hides the
    page left and shows the page gone to — once, not again on the next step."""
    worker = _worker(worker_module)
    first = worker.page
    # DEV-1070: beside it, every window gets the script that answers the window for picking a folder
    assert worker_module.context.init_scripts == [worker_module.VISIBILITY_SCRIPT, worker_module.FOLDER_SCRIPT]
    assert first.shown == [True]

    second = worker.context.new_page()
    worker_module.context.on_page(second)  # a link opened a new tab: the steps go to it
    worker.state(with_tree=False)
    assert (first.shown, second.shown) == ([True, False], [True])

    worker.op_tab(0)
    assert (first.shown, second.shown) == ([True, False, True], [True, False])
    worker.state(with_tree=False)
    worker.op_tab(0)
    assert (first.shown, second.shown) == ([True, False, True], [True, False]), "the faced page is not shown again"

    worker.op_window("skusac", fresh=True)
    admin = worker.page
    assert worker_module.contexts[1].init_scripts == [worker_module.VISIBILITY_SCRIPT, worker_module.FOLDER_SCRIPT]
    assert (first.shown[-1], admin.shown) == (False, [True])
    worker.op_window("úvod")
    assert (admin.shown, second.shown[-1]) == ([True, False], True), "a window comes back at its last tab"


VISIBILITY_RUN = """
const fired = [];
class Event { constructor(type) { this.type = type; } }
class Document { dispatchEvent(e) { fired.push("document:" + e.type); } }
Object.defineProperty(Document.prototype, "visibilityState", { configurable: true, get: () => "visible" });
globalThis.Event = Event;
globalThis.Document = Document;
globalThis.document = new Document();
globalThis.window = globalThis;
window.dispatchEvent = (e) => fired.push("window:" + e.type);
const show = new Function("SCRIPT", "eval(SCRIPT)");
show(process.argv[1]);
show(process.argv[1]);  // a second frame of the same page, or the script run twice, changes nothing
const seen = () => [document.visibilityState, document.hidden];
const out = { start: seen() };
out.hide = [window.__skusacShow(false), ...seen()];
out.hideAgain = window.__skusacShow(false);
out.show = [window.__skusacShow(true), ...seen()];
out.fired = fired;
console.log(JSON.stringify(out));
"""


def test_the_visibility_script_hides_and_shows_the_document_as_a_tab_switch_does(worker_module) -> None:
    """The script itself, run: visibilityState and hidden follow the switch; visibilitychange and blur or focus fire on
    a change only — the events an app listens to when its tab goes away and comes back."""
    import shutil
    import subprocess

    node = shutil.which("node")
    assert node, "node runs the page's script here — CI's test job installs it"
    done = subprocess.run(
        [node, "-e", VISIBILITY_RUN, worker_module.VISIBILITY_SCRIPT], capture_output=True, text=True, timeout=30
    )
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == {
        "start": ["visible", False],
        "hide": [True, "hidden", True],
        "hideAgain": False,
        "show": [True, "visible", False],
        "fired": ["document:visibilitychange", "window:blur", "document:visibilitychange", "window:focus"],
    }


def test_a_fresh_window_speaks_the_language_a_card_asks_for_and_no_other(worker_module) -> None:
    """DEV-983 — a card checks the date field in an English browser; the browser spoke only Slovak until 29.12.2026."""
    spoken: list[str] = []

    def open_context(locale: str) -> _Context:
        spoken.append(locale)
        return _Context()

    worker = worker_module.Worker(open_context, CONFIG)
    worker.op_window("skusac", fresh=True, locale="en-US")
    worker.op_window("skusac-pouzivatel", fresh=True)
    with pytest.raises(worker_module.Refused, match="Jazyk"):
        worker.op_window("skusac", fresh=True, locale="de-DE")
    assert spoken == ["sk-SK", "en-US", "sk-SK"]


def test_a_field_is_found_by_its_label_or_placeholder_as_a_person_names_it(worker_module) -> None:
    worker = _worker(worker_module)
    worker.op_fill("label=Prihlasovacie meno", "skusac")
    worker.op_fill("placeholder='Hľadať'", "faktúra")
    worker.op_click("role=button[name='Prihlásiť sa']")
    assert worker.page.did == [
        ("fill", "[label] Prihlasovacie meno", "skusac"),
        ("fill", "[placeholder] Hľadať", "faktúra"),
        ("click", "role=button[name='Prihlásiť sa']"),
    ]


def test_a_file_of_the_test_set_lands_in_the_containers_tmp_under_its_own_name(
    worker_module, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(worker_module, "UPLOAD_DIR", str(tmp_path / "upload"))
    worker = _worker(worker_module)
    data = base64.b64encode(b"%PDF-1.7 faktura").decode()
    worker.op_upload("input[type='file']", "../../etc/faktura.pdf", data)
    assert worker.page.did == [
        ("upload", "input[type='file']", str(tmp_path / "upload" / "faktura.pdf"), b"%PDF-1.7 faktura")
    ]
    assert sorted(p.name for p in tmp_path.rglob("*") if p.is_file()) == ["faktura.pdf"]
    with pytest.raises(worker_module.Refused, match="meno"):
        worker.op_upload("input[type='file']", "..", data)
    with pytest.raises(ValueError):
        worker.op_upload("input[type='file']", "faktura.pdf", "nie je base64!")


def test_what_is_typed_into_a_password_field_never_comes_back(worker_module, monkeypatch: pytest.MonkeyPatch) -> None:
    steps = [
        {"op": "fill", "selector": "input[type='password']", "value": "Tajne-heslo-42"},
        {"op": "fill", "selector": "input[autocomplete='username']", "value": "skusac-meno"},
        {"op": "fill", "selector": "input[type='password']", "value": "abc"},
        {"op": "click", "selector": "button[type='submit']"},
        {"op": "evaluate", "expression": "document.title"},
    ]
    out = io.StringIO()
    monkeypatch.setattr(sys, "stdin", io.StringIO("\n".join(map(json.dumps, steps)) + "\n"))
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "argv", ["-c", json.dumps({**CONFIG, "text_limit": 500})])
    worker_module.main()
    assert "Tajne-heslo-42" not in out.getvalue()
    lines = out.getvalue().splitlines()
    clicked, evaluated = json.loads(lines[4]), json.loads(lines[5])
    assert clicked["tree"].splitlines()[1:] == [
        f"- textbox: {worker_module.MASK}",
        "- textbox: skusac-meno",
        "- textbox: abc",
    ]
    assert evaluated["result"] == json.dumps(f"{worker_module.MASK} v titulku", ensure_ascii=False)
    assert worker_module.MASK == browser.MASK


def test_the_fence_check_tells_what_answered_and_what_did_not(worker_module) -> None:
    worker = _worker(worker_module)
    assert worker.op_fence_check(["https://uat-mager-inbox.icc.sk/", "https://www.google.com/"]) == {
        "reached": [{"url": "https://uat-mager-inbox.icc.sk/", "status": 200}],
        "blocked": ["https://www.google.com/"],
    }


def test_the_script_answers_one_line_per_step(worker_module, monkeypatch: pytest.MonkeyPatch) -> None:
    steps = [
        {"op": "open", "url": "https://uat-mager-inbox.icc.sk/"},
        {"op": "open", "url": "https://www.google.com/"},
        {"op": "read"},
        {"op": "screenshot"},
        {"op": "fly"},
        {"op": "click"},
        {"op": "close"},
        {"op": "read"},
    ]
    lines = "\n".join([json.dumps(steps[0]), "", "not json", *map(json.dumps, steps[1:])]) + "\n"
    out = io.StringIO()
    monkeypatch.setattr(sys, "stdin", io.StringIO(lines))
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "argv", ["-c", json.dumps(CONFIG)])
    worker_module.main()
    answers = [json.loads(line) for line in out.getvalue().splitlines()]
    assert answers[0] == {"ok": True, "ready": True, "browser": "145.0"}
    opened, not_json, refused, read, shot, unknown, no_selector, closed = answers[1:]
    assert opened["ok"] and opened["title"] == "NEX Inbox" and opened["tree"] == '- button "Uložiť"'
    assert not_json == {"ok": False, "error": "Krok nie je objekt JSON."}
    assert not refused["ok"] and "neotvorí" in refused["error"] and "tree" not in refused
    assert read["text"].startswith("x" * 20) and "skrátené, spolu 50 znakov" in read["text"]
    assert base64.b64decode(shot["png"]) == b"PNG" and "url" not in shot
    assert unknown == {"ok": False, "error": "Krok 'fly' prehliadač nepozná."}
    assert not no_selector["ok"] and "selektor" in no_selector["error"]
    assert closed == {"ok": True, "closed": True}
    assert worker_module.context.kwargs["ignore_https_errors"] is True
    assert worker_module.context.kwargs["service_workers"] == "block"
    assert (worker_module.context.action_ms, worker_module.context.step_ms) == (500, 1000)
