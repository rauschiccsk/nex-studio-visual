"""DEV-874 — a live preview whose own page answers with Vite's error is „failing“, not „still being prepared“; the end
of the Staviteľ's turn builds anew a preview that cannot serve what he left, and the first draft is announced as the
preview really is.

23.12.2026, NEX Inbox 2.4.0: the cockpit started the preview at 09:04:49 UTC, at the start of the Vizuál round; during
the first draft the Staviteľ reinstalled the libraries under the running Vite (``node_modules`` written
09:05:11–09:05:46). From 09:05:10 Vite answered every page — ``/`` itself — with HTTP 500 and its error page
(„Unexpected end of input“) and never mended. The readiness probe took a 500 of the page for „no answer yet“, so the
preview read „starting“ the whole time; the end of the turn rebuilt only a stopped, missing or failing one and then said
„Vizuál je pripravený — otvor si ho“ over a preview broken for eight minutes.

Pinned:
* the probe — run for real in Node against a small server standing in for Vite — ends failing with Vite's sentence when
  the page answers with Vite's error, as when the app's entry module does (DEV-567); a bare 500 of the page is failing
  too („HTTP 500“), exactly like a bare 500 of the entry module; 504 while Vite optimises its libraries, or no server
  at all, is still starting;
* the end of the turn builds anew a preview still starting on libraries installed after it started (not current,
  DEV-241/DEV-628) — never one freshly started on the current libraries; a look outside the turn judges a starting
  preview like a running one, a look during the turn leaves it alone (DEV-505);
* the first draft's announcement says „Vizuál je pripravený“ only about a preview that runs; otherwise it says what the
  end of the turn found, and the link and the list still ride on it — once per stage.
"""

from __future__ import annotations

import json
import shutil
import socket
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from backend.services import orchestrator, vizual_sandbox
from backend.services.pipeline_status import PipelineStatusBlock, VizualCheckItem, VizualChecklist
from tests.test_orchestrator_v2_vizual import _make_version, _msgs, _seed_state, _stub_invoke_capture

NAME = "vizual-nex-inbox"
#: Where the probe asks inside the preview container — replaced by the stand-in server's address here.
INSIDE = f"http://127.0.0.1:{vizual_sandbox.VITE_INTERNAL_PORT}"
BROKEN = "Unexpected end of input"
BABEL = "Cannot find package '/app/node_modules/@babel/core/index.js' imported from /app/node_modules/@vitejs/x.js"
#: The page as Vite serves it: its client, React's refresh preamble and, last, the app's entry module.
INDEX = (
    "<!doctype html><html><head>"
    '<script type="module">import { injectIntoGlobalHook } from "/@react-refresh";</script>'
    '<script type="module" src="/@vite/client"></script>'
    '</head><body><div id="root"></div><script type="module" src="/src/main.tsx"></script></body></html>'
)


def _vite_error_page(message: str) -> str:
    """The page Vite 5 answers an error with (``errorMiddleware`` in ``vite/dist/node/chunks/dep-*.js``): HTTP 500, the
    error object on one line after ``const error = ``, ``<`` escaped."""
    error = json.dumps(
        {
            "message": message,
            "stack": f"Error: {message}\n    at ModuleLoader.resolve (node:internal/modules/esm/loader:1:1)",
            "id": "/app/src/main.tsx",
            "frame": "",
            "plugin": "vite:import-analysis",
            "pluginCode": "<anonymous>",
            "loc": None,
        },
        ensure_ascii=False,
        separators=(",", ":"),
    ).replace("<", "\\u003c")
    return (
        '\n        <!DOCTYPE html>\n        <html lang="en">\n          <head>\n'
        '            <meta charset="UTF-8" />\n            <title>Error</title>\n'
        '            <script type="module">\n'
        f"              const error = {error}\n"
        "              try {\n"
        '                const { ErrorOverlay } = await import("/@vite/client")\n'
        "                document.body.appendChild(new ErrorOverlay(error))\n"
        "              } catch {\n"
        "                document.body.appendChild(document.createElement('h1'))\n"
        "              }\n"
        "            </script>\n          </head>\n          <body>\n          </body>\n        </html>\n      "
    )


class _StandInVite(BaseHTTPRequestHandler):
    """Answers each path as the test's ``routes`` say — status and body; anything else 404."""

    def do_GET(self) -> None:  # noqa: N802 — the name http.server calls
        status, body = self.server.routes.get(self.path, (404, "Not Found"))  # type: ignore[attr-defined]
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_args) -> None:
        pass


