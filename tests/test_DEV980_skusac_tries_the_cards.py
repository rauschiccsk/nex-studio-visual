"""DEV-980 — Tester UAT tries a version's cards in a customer's UAT and keeps each result with evidence.

Director 28.12.2026: „Skúšky UAT robíš ty … chcel by som aby sme to zabudovali do kokpitu … A každý projekt bude
testovať sám seba“ — step 3 of six. Each card is tried by its own short session of the agent with a fresh fenced
browser; the agent has no project, no command and no password, only the tools the backend serves; a card ends with its
result — or, out of its time, unfinished with why — and the run goes on. Measured the same day on ANDROS: the card
„Čo NEX Inbox urobil s každou prílohou e-mailu“ of NEX Inbox 2.5.1 at MÁGERSTAV — signed in to NEX Manager, launched
NEX Inbox, found the invoice, recorded „vyskúšané“ with a quote and a screenshot of the attachments in 96 s, 17 steps.
"""

from __future__ import annotations

import asyncio
import base64
import json
import sys
import textwrap
import types
import uuid
from pathlib import Path

import pytest

from backend.config.settings import settings
from backend.db.models.projects import Project
from backend.db.models.skusac import (
    BROKEN,
    FAILED,
    HUMAN,
    RUNNING,
    STOPPED,
    TESTED,
    UNFINISHED,
    SkusacResult,
    SkusacRun,
)
from backend.db.models.skusac import DONE as RUN_DONE
from backend.db.models.uat_check import UatCheck, UatTicket
from backend.services import build_db, build_sandbox, deploy, subscription_usage, uat_checks, uat_guide
from backend.services.poradca import sandbox as poradca_sandbox
from backend.services.poradca.mcp_server import McpServer, Tool, ToolError, ToolOutput
from backend.services.poradca.secrets_filter import REDACTED, SecretFilter
from backend.services.skusac import accounts, agent, entry, fence, runner, tools
from backend.services.skusac.browser import BrowserUnavailable
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_uat_checks import DETAIL, ISDOC, _world

PNG = b"\x89PNG\r\n\x1a\nskusac"
MANAGER = "https://uat-magerstav-manager.icc.sk"
APP = "https://uat-magerstav-supis.icc.sk"
APP_HOST = "uat-magerstav-supis.icc.sk"
ADMIN_PASSWORD, PERSON_PASSWORD = "Heslo-spravcu-" + "a" * 20, "Heslo-cloveka-" + "b" * 20
#: DEV-1126 — a run's accounts are its project's; these are the accounts of the tools' tests.
ACCOUNTS = accounts.for_project("supis")
PASSWORDS = {ACCOUNTS.admin.username: ADMIN_PASSWORD, ACCOUNTS.person.username: PERSON_PASSWORD}


def passwords_of(project_slug: str) -> dict[str, str]:
    """The passwords of the accounts of a run of *project_slug* (DEV-1126) — the same two as :data:`PASSWORDS`."""
    return dict(zip(accounts.for_project(project_slug).usernames, (ADMIN_PASSWORD, PERSON_PASSWORD)))


#: A value of the customer's that the filter hides — in what the agent writes, as in everything else.
CUSTOMERS_VALUE = "hodnota-zakaznika-na-skrytie"

#: The agent of a card, played by a script: it speaks the tools' protocol on the card's socket, as the shim relays it.
FAKE_AGENT = textwrap.dedent(
    """
    import json, socket, sys, time
    sock_path, mode = sys.argv[1], sys.argv[2]
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM); s.connect(sock_path)
    f = s.makefile("rwb")
    n = 0
    def call(name, args):
        global n
        n += 1
        f.write((json.dumps({"jsonrpc": "2.0", "id": n, "method": "tools/call",
                             "params": {"name": name, "arguments": args}}) + "\\n").encode()); f.flush()
        return json.loads(f.readline())["result"]
    if mode == "slow":
        time.sleep(30)
    if mode == "result":
        call("open", {"url": "https://uat-magerstav-supis.icc.sk/faktury"})
        call("sign_in", {"account": "admin"})
        shot = call("screenshot", {})
        print(json.dumps({"type": "progress", "shot": shot["content"][0]["text"]}), flush=True)
        call("record_result", {"result": "nefunguje", "said": "PDF sa neotvorilo, kód " + "CUSTOMERS_VALUE",
                               "quote": "Chyba 500", "screenshot": 1})
    if mode == "works":
        call("open", {"url": "https://uat-magerstav-supis.icc.sk/faktury"})
        call("record_result", {"result": "vyskusane", "said": "Detail sa otvoril aj s PDF.", "quote": "Faktúra 2026"})
    usage = {"input_tokens": 10, "output_tokens": 5}
    print(json.dumps({"type": "result", "result": "hotovo", "is_error": False, "usage": usage,
                      "modelUsage": {"claude-sonnet-test": {"inputTokens": 10, "outputTokens": 5}}}), flush=True)
    """
).replace("CUSTOMERS_VALUE", CUSTOMERS_VALUE)


class FakeBrowser:
    made: list["FakeBrowser"] = []
    fail = False
    #: DEV-1067 — the app the run's entry check (:mod:`entry`) meets: one that opens from NEX Manager for both accounts,
    #: until a test says what the app's launch page says instead.
    refused_with: str | None = None
    #: DEV-1299 — as the fenced browser: no step of it switched the language of Tester's own account.
    language_changed = False
    #: DEV-1331 — as the fenced browser: its guard refused no write, until a test says which it did.
    refused_writes: tuple[str, ...] = ()

    def __init__(self, hosts, run=None, guard=None, engine="chromium"):
        self.hosts, self.run, self.guard, self.engine = list(hosts), run, guard, engine
        self.steps: list[tuple[str, dict]] = []
        self.hidden: set[str] = set()
        self.closed = False
        self.window: str | None = None
        self.url = ""
        #: What was hidden when the first step came — before the agent signs in, the passwords already are.
        self.hidden_at_first: set[str] | None = None
        FakeBrowser.made.append(self)

    async def start(self):
        if FakeBrowser.fail:
            raise BrowserUnavailable("obraz prehliadača Testera na stroji nie je")

    def hide(self, *values):
        self.hidden.update(v for v in values if v)

    async def step(self, op, **params):
        if self.hidden_at_first is None:
            self.hidden_at_first = set(self.hidden)
        self.steps.append((op, params))
        if op == "screenshot":
            return {"ok": True, "png": base64.b64encode(PNG).decode()}
        if op == "wait" and params.get("state") == "detached":
            return {"ok": True}
        if op == "window":
            self.window = params.get("name")
        if op == "evaluate":
            return {"ok": True, "result": json.dumps(self.script_answer(str(params.get("expression"))))}
        if op == "click" and params.get("selector") == f"#{entry.LAUNCH_BUTTON}":
            self.url = f"{APP}{entry.LAUNCH_PATH}" if self.refused_with else f"{APP}/"
            return {"ok": True, "url": self.url, "title": "Faktúry"}
        if op == "read" and self.url.endswith(entry.LAUNCH_PATH):
            # The template's launch page: a heading, then the app's sentence.
            sentence = params.get("selector") == entry.LAUNCH_PAGE_SENTENCE
            text = self.refused_with if sentence else f"Aplikácia sa neotvorila\n{self.refused_with}"
            return {"ok": True, "url": self.url, "text": text}
        return {"ok": True, "url": f"{APP}/faktury", "title": "Faktúry", "tree": '- heading "Faktúry"'}

    def script_answer(self, expression):
        """NEX Manager's launch request and the template's „who is signed in“ — as a working app answers them."""
        if "module-launch" in expression:
            return {"status": 200}
        if entry.WHO_PATH in expression:
            return {"status": 200, "username": self.window, "host": APP_HOST}
        return None

    async def close(self):
        self.closed = True


class _Ctx:
    def __init__(self, session):
        self._s = session

    def __enter__(self):
        return self._s

    def __exit__(self, *exc):
        return False


@pytest.fixture
def wired(project, monkeypatch, short_dir, tmp_path):  # noqa: F811
    db, owner, version, customer, other = _world(project)
    FakeBrowser.made, FakeBrowser.fail, FakeBrowser.refused_with = [], False, None
    # The app of these runs opens from NEX Manager — its only door, as at MÁGERSTAV (DEV-1067 asks the way in).
    db.get(Project, customer.project_id).auth_mode = "token"
    db.flush()
    seen = types.SimpleNamespace(prompts=[], networks=[], removed=[], reaped=[], run_dirs=[], mode="result")
    # Like the cockpit's SessionLocal (expire_on_commit=False, backend/db/session.py): a commit in one thread of the
    # run must not expire what another thread holds, which would load it again on this one session while that
    # thread uses it — a stopped run then failed its end now and then, under coverage (DEV-1331).
    monkeypatch.setattr(db, "expire_on_commit", False)
    monkeypatch.setattr(runner, "SessionLocal", lambda: _Ctx(db))
    monkeypatch.setattr(runner, "FencedBrowser", FakeBrowser)
    monkeypatch.setattr(runner, "_gate", runner._Gate())  # DEV-999 — a fresh gate on this test's event loop
    monkeypatch.setattr(runner, "known_secret_values", lambda db, p: [CUSTOMERS_VALUE])
    monkeypatch.setattr(accounts, "doors", lambda db, c, p, emails=None: [accounts.Door(MANAGER, passwords_of(p.slug))])
    monkeypatch.setattr(
        fence, "allowed_hosts", lambda db, c, p: ["uat-magerstav-manager.icc.sk", "uat-magerstav-supis.icc.sk"]
    )
    monkeypatch.setattr(deploy, "uat_addresses", lambda c, p: {"": APP})
    monkeypatch.setattr(deploy, "manager_urls", lambda db, env: {"magerstav": MANAGER})
    monkeypatch.setattr(settings, "poradca_data_dir", str(short_dir))

    def prepare_run_dir(token):
        path = poradca_sandbox.run_dir(token)
        path.mkdir(parents=True)
        seen.run_dirs.append(path)
        return path

    monkeypatch.setattr(agent, "prepare_run_dir", prepare_run_dir)

    async def made(name, owner_, token):
        seen.networks.append(name)
        return "10.77.0.0/24"

    async def removed(name):
        seen.removed.append(name)

    async def reaped(name):
        seen.reaped.append(name)

    async def noted(evt):
        return None

    monkeypatch.setattr(build_db, "create_fenced_network", made)
    monkeypatch.setattr(build_db, "remove_network", removed)
    monkeypatch.setattr(build_sandbox, "reap_container", reaped)
    monkeypatch.setattr(subscription_usage, "note_event", noted)
    script = tmp_path / "fake_agent.py"
    script.write_text(FAKE_AGENT)

    def run_argv(*, token, network, call):
        seen.prompts.append(call)
        return [sys.executable, str(script), str(poradca_sandbox.run_dir(token) / agent.SOCKET_NAME), seen.mode]

    monkeypatch.setattr(agent, "run_argv", run_argv)
    return types.SimpleNamespace(db=db, owner=owner, version=version, customer=customer, other=other, seen=seen)