@pytest.fixture()
def vite():
    """A server standing in for the preview's Vite; the test sets its ``routes`` and points the probe at ``base``."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), _StandInVite)
    server.routes = {}  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()


def _base(server: ThreadingHTTPServer) -> str:
    return f"http://127.0.0.1:{server.server_address[1]}"


def _nobody_listens() -> str:
    """An address no server answers at — the preview's Vite before it listens."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    return f"http://127.0.0.1:{port}"


def _probe_runs_for_real(monkeypatch, base: str) -> None:
    """``docker inspect`` says the preview runs; ``docker exec … node -e <probe>`` runs the very probe in this machine's
    Node, asking ``base`` instead of the container's own Vite."""
    node = shutil.which("node")
    assert node, "Node runs the preview's readiness probe — the cockpit's CI sets it up"
    real_run = subprocess.run

    def _run(argv, **kwargs):
        if argv[:2] == ["docker", "inspect"]:
            return subprocess.CompletedProcess(argv, 0, "true\n", "")
        if argv[:2] == ["docker", "exec"]:
            assert argv[2:5] == [NAME, "node", "-e"]
            probe = argv[5]
            assert probe.count(INSIDE) == 1, "the probe asks the preview's own Vite, once"
            return real_run([node, "-e", probe.replace(INSIDE, base)], **kwargs)
        raise AssertionError(f"unexpected docker call {argv}")

    monkeypatch.setattr(vizual_sandbox.subprocess, "run", _run)


# ── the probe, run for real ───────────────────────────────────────────────────────────────────────────────────────


FAILING_BROKEN = {"state": "failing", "url": None, "reason": BROKEN}
STARTING = {"state": "starting", "url": None, "reason": None}


@pytest.mark.parametrize(
    ("routes", "expected"),
    [
        # DEV-874 — NEX Inbox 2.4.0: Vite answers the page itself with its error page.
        ({"/": (500, _vite_error_page(BROKEN))}, FAILING_BROKEN),
        # A 500 of the page without Vite's error object — failing, as a bare 500 of the entry module is (DEV-567).
        ({"/": (500, "Internal Server Error")}, {"state": "failing", "url": None, "reason": "HTTP 500"}),
        # DEV-567 — the page answers, the app's entry module answers with Vite's error.
        (
            {"/": (200, INDEX), "/src/main.tsx": (500, _vite_error_page(BABEL))},
            {"state": "failing", "url": None, "reason": BABEL},
        ),
        # DEV-447 — Vite still optimises its libraries.
        ({"/": (504, "")}, STARTING),
        ({"/": (200, INDEX), "/src/main.tsx": (504, "Outdated Optimize Dep")}, STARTING),
        # The page and its entry module answer.
        (
            {"/": (200, INDEX), "/src/main.tsx": (200, "export {};")},
            {"state": "running", "url": vizual_sandbox.public_url("nex-inbox"), "reason": None},
        ),
    ],
    ids=[
        "the page answers with Vite's error",
        "the page answers a bare 500",
        "the entry module answers with Vite's error",
        "the page answers 504",
        "the entry module answers 504",
        "the page and the entry module answer",
    ],
)
def test_the_probe_tells_a_failing_preview_from_one_that_starts(monkeypatch, vite, routes, expected) -> None:
    vite.routes = routes
    _probe_runs_for_real(monkeypatch, _base(vite))

    assert vizual_sandbox.preview_state("nex-inbox") == expected


def test_a_preview_whose_vite_does_not_listen_yet_is_still_starting(monkeypatch) -> None:
    _probe_runs_for_real(monkeypatch, _nobody_listens())

    assert vizual_sandbox.preview_state("nex-inbox") == STARTING


# ── the end of the turn builds anew what does not mend by waiting ──────────────────────────────────────────────────


def _cockpit(monkeypatch, *, seen: str, current: bool) -> list[str]:
    """The preview is ``seen`` and ``current`` (on the libraries its frontend has now, started after their install);
    one built anew answers. Records every spin-up."""
    spins: list[str] = []
    states = iter([seen])

    def _state(slug, **_):
        state = next(states, "running")
        return {
            "state": state,
            "url": vizual_sandbox.public_url(slug) if state == "running" else None,
            "reason": BROKEN if state == "failing" else None,
        }

    def _spin(slug, frontend_path=None, **_):
        spins.append(slug)
        return vizual_sandbox.public_url(slug)

    monkeypatch.setattr(vizual_sandbox, "preview_state", _state)
    monkeypatch.setattr(vizual_sandbox, "preview_is_current", lambda slug, **_: current)
    monkeypatch.setattr(vizual_sandbox, "spin_up", _spin)
    return spins


@pytest.mark.asyncio
async def test_the_end_of_the_turn_builds_anew_a_preview_starting_on_libraries_installed_under_it(
    db_session, monkeypatch
) -> None:
    version, project = _make_version(db_session)
    state = _seed_state(db_session, version.id, stage="vizual", actor="ai_agent")
    state.dispatch_in_flight = True
    spins = _cockpit(monkeypatch, seen="starting", current=False)

    seen = await orchestrator.vizual_preview(db_session, version.id, turn_over=True)

    assert spins == [project.slug]
    assert seen["state"] == "running"


@pytest.mark.asyncio
async def test_the_end_of_the_turn_lets_a_freshly_started_current_preview_start(db_session, monkeypatch) -> None:
    version, _ = _make_version(db_session)
    _seed_state(db_session, version.id, stage="vizual", actor="ai_agent")
    spins = _cockpit(monkeypatch, seen="starting", current=True)

    seen = await orchestrator.vizual_preview(db_session, version.id, turn_over=True)

    assert spins == [], "a preview that only prepares its libraries is not restarted — it would never get to answer"
    assert seen == {"needed": True, **STARTING}


@pytest.mark.asyncio
async def test_a_look_outside_the_turn_builds_anew_a_starting_preview_that_is_not_current(
    db_session, monkeypatch
) -> None:
    version, project = _make_version(db_session)
    _seed_state(db_session, version.id, stage="vizual", actor="ai_agent")
    spins = _cockpit(monkeypatch, seen="starting", current=False)

    await orchestrator.vizual_preview(db_session, version.id)

    assert spins == [project.slug]


@pytest.mark.asyncio
async def test_a_look_during_the_turn_leaves_a_starting_preview_alone(db_session, monkeypatch) -> None:
    version, _ = _make_version(db_session)
    _seed_state(db_session, version.id, stage="vizual", actor="ai_agent").dispatch_in_flight = True
    spins = _cockpit(monkeypatch, seen="starting", current=False)

    await orchestrator.vizual_preview(db_session, version.id)

    assert spins == [], "the Staviteľ may be installing the libraries right now (DEV-505)"


# ── the first draft is announced as the preview really is ─────────────────────────────────────────────────────────


CHECKLIST = VizualChecklist(
    items=[
        VizualCheckItem(screen="Prehľad", path="/", action="Pozri kartu faktúr.", expected="Karta ukazuje 2 faktúry.")
    ]
)
BUTTON = "„Spustiť náhľad znova“"


def _first_draft_done(stage):
    return PipelineStatusBlock(
        stage=stage, kind="gate_report", summary="ok", awaiting="manazer", vizual_checklist=CHECKLIST
    )


def _preview_stays(monkeypatch, state: str | None) -> list[str]:
    """The live preview reads ``state`` at every look and is current — the end of the turn finds it so even after a
    rebuild. ``None``: the look itself fails."""
    spins: list[str] = []

    def _state(slug, **_):
        if state is None:
            raise RuntimeError("docker does not answer")
        return {
            "state": state,
            "url": vizual_sandbox.public_url(slug) if state == "running" else None,
            "reason": BROKEN if state == "failing" else None,
        }

    def _spin(slug, frontend_path=None, **_):
        spins.append(slug)
        return vizual_sandbox.public_url(slug)

    monkeypatch.setattr(vizual_sandbox, "preview_state", _state)
    monkeypatch.setattr(vizual_sandbox, "preview_is_current", lambda slug, **_: True)
    monkeypatch.setattr(vizual_sandbox, "spin_up", _spin)
    return spins