def _drive(run_id):
    async def go():
        runner._live[run_id] = runner._Live()
        await runner._run(run_id)

    asyncio.run(go())


def _results(db, run_id):
    return {r.item: r for r in db.query(SkusacResult).filter(SkusacResult.run_id == run_id)}


# --- a run ---------------------------------------------------------------------------------------------------------


def test_a_run_tries_each_card_by_its_own_session_and_keeps_the_result_with_evidence(wired) -> None:
    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)
    assert (run.status, run.cards) == ("queued", [DETAIL, ISDOC])

    _drive(run.id)

    wired.db.refresh(run)
    assert (run.status, run.current, run.error) == (RUN_DONE, None, None)
    assert run.finished_at is not None and run.started_at is not None
    found = _results(wired.db, run.id)
    assert set(found) == {DETAIL, ISDOC}
    for item in (DETAIL, ISDOC):
        result = found[item]
        assert (result.outcome, result.quote, result.screenshot, result.url) == (
            BROKEN,
            "Chyba 500",
            PNG,
            f"{APP}/faktury",
        )
        assert result.said == f"PDF sa neotvorilo, kód {REDACTED}", "what the agent writes passes the secret filter"
        assert result.steps == 3 and result.usage["output_tokens"] == 5
    assert run.usage["output_tokens"] == 10, "the run spends what its cards spent"
    tools_used = [(s["card"], s["tool"]) for s in run.steps]
    assert tools_used == [
        (card, t) for card in (DETAIL, ISDOC) for t in ("open", "sign_in", "screenshot", "record_result")
    ]
    # Every card: its own browser, network, container and socket — and none of them left behind. The first browser is
    # the run's own, which asked the way in before the first card (DEV-1067).
    _entry, *cards = FakeBrowser.made
    assert len(cards) == 2 and all(b.closed for b in FakeBrowser.made)
    assert [b.hidden_at_first for b in FakeBrowser.made] == [set(PASSWORDS.values())] * 3, "hidden before any step"
    assert wired.seen.networks == wired.seen.removed and len(set(wired.seen.networks)) == 2
    assert wired.seen.reaped == [agent.container_name(b.run) for b in cards]
    assert not any(path.exists() for path in wired.seen.run_dirs)


def test_a_cards_session_is_told_the_card_its_addresses_and_history_and_never_a_password(wired) -> None:
    wired.db.add(
        UatCheck(
            customer_id=wired.customer.id,
            version_id=wired.version.id,
            item=DETAIL,
            status="broken",
            note="PDF chýba.",
            checked_by=wired.owner.id,
        )
    )
    wired.db.flush()
    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)
    _drive(run.id)

    first, second = wired.seen.prompts
    assert first.charter == runner.CHARTER.read_text(encoding="utf-8")
    assert (first.model, first.effort) == (settings.skusac_model, settings.skusac_effort)
    assert first.session_id != second.session_id, "each card is a fresh session"
    assert "## Karta: Detail faktúry v Chrome 109" in first.prompt and "1. Otvor zoznam faktúr." in first.prompt
    assert "- Detail sa otvorí aj s PDF." in first.prompt and "karta 1 z 2" in first.prompt
    assert f"{MANAGER} (NEX Manager zákazníka — aplikácie spúšťa tlačidlom „Spustiť“)" in first.prompt
    assert f"- {APP}" in first.prompt
    assert "Nefunguje — PDF chýba." in first.prompt, "the card's history comes with it"
    assert "ešte nikto neskúšal" in second.prompt
    assert not any(p in call.prompt for call in (first, second) for p in PASSWORDS.values())


def test_a_run_tells_each_card_the_customers_other_apps_on_uat(wired, monkeypatch) -> None:
    """DEV-983 — what the fence lets the browser open beyond the app is named in the brief of every card of the run."""
    knowledge = "https://uat-magerstav-knowledge.icc.sk"
    asked = []

    def other_apps(db, customer, of_project):
        asked.append((customer.id, of_project.id))
        return {"NEX Knowledge": {"": knowledge}}

    monkeypatch.setattr(fence, "other_apps", other_apps)
    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)
    _drive(run.id)

    assert asked == [(wired.customer.id, wired.customer.project_id)]
    assert all(f"- NEX Knowledge: {knowledge}" in call.prompt for call in wired.seen.prompts)
    assert len(wired.seen.prompts) == 2


def test_a_card_out_of_time_ends_unfinished_and_the_run_goes_on(wired, monkeypatch) -> None:
    monkeypatch.setattr(settings, "skusac_card_seconds", 1)
    wired.seen.mode = "slow"
    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)
    _drive(run.id)

    wired.db.refresh(run)
    found = _results(wired.db, run.id)
    assert run.status == RUN_DONE
    assert {(r.outcome, r.said) for r in found.values()} == {(UNFINISHED, runner.CARD_OUT_OF_TIME.format(minutes=0))}
    assert len(found) == 2 and all(b.closed for b in FakeBrowser.made)
    assert len(wired.seen.reaped) == 2, "the container of a card out of time is removed"


def test_a_session_that_ends_without_a_result_says_so(wired) -> None:
    wired.seen.mode = "quiet"
    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)
    _drive(run.id)

    assert {(r.outcome, r.said) for r in _results(wired.db, run.id).values()} == {(UNFINISHED, runner.NO_RESULT)}


def test_past_the_runs_time_no_card_is_started(wired, monkeypatch) -> None:
    monkeypatch.setattr(settings, "skusac_run_seconds", -1)
    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)
    _drive(run.id)

    said = runner.RUN_OUT_OF_TIME.format(minutes=-1)
    assert {(r.outcome, r.said) for r in _results(wired.db, run.id).values()} == {(UNFINISHED, said)}
    assert len(FakeBrowser.made) == 1, "only the run's entry check (DEV-1067) — no card's browser"


def test_a_stopped_run_ends_its_card_unfinished_and_tries_no_more(wired, monkeypatch) -> None:
    monkeypatch.setattr(settings, "skusac_card_seconds", 60)
    wired.seen.mode = "slow"
    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)

    async def go():
        runner.launch(run.id)
        for _ in range(200):
            if wired.seen.prompts:
                break
            await asyncio.sleep(0.05)
        await asyncio.sleep(0.3)
        assert await runner.stop(run.id) is True
        await runner._live[run.id].task if run.id in runner._live else None
        for _ in range(100):
            if run.id not in runner._live:
                break
            await asyncio.sleep(0.05)

    asyncio.run(go())
    wired.db.refresh(run)
    assert run.status == STOPPED
    assert {(r.item, r.outcome, r.said) for r in _results(wired.db, run.id).values()} == {
        (DETAIL, UNFINISHED, runner.STOPPED_CARD)
    }
    assert len(FakeBrowser.made) == 2 and all(b.closed for b in FakeBrowser.made), "the entry check's and one card's"
    assert asyncio.run(runner.stop(run.id)) is False


def test_a_browser_that_cannot_start_fails_the_run_with_why(wired) -> None:
    FakeBrowser.fail = True
    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)
    _drive(run.id)

    wired.db.refresh(run)
    assert (run.status, run.error) == (FAILED, "Tester nemôže pokračovať: obraz prehliadača Testera na stroji nie je")
    # DEV-1067 — the run's entry check meets it before any card: no card is left „unfinished“ for it.
    assert _results(wired.db, run.id) == {}
    assert wired.seen.prompts == [], "no agent without its browser"


def test_a_restart_closes_the_runs_it_cut_off(wired) -> None:
    def add(status):
        run = SkusacRun(customer_id=wired.customer.id, version_id=wired.version.id, status=status, cards=[], steps=[])
        wired.db.add(run)
        return run

    queued, running, done = add("queued"), add(RUNNING), add(RUN_DONE)
    wired.db.flush()
    assert runner.interrupted(wired.db) == 1
    assert (running.status, running.error) == (FAILED, runner.INTERRUPTED)
    assert (done.status, done.error) == (RUN_DONE, None)
    # DEV-1112 — a run that only waited in the queue waits on after the restart.
    assert (queued.status, queued.error) == ("queued", None)
    assert runner.waiting(wired.db) == [queued.id]


# --- when a run cannot start ---------------------------------------------------------------------------------------


def test_a_version_not_in_the_customers_uat_is_refused(wired) -> None:
    with pytest.raises(runner.SkusacRefused, match="nebeží"):
        runner.prepare(wired.db, wired.other, wired.version, wired.owner)


def test_a_second_run_of_the_same_version_waits_for_the_first(wired) -> None:
    runner.prepare(wired.db, wired.customer, wired.version, wired.owner)
    with pytest.raises(runner.SkusacRefused) as caught:
        runner.prepare(wired.db, wired.customer, wired.version, wired.owner)
    assert str(caught.value) == runner.ALREADY_RUNNING


def test_a_version_without_cards_is_for_a_person(wired, monkeypatch) -> None:
    monkeypatch.setattr(
        uat_guide, "for_commit", lambda repo, number, sha, **_: uat_guide.VersionGuide(source=uat_guide.NONE)
    )
    with pytest.raises(runner.SkusacRefused) as caught:
        runner.prepare(wired.db, wired.customer, wired.version, wired.owner)
    assert str(caught.value) == runner.NO_GUIDE.format(version="0.2.0")