def _links(db_session, version_id):
    return [m for m in _msgs(db_session, version_id) if m.payload and m.payload.get("vizual_url")]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("state", "opening"),
    [
        (
            "starting",
            "Prvý návrh vizuálu je hotový. Keď ho Staviteľ dokončil, živý náhľad sa ešte pripravoval — otvor si ho, "
            "keď sa pripraví:",
        ),
        (
            "failing",
            "Prvý návrh vizuálu je hotový. Keď ho Staviteľ dokončil, živý náhľad hlásil chybu — spusti ho znova "
            f"tlačidlom {BUTTON} a potom si ho otvor:",
        ),
        (
            "stopped",
            "Prvý návrh vizuálu je hotový. Keď ho Staviteľ dokončil, živý náhľad nebežal — spusti ho tlačidlom "
            f"{BUTTON} a potom si ho otvor:",
        ),
        (
            "missing",
            "Prvý návrh vizuálu je hotový. Keď ho Staviteľ dokončil, živý náhľad nebežal — spusti ho tlačidlom "
            f"{BUTTON} a potom si ho otvor:",
        ),
        (
            None,
            "Prvý návrh vizuálu je hotový. Keď ho Staviteľ dokončil, stav živého náhľadu sa nepodarilo zistiť — ak sa "
            f"neotvorí, spusti ho tlačidlom {BUTTON}:",
        ),
    ],
    ids=["starting", "failing", "stopped", "missing", "the look failed"],
)
async def test_the_first_draft_does_not_call_a_preview_that_does_not_run_ready(
    db_session, monkeypatch, state, opening
) -> None:
    version, project = _make_version(db_session)
    round_state = _seed_state(db_session, version.id, stage="vizual", actor="ai_agent")
    _preview_stays(monkeypatch, state)
    _stub_invoke_capture(monkeypatch, _first_draft_done)

    settled = await orchestrator._run_vizual_round(db_session, round_state)

    url = vizual_sandbox.public_url(project.slug)
    [note] = _links(db_session, version.id)
    assert "pripravený" not in note.content
    assert note.content == f"{opening} {url}"
    # DEV-36 / DEV-568: the link and the list ride on it — the screen shows them once the preview runs.
    assert note.payload["vizual_url"] == url
    assert note.payload["vizual_checklist"]["round"] == "first"
    assert [item["url"] for item in note.payload["vizual_checklist"]["items"]] == [f"{url}/"]
    assert orchestrator.latest_vizual_url(db_session, version.id) == url
    assert settled.status == "awaiting_manazer"


@pytest.mark.asyncio
async def test_a_first_draft_over_a_preview_that_answers_is_ready(db_session, monkeypatch) -> None:
    version, project = _make_version(db_session)
    round_state = _seed_state(db_session, version.id, stage="vizual", actor="ai_agent")
    _preview_stays(monkeypatch, "running")
    _stub_invoke_capture(monkeypatch, _first_draft_done)

    await orchestrator._run_vizual_round(db_session, round_state)

    [note] = _links(db_session, version.id)
    assert note.content == f"Vizuál je pripravený — otvor si ho: {vizual_sandbox.public_url(project.slug)}"


@pytest.mark.asyncio
async def test_a_link_announced_before_the_preview_ran_is_not_announced_again(db_session, monkeypatch) -> None:
    """Once per stage holds for the honest announcement too: the change round that follows adds its list, not a link."""
    version, _ = _make_version(db_session)
    round_state = _seed_state(db_session, version.id, stage="vizual", actor="ai_agent")
    _preview_stays(monkeypatch, "starting")
    _stub_invoke_capture(monkeypatch, _first_draft_done)

    await orchestrator._run_vizual_round(db_session, round_state)
    await orchestrator._run_vizual_round(db_session, round_state, directive="Zväčši kartu faktúr.")

    assert len(_links(db_session, version.id)) == 1


# DEV-876 — when the first draft failed before it announced the link, the link is announced before the next turn (a
# change from the Manažér). That announcement said „Vizuál je pripravený“ without looking at the preview.
_ANNOUNCED = "Toto je odkaz na Vizuál. Keď bol oznámený,"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("state", "opening"),
    [
        ("running", "Vizuál je pripravený — otvor si ho:"),
        ("starting", f"{_ANNOUNCED} živý náhľad sa ešte pripravoval — otvor si ho, keď sa pripraví:"),
        ("failing", f"{_ANNOUNCED} živý náhľad hlásil chybu — spusti ho znova tlačidlom {BUTTON} a potom si ho otvor:"),
        ("stopped", f"{_ANNOUNCED} živý náhľad nebežal — spusti ho tlačidlom {BUTTON} a potom si ho otvor:"),
        ("missing", f"{_ANNOUNCED} živý náhľad nebežal — spusti ho tlačidlom {BUTTON} a potom si ho otvor:"),
        (
            None,
            f"{_ANNOUNCED} stav živého náhľadu sa nepodarilo zistiť — ak sa neotvorí, spusti ho tlačidlom {BUTTON}:",
        ),
    ],
    ids=["running", "starting", "failing", "stopped", "missing", "the look failed"],
)
async def test_a_link_announced_before_a_change_says_ready_only_over_a_preview_that_answers(
    db_session, monkeypatch, state, opening
) -> None:
    version, project = _make_version(db_session)
    round_state = _seed_state(db_session, version.id, stage="vizual", actor="ai_agent")
    _preview_stays(monkeypatch, state)
    _stub_invoke_capture(monkeypatch, _first_draft_done)

    await orchestrator._run_vizual_round(db_session, round_state, directive="Zväčši kartu faktúr.")

    [note] = _links(db_session, version.id)
    assert note.content == f"{opening} {vizual_sandbox.public_url(project.slug)}"