def test_cards_that_wait_are_not_tried_and_with_all_waiting_nothing_starts(wired, monkeypatch) -> None:
    real = uat_checks.scope_for

    def waiting(db, version, repo, *, which):
        items, same, requires, waits = real(db, version, repo)
        return items, same, requires, {**waits, **{t: "skúša sa až od 1. 1. 2027" for t in which}}

    monkeypatch.setattr(uat_checks, "scope_for", lambda db, v, r: waiting(db, v, r, which=[DETAIL]))
    assert runner.prepare(wired.db, wired.customer, wired.version, wired.owner).cards == [ISDOC]
    wired.db.query(SkusacRun).delete()
    monkeypatch.setattr(uat_checks, "scope_for", lambda db, v, r: waiting(db, v, r, which=[DETAIL, ISDOC]))
    with pytest.raises(runner.SkusacRefused) as caught:
        runner.prepare(wired.db, wired.customer, wired.version, wired.owner)
    assert str(caught.value) == runner.NOTHING_NOW.format(version="0.2.0")


# --- what a card's session reads -----------------------------------------------------------------------------------


def test_the_brief_names_the_customers_other_apps_on_uat() -> None:
    """DEV-983 — a card that goes across apps knows where the others are; without them the brief says nothing."""
    section = uat_guide.Section(title="Oblasti NEX Knowledge", screen="Nástroje správcu", steps=["Klikni Oblasti."])
    ctx = runner._Context(
        run_id=uuid.uuid4(),
        project_name="NEX Legal Watch",
        version_number="0.2.1",
        customer_name="ICC s.r.o.",
        hosts=[],
        addresses={"": "https://uat-icc-legal-watch.icc.sk"},
        manager_address="https://uat-icc-manager.icc.sk",
        repo=Path("/nikde"),
        sha=None,
        secret_values=[],
        run_accounts=accounts.for_project("nex-legal-watch"),
        other_apps={"NEX Knowledge": {"": "https://uat-icc-knowledge.icc.sk"}},
    )
    prompt = runner.card_prompt(ctx, section, 1, 1, "Kartu ešte nikto neskúšal.")
    assert (
        "Ďalšie aplikácie zákazníka v UAT — karta ich môže potrebovať; aplikáciu so spúšťaním z NEX Managera otvoríš "
        "v ňom tlačidlom „Spustiť“:\n- NEX Knowledge: https://uat-icc-knowledge.icc.sk"
    ) in prompt
    ctx.other_apps = {}
    assert "Ďalšie aplikácie" not in runner.card_prompt(ctx, section, 1, 1, "Kartu ešte nikto neskúšal.")


def test_the_guides_placeholders_become_the_customers_addresses() -> None:
    section = uat_guide.Section(
        title="Zdravie",
        screen="https://<adresa-inštalácie>/api/v1/health",
        steps=["Otvor <adresa-inštalácie> v prehliadači.", "Klikni Uložiť."],
        expected=["Stránka ukáže „ok“."],
        files=["faktura.pdf"],
    )
    text = runner.card_text(section, {"": "https://uat-mager-inbox.icc.sk"})
    assert text.splitlines() == [
        "## Karta: Zdravie",
        "Obrazovka: https://uat-mager-inbox.icc.sk/api/v1/health",
        "Kroky:",
        "1. Otvor uat-mager-inbox.icc.sk v prehliadači.",
        "2. Klikni Uložiť.",
        "Čo sa má stať:",
        "- Stránka ukáže „ok“.",
        "Súbory zo skúšobnej sady (nástroj upload): faktura.pdf",
    ]


def test_a_cards_history_names_the_person_the_ticket_and_skusacs_earlier_results(wired) -> None:
    db, customer, version = wired.db, wired.customer, wired.version
    db.add(
        UatCheck(
            customer_id=customer.id,
            version_id=version.id,
            item=DETAIL,
            status="broken",
            note="PDF chýba.",
            checked_by=wired.owner.id,
        )
    )
    db.add(
        UatTicket(
            customer_id=customer.id,
            version_id=version.id,
            item=DETAIL,
            plane_issue_id=str(uuid.uuid4()),
            plane_identifier="SUP-12",
        )
    )
    earlier = SkusacRun(customer_id=customer.id, version_id=version.id, status=RUN_DONE, cards=[DETAIL], steps=[])
    db.add(earlier)
    db.flush()
    db.add(SkusacResult(run_id=earlier.id, item=DETAIL, outcome=BROKEN, said="Detail sa neotvoril.", quote="Chyba 500"))
    db.flush()

    lines = runner.history_text(db, customer.id, version.id, DETAIL, uuid.uuid4()).splitlines()
    assert lines[0].endswith(": Nefunguje — PDF chýba.")
    assert "Tiket „Nefunguje v UAT“ SUP-12" in lines[1] and lines[1].endswith(": nefunguje dodnes")
    assert lines[2].endswith("Tester UAT: Nefunguje — Detail sa neotvoril. Na obrazovke: „Chyba 500“")
    assert runner.history_text(db, customer.id, version.id, DETAIL, earlier.id).count("Tester UAT") == 0, (
        "the run itself is not its own history"
    )
    assert runner.history_text(db, customer.id, version.id, ISDOC, uuid.uuid4()) == (
        "Kartu v tejto verzii u zákazníka ešte nikto neskúšal."
    )


# --- the card's container --------------------------------------------------------------------------------------------


def test_the_cards_container_has_no_project_no_command_and_no_way_to_the_host(monkeypatch) -> None:
    monkeypatch.setattr(settings, "poradca_data_dir", "/opt/data/nex-studio-visual/poradca")
    call = agent.CardCall(
        prompt="Vyskúšaj kartu.", charter="Pravidlá", session_id=uuid.uuid4(), model="sonnet", effort="high"
    )
    argv = agent.run_argv(token="abc123", network="nsv-skusac-net-abc123", call=call)

    mounts = [argv[i + 1] for i, a in enumerate(argv) if a == "--mount"]
    assert mounts == [
        "type=tmpfs,destination=/home/andros,tmpfs-mode=0777",
        "type=tmpfs,destination=/tmp,tmpfs-mode=1777",
        "type=bind,source=/home/andros/.local,target=/home/andros/.local,readonly",
        "type=bind,source=/opt/data/nex-studio-visual/poradca/run/abc123,target=/run/skusac,readonly",
    ]
    env = [argv[i + 1] for i, a in enumerate(argv) if a == "-e"]
    assert env == [
        "HOME=/home/andros",
        "CLAUDE_CONFIG_DIR=/home/andros/.claude",
        "CLAUDE_CODE_OAUTH_TOKEN",
        "DISABLE_AUTOUPDATER",
        "LANG",
    ]
    for flag in ("--read-only", "--cap-drop=ALL", "--no-healthcheck", "--restricted", "--strict-mcp-config"):
        assert flag in argv
    assert argv[argv.index("--network") + 1] == "nsv-skusac-net-abc123"
    assert argv[argv.index("--label") + 1] == f"{build_db.OWNER_LABEL}=skusac"
    assert argv[argv.index("--user") + 1] == "1000:1000"
    assert argv[argv.index("--tools") + 1] == "", "no built-in tool at all — not even Read"
    assert argv[argv.index("--allowedTools") + 1] == "mcp__skusac"
    assert argv[argv.index("--append-system-prompt") + 1] == "Pravidlá" and argv[-1] == "Vyskúšaj kartu."
    mcp = json.loads(argv[argv.index("--mcp-config") + 1])
    assert mcp["mcpServers"]["skusac"]["args"] == [poradca_sandbox.SHIM_PATH, "/run/skusac/mcp.sock"]
    assert "docker.sock" not in " ".join(argv) and "-v" not in argv


def test_the_cards_socket_directory_belongs_to_the_containers_user(short_dir, monkeypatch) -> None:
    monkeypatch.setattr(settings, "poradca_data_dir", str(short_dir))
    owned = []
    monkeypatch.setattr(agent.os, "chown", lambda path, uid, gid: owned.append((Path(path), uid, gid)))
    path = agent.prepare_run_dir("tok1")
    assert path.is_dir() and owned == [(path, 1000, 1000)]
    monkeypatch.setattr(settings, "poradca_data_dir", str(short_dir / "missing"))
    with pytest.raises(agent.AgentUnavailable, match="neexistuje"):
        agent.prepare_run_dir("tok2")
    monkeypatch.setattr(settings, "poradca_data_dir", str(short_dir / ("x" * 120)))
    with pytest.raises(agent.AgentUnavailable, match="dlhšia"):
        agent.prepare_run_dir("tok3")


# --- the tools --------------------------------------------------------------------------------------------------------


def _card(files=(), read=lambda name: b"%PDF-1.7", doors=None):
    browser = FakeBrowser(["uat-magerstav-supis.icc.sk"])
    card = tools.CardSession(
        browser,
        [accounts.Door(MANAGER, dict(PASSWORDS))] if doors is None else doors,
        list(files),
        read,
        run_accounts=ACCOUNTS,
    )
    return card, browser, {t.name: t for t in tools.build_tools(card)}


def _call(tool: Tool, **args):
    return asyncio.run(tool.handler(args))


def test_the_cap_of_steps_leaves_only_the_result(monkeypatch) -> None:
    monkeypatch.setattr(settings, "skusac_card_steps", 2)
    card, _browser, by_name = _card()
    _call(by_name["read"])
    _call(by_name["click"], selector="text=Faktúry")
    with pytest.raises(ToolError, match="Strop 2 krokov"):
        _call(by_name["read"])
    # DEV-1129 — a card for a person also says the kind of its reason.
    assert _call(by_name["record_result"], result="pre_cloveka", said="Strop krokov.", reason="tester").startswith(
        "Výsledok je zapísaný"
    )
    with pytest.raises(ToolError, match="už zapísaný"):
        _call(by_name["read"])


def test_a_result_needs_its_words_and_evidence() -> None:
    card, browser, by_name = _card()
    with pytest.raises(ToolError, match="vyskusane"):
        _call(by_name["record_result"], result="ok", said="x")
    with pytest.raises(ToolError, match="quote"):
        _call(by_name["record_result"], result="vyskusane", said="Funguje.")
    with pytest.raises(ToolError, match="Snímka č. 3"):
        _call(by_name["record_result"], result="nefunguje", said="Nefunguje.", quote="Chyba", screenshot=3)
    assert card.result is None and browser.steps == []
    _call(by_name["record_result"], result="vyskusane", said="Funguje.", quote="Uložené")
    assert (card.result.outcome, card.result.quote, card.result.screenshot) == (TESTED, "Uložené", PNG)
    assert browser.steps == [("screenshot", {"full_page": False})], "without a named screenshot one is taken now"
    with pytest.raises(ToolError, match="už zapísaný"):
        _call(by_name["record_result"], result="nefunguje", said="x", quote="y")


def test_a_card_for_a_person_needs_why_not_a_quote() -> None:
    card, browser, by_name = _card()
    _call(by_name["record_result"], result="pre_cloveka", said="Karta platí až od 1. 1. 2027.", reason="stav")
    assert (card.result.outcome, card.result.quote, card.result.screenshot) == (HUMAN, None, None)
    assert browser.steps == []


def test_a_named_screenshot_is_the_evidence_and_the_agent_sees_it() -> None:
    card, browser, by_name = _card()
    _call(by_name["open"], url=f"{APP}/faktury")
    seen = _call(by_name["screenshot"], selector="role=region[name='Prílohy']")
    assert isinstance(seen, ToolOutput) and seen.text == f"Snímka č. 1 ({APP}/faktury)."
    assert seen.images == (("image/png", base64.b64encode(PNG).decode()),)
    _call(by_name["record_result"], result="nefunguje", said="Chýba PDF.", quote="Bez prílohy", screenshot=1)
    assert (card.result.screenshot, card.result.url) == (PNG, f"{APP}/faktury")
    assert browser.steps[1] == ("screenshot", {"full_page": False, "selector": "role=region[name='Prílohy']"})


def test_only_the_cards_own_files_are_uploaded() -> None:
    card, browser, by_name = _card(files=["faktura.pdf"])
    with pytest.raises(ToolError, match="karta nemenuje"):
        _call(by_name["upload"], selector="input[type=file]", file="ine.pdf")
    _call(by_name["upload"], selector="input[type=file]", file="faktura.pdf")
    assert browser.steps == [
        (
            "upload",
            {"selector": "input[type=file]", "name": "faktura.pdf", "data": base64.b64encode(b"%PDF-1.7").decode()},
        )
    ]
    _card_, _b, missing = _card(files=["faktura.pdf"], read=lambda name: None)
    with pytest.raises(ToolError, match="nie je"):
        _call(missing["upload"], selector="input[type=file]", file="faktura.pdf")


def test_a_too_big_file_is_refused(monkeypatch) -> None:
    monkeypatch.setattr(settings, "skusac_upload_mb", 1)
    _card_, browser, by_name = _card(files=["velka.pdf"], read=lambda name: b"x" * (1024 * 1024 + 1))
    with pytest.raises(ToolError, match="väčší než 1 MB"):
        _call(by_name["upload"], selector="input[type=file]", file="velka.pdf")
    assert browser.steps == []


def test_signing_in_takes_skusacs_account_at_the_runs_door_only() -> None:
    card, browser, by_name = _card()
    with pytest.raises(ToolError, match="admin"):
        _call(by_name["sign_in"], account="root")
    with pytest.raises(ToolError, match="Prihlásiť sa dá len na"):
        _call(by_name["sign_in"], account="user", address="https://uat-ine.icc.sk")
    said = _call(by_name["sign_in"], account="user")
    assert "Prihlásený: True" in said
    filled = [p for op, p in browser.steps if op == "fill"]
    assert filled[0]["value"] == "skusac-supis-pouzivatel" and filled[1]["value"] == PERSON_PASSWORD
    assert browser.hidden == set(PASSWORDS.values())
    _c, _b, nowhere = _card(doors=[])
    with pytest.raises(ToolError, match="nemá kde sa prihlásiť"):
        _call(nowhere["sign_in"], account="admin")


def test_a_sign_in_opens_its_window_in_the_browser_language_the_card_needs() -> None:
    """DEV-983 — Slovak by default; English for a card that checks an app in an English browser."""
    card, browser, by_name = _card()
    _call(by_name["sign_in"], account="user")
    _call(by_name["sign_in"], account="admin", language="en")
    windows = [p for op, p in browser.steps if op == "window"]
    assert windows == [
        {"name": "skusac-supis-pouzivatel", "fresh": True, "locale": "sk-SK"},
        {"name": "skusac-supis", "fresh": True, "locale": "en-US"},
    ]
    with pytest.raises(ToolError, match="Jazyk"):
        _call(by_name["sign_in"], account="admin", language="de")


def test_the_browsers_answer_reads_as_a_page() -> None:
    answer = {
        "ok": False,
        "error": "Timeout 15000ms exceeded.",
        "url": f"{APP}/faktury",
        "title": "Faktúry",
        "tabs": [MANAGER, f"{APP}/faktury"],
        "tab": 1,
        "console_errors": ["TypeError: x is undefined"],
        "tree": '- button "Uložiť"',
    }
    assert tools.said(answer).splitlines() == [
        "Krok sa nepodaril: Timeout 15000ms exceeded.",
        f"Adresa: {APP}/faktury",
        "Nadpis stránky: Faktúry",
        f"Karty prehliadača: 0 {MANAGER}, 1 (táto) {APP}/faktury",
        "Chyby v konzole: TypeError: x is undefined",
        "Obrazovka (strom prístupnosti):",
        '- button "Uložiť"',
    ]


def test_the_answer_names_the_windows_by_account_and_the_window_tool_goes_to_one() -> None:
    """DEV-983 — each account has its window; the agent names them admin and user, as it names the accounts."""
    answer = {
        "ok": True,
        "url": MANAGER,
        "window": "skusac-supis",
        "windows": ["úvod", "skusac-supis", "skusac-supis-pouzivatel"],
    }
    assert tools.said(answer, ACCOUNTS).splitlines()[:2] == [
        f"Adresa: {MANAGER}",
        "Okná prehliadača (každé konto má svoje): úvod, admin (toto), user",
    ]
    assert "Okná" not in tools.said({"ok": True, "url": MANAGER, "window": "úvod"})
    _card_, browser, by_name = _card()
    _call(by_name["window"], account="user")
    assert browser.steps[-1] == ("window", {"name": "skusac-supis-pouzivatel"})
    with pytest.raises(ToolError, match="admin"):
        _call(by_name["window"], account="skusac")


def test_a_tools_picture_goes_to_the_agent_beside_the_filtered_text() -> None:
    async def handler(args):
        return ToolOutput(f"Snímka č. 1 {CUSTOMERS_VALUE}", images=(("image/png", "QUJD"),))

    server = McpServer(
        "/nonexistent.sock", [Tool("screenshot", "", {}, handler, lambda a: "")], SecretFilter([CUSTOMERS_VALUE])
    )
    reply = asyncio.run(
        server.dispatch(
            {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "screenshot", "arguments": {}}}
        )
    )
    assert reply["result"]["content"] == [
        {"type": "text", "text": f"Snímka č. 1 {REDACTED}"},
        {"type": "image", "data": "QUJD", "mimeType": "image/png"},
    ]


# --- the UAT page's routes -------------------------------------------------------------------------------------------


@pytest.fixture
def launched(wired, monkeypatch):
    started = []
    monkeypatch.setattr(runner, "launch", lambda run_id: started.append(run_id))
    return started


def test_the_manazer_starts_a_run_and_follows_it(client, wired, launched) -> None:
    url = f"/api/v1/customers/{wired.customer.id}/skusac"
    assert client.get(url, params={"version": "0.2.0"}).json() is None

    started = client.post(url, json={"version_number": "0.2.0"})
    assert started.status_code == 201, started.text
    body = started.json()
    assert (body["status"], body["cards"], body["version_number"], body["results"]) == (
        "queued",
        [DETAIL, ISDOC],
        "0.2.0",
        [],
    )
    assert launched == [uuid.UUID(body["id"])]
    again = client.post(url, json={"version_number": "0.2.0"})
    assert (again.status_code, again.json()["detail"]) == (422, runner.ALREADY_RUNNING)
    assert client.get(url, params={"version": "0.2.0"}).json()["id"] == body["id"]
    missing = client.post(url, json={"version_number": "9.9.9"})
    assert missing.status_code == 404


def test_a_finished_run_shows_its_results_and_the_screenshot_of_each(client, wired, launched) -> None:
    run = SkusacRun(
        customer_id=wired.customer.id,
        version_id=wired.version.id,
        status=RUN_DONE,
        cards=[DETAIL],
        steps=[{"card": DETAIL, "tool": "open", "target": APP, "at": "2026-12-28T21:00:00+00:00"}],
    )
    wired.db.add(run)
    wired.db.flush()
    with_shot = SkusacResult(
        run_id=run.id, item=DETAIL, outcome=BROKEN, said="Neotvorí sa.", quote="Chyba 500", screenshot=PNG, url=APP
    )
    without = SkusacResult(run_id=run.id, item=ISDOC, outcome=HUMAN, said="Treba telefón.")
    wired.db.add_all([with_shot, without])
    wired.db.flush()

    body = client.get(f"/api/v1/customers/{wired.customer.id}/skusac", params={"version": "0.2.0"}).json()
    assert [(r["item"], r["outcome"], r["has_screenshot"]) for r in body["results"]] == [
        (DETAIL, "broken", True),
        (ISDOC, "human", False),
    ]
    assert body["steps"] == [{"card": DETAIL, "tool": "open", "target": APP, "at": "2026-12-28T21:00:00Z"}]
    shot = client.get(f"/api/v1/skusac/results/{with_shot.id}/screenshot")
    assert (shot.status_code, shot.headers["content-type"], shot.content) == (200, "image/png", PNG)
    assert client.get(f"/api/v1/skusac/results/{without.id}/screenshot").status_code == 404
    stopped = client.post(f"/api/v1/skusac/runs/{run.id}/stop")
    assert (stopped.status_code, stopped.json()["detail"]) == (409, "Beh Testera už nebeží.")
