"""DEV-1088 — Tester UAT puts the last check of a card off to a later time (the next run of a schedule, a reminder, an
expiry), tries the other cards meanwhile, comes back to it at its time and finishes it with a result; the app's
settings the card changed stay until the card ends and then go back — also when the run ends while it waits.

29.12.2026, NEX Finance 0.7.0 at MÁGERSTAV: the card „E-maily s výkazmi a skúšobný e-mail“ ended „Pre človeka“ — its
step 5 (a person taken out of Vedenie gets no e-mail) shows only at the next run of the schedule, on a whole hour, and
a card has 15 minutes. The Director approved the package with this ticket: „Súhlasím“.
"""

from __future__ import annotations

import asyncio
import json
import sys
import textwrap
import types
from datetime import datetime, timedelta, timezone

import pytest

from backend.api.routes.skusac import run_read
from backend.config.settings import settings
from backend.db.models.projects import Project
from backend.db.models.skusac import DONE as RUN_DONE
from backend.db.models.skusac import FAILED, STOPPED, TESTED, UNFINISHED, SkusacRun
from backend.services.poradca import sandbox as poradca_sandbox
from backend.services.poradca.mcp_server import ToolError
from backend.services.skusac import accounts, agent, app_settings, runner, step_words, tools
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_DEV980_skusac_tries_the_cards import (  # noqa: F401 — the fixture is used by name
    FakeBrowser,
    _drive,
    _results,
    wired,
)
from tests.test_uat_checks import DETAIL, ISDOC

#: 23:50 on the local clock (Europe/Bratislava, UTC+1 in December).
NOW = datetime(2026, 12, 29, 22, 50, tzinfo=timezone.utc)
UNTIL = NOW + timedelta(minutes=75)
SCHEDULE = "Rozvrh o polnoci"

AGENT = textwrap.dedent(
    """
    import json, socket, sys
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
    call("open", {"url": "https://uat-magerstav-supis.icc.sk/vykazy"})
    if mode == "later":
        call("come_back", {"at": "00:05", "check": "Vyradený z Vedenia e-mail nedostal.",
                           "so_far": "Rozvrh je denne o 00:00, správca vyradený z Vedenia."})
        after = call("open", {"url": "https://uat-magerstav-supis.icc.sk/"})
        print(json.dumps({"type": "progress", "after": after["content"][0]["text"]}), flush=True)
    if mode == "finish":
        call("record_result", {"result": "vyskusane", "said": "Vyradený e-mail nedostal.", "quote": "Výkazy"})
    if mode == "works":
        call("record_result", {"result": "vyskusane", "said": "Funguje.", "quote": "Výkazy"})
    usage = {"input_tokens": 10, "output_tokens": 5}
    print(json.dumps({"type": "result", "result": "hotovo", "is_error": False, "usage": usage,
                      "modelUsage": {"claude-sonnet-test": {"inputTokens": 10, "outputTokens": 5}}}), flush=True)
    """
)


def _admin(value: str, run_accounts: accounts.Accounts) -> app_settings.Setting:
    """The setting as the run's administrator left it — DEV-1126: the run's own (:func:`accounts.for_project`)."""
    return app_settings.Setting(value, "Server pošty (SMTP)", run_accounts.admin.username)


def _run_accounts(w) -> accounts.Accounts:
    return accounts.for_project(w.db.get(Project, w.customer.project_id).slug)


@pytest.fixture
def later(wired, monkeypatch, tmp_path):  # noqa: F811
    """A run of two cards: DETAIL puts its last check off to 00:05, ISDOC works, then the run finishes DETAIL. The
    clock stands until the run waits; the app keeps one setting, which each card changes."""
    seen = types.SimpleNamespace(events=[], prompts=[], slept=[], marks=[], value=0)
    clock = {"now": NOW}
    monkeypatch.setattr(runner, "_now", lambda: clock["now"])
    monkeypatch.setattr(tools, "_now", lambda: clock["now"])

    async def sleep(seconds):
        run = wired.db.get(SkusacRun, seen.run_id)
        seen.marks.append((run.current, [dict(c) for c in run.come_backs]))
        seen.slept.append(seconds)
        clock["now"] += timedelta(seconds=seconds)

    monkeypatch.setattr(runner, "_sleep", sleep)
    monkeypatch.setattr(runner, "_settings_container", lambda c, p: "uat-magerstav-supis-backend")

    def read(container):
        seen.value += 1
        seen.events.append(f"read {seen.value}")
        return {"smtp_host": _admin(f"stav {seen.value}", _run_accounts(wired))}

    def put_back(container, before, run_accounts):
        seen.events.append(f"put back {before['smtp_host'].value}")
        return f"Vrátené: {before['smtp_host'].value}."

    monkeypatch.setattr(app_settings, "read", read)
    monkeypatch.setattr(app_settings, "put_back", put_back)
    script = tmp_path / "agent_later.py"
    script.write_text(AGENT)

    def run_argv(*, token, network, call):
        seen.prompts.append(call.prompt)
        if "## Dokončenie odloženej karty" in call.prompt:
            mode = "finish"
        else:
            # DEV-1288 — by the card's heading: another card is told the name of a card put off.
            mode = "later" if f"## Karta: {DETAIL}" in call.prompt else "works"
        seen.events.append(f"agent {mode}")
        return [sys.executable, str(script), str(poradca_sandbox.run_dir(token) / agent.SOCKET_NAME), mode]

    monkeypatch.setattr(agent, "run_argv", run_argv)
    wired.seen.later = seen
    return wired


def _start(w):
    run = runner.prepare(w.db, w.customer, w.version, w.owner)
    w.seen.later.run_id = run.id
    assert run.cards == [DETAIL, ISDOC]
    return run


# --- the time a card comes back -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("said", "at"),
    [
        ("00:05", datetime(2026, 12, 29, 23, 5, tzinfo=timezone.utc)),
        ("0:05", datetime(2026, 12, 29, 23, 5, tzinfo=timezone.utc)),
        ("23:59", datetime(2026, 12, 29, 22, 59, tzinfo=timezone.utc)),
    ],
)
def test_a_time_is_the_next_such_moment_on_the_local_clock(said, at) -> None:
    assert tools.come_back_at(said, NOW, UNTIL) == at


@pytest.mark.parametrize(
    ("said", "words"),
    [
        ("o polnoci", "Čas napíš ako HH:MM"),
        ("24:00", "Čas napíš ako HH:MM"),
        ("23:50", "ku karte sa najneskôr vrátim o 01:05"),  # now — the next 23:50 is tomorrow
        ("01:10", "ku karte sa najneskôr vrátim o 01:05"),
    ],
)
def test_a_time_that_is_none_or_too_late_is_refused_with_why(said, words) -> None:
    with pytest.raises(ToolError) as refused:
        tools.come_back_at(said, NOW, UNTIL)
    assert words in str(refused.value)


def test_a_time_sooner_than_a_minute_is_refused() -> None:
    with pytest.raises(ToolError, match="aspoň o minútu neskôr"):
        tools.come_back_at("23:50", NOW - timedelta(seconds=30), UNTIL)


# --- the tool ---------------------------------------------------------------------------------------------------------


class _Browser:
    async def step(self, op, **params):
        return {"ok": True, "url": "https://uat-magerstav-supis.icc.sk/", "title": "Výkazy"}

    def mask(self, value):
        return value


def _card(**over) -> tuple[tools.CardSession, dict]:
    card = tools.CardSession(_Browser(), [], [], lambda name: None, **{"come_back_until": UNTIL, **over})
    return card, {t.name: t.handler for t in tools.build_tools(card)}


ARGS = {"at": "00:05", "check": "Vyradený e-mail nedostal.", "so_far": "Rozvrh denne o 00:00."}


def test_a_card_put_off_says_when_and_ends_its_part(monkeypatch) -> None:
    monkeypatch.setattr(tools, "_now", lambda: NOW)
    card, use = _card()

    said = asyncio.run(use["come_back"](ARGS))

    assert said.startswith("Karta je odložená do 00:05.")
    assert card.come_back == tools.ComeBack(
        datetime(2026, 12, 29, 23, 5, tzinfo=timezone.utc), *list(ARGS.values())[1:]
    )
    for name, args in (("open", {"url": "https://uat-magerstav-supis.icc.sk/"}), ("come_back", ARGS)):
        with pytest.raises(ToolError, match="odložená do 00:05"):
            asyncio.run(use[name](args))
    with pytest.raises(ToolError, match="výsledok zapíšeš, keď ju dokončíš"):
        asyncio.run(use["record_result"]({"result": "vyskusane", "said": "x", "quote": "y"}))


@pytest.mark.parametrize(
    ("over", "words"),
    [
        # DEV-1094 — a card put off as many times as a run allows (not just once any more).
        ({"parts": [tools.ComeBack(NOW, "a", "b")] * 3}, "už 3-krát, viac sa nedá"),
        ({"come_back_until": None}, "vrátiť nedá"),
    ],
)
def test_a_card_put_off_as_often_as_allowed_or_in_a_run_without_time_is_not_put_off(monkeypatch, over, words):
    monkeypatch.setattr(tools, "_now", lambda: NOW)
    card, use = _card(**over)

    with pytest.raises(ToolError, match=words):
        asyncio.run(use["come_back"](ARGS))
    assert card.come_back is None


def test_a_card_with_its_result_is_not_put_off(monkeypatch) -> None:
    monkeypatch.setattr(tools, "_now", lambda: NOW)
    card, use = _card()
    card.result = tools.CardResult(TESTED, "x", "y", None, None)

    with pytest.raises(ToolError, match="už zapísaný"):
        asyncio.run(use["come_back"](ARGS))


def test_the_step_says_the_time() -> None:
    assert step_words.of("come_back")({"at": "00:05"}) == "odkladá kartu na 00:05"
    assert step_words.of("come_back")({}) == "odkladá kartu na neskôr"


# --- the run ----------------------------------------------------------------------------------------------------------


def test_a_run_tries_the_other_cards_then_comes_back_and_finishes_the_card(later) -> None:
    seen = later.seen.later
    run = _start(later)

    _drive(run.id)

    later.db.refresh(run)
    assert (run.status, run.error, run.current, run.come_backs) == (RUN_DONE, None, None, [])
    found = _results(later.db, run.id)
    assert (found[DETAIL].outcome, found[ISDOC].outcome) == (TESTED, TESTED)
    # The card's setting stayed while it waited and went back once it ended; ISDOC's went back right after ISDOC.
    assert seen.events == [
        "read 1",
        "agent later",
        "read 2",  # which settings it left changed
        "read 3",
        "agent works",
        "put back stav 3",
        "agent finish",
        "put back stav 1",
    ]
    assert found[DETAIL].said == "Vyradený e-mail nedostal. Vrátené: stav 1."
    # It waited from 23:50 to 00:05, between the cards nothing to try, and the UAT page saw what it waited for.
    assert seen.slept == [15 * 60]
    assert seen.marks == [
        (
            None,
            [
                {
                    "card": DETAIL,
                    "at": "2026-12-29T23:05:00+00:00",
                    "check": "Vyradený z Vedenia e-mail nedostal.",
                    "settings": ["Server pošty (SMTP)"],
                    "times": 1,  # DEV-1094
                }
            ],
        )
    ]
    # Both parts of the card count: steps, time and what the agent spent.
    # 1 step before it was put off, 2 after (the evidence screenshot of the result is one).
    assert found[DETAIL].steps == 3 and found[DETAIL].usage["output_tokens"] == 10
    tools_used = [(s["card"], s["tool"]) for s in run.steps]
    assert tools_used == [
        (DETAIL, "open"),
        (DETAIL, "come_back"),
        (DETAIL, "open"),
        (ISDOC, "open"),
        (ISDOC, "record_result"),
        (DETAIL, "open"),
        (DETAIL, "record_result"),
    ]


def test_the_session_that_finishes_the_card_is_told_what_it_did_and_what_to_check(later) -> None:
    seen = later.seen.later
    run = _start(later)

    _drive(run.id)

    first, _isdoc, finishing = seen.prompts
    assert "teraz 23:50" in first and "dnes 29.12.2026" in first
    assert "## Dokončenie odloženej karty" not in first
    assert (
        "## Dokončenie odloženej karty\nTúto kartu si odložil do 00:05. Čo si v nej dovtedy urobil a zistil:\n"
        "Rozvrh je denne o 00:00, správca vyradený z Vedenia.\n\nTeraz over: Vyradený z Vedenia e-mail nedostal.\n"
    ) in finishing
    assert "teraz 00:05" in finishing and "dnes 30.12.2026" in finishing, "the local date and time, not UTC"


def test_a_run_stopped_while_it_waits_puts_the_settings_back_and_ends_the_card_unfinished(later, monkeypatch) -> None:
    seen = later.seen.later
    run = _start(later)

    async def stopped(seconds):
        runner._live[run.id].stop = True
        raise asyncio.CancelledError

    monkeypatch.setattr(runner, "_sleep", stopped)

    _drive(run.id)

    later.db.refresh(run)
    assert (run.status, run.come_backs) == (STOPPED, [])
    found = _results(later.db, run.id)
    assert found[DETAIL].outcome == UNFINISHED
    assert found[DETAIL].said == f"{runner.LATER_LEFT} Vrátené: stav 1."
    assert seen.events[-1] == "put back stav 1" and "agent finish" not in seen.events


def test_a_card_the_run_would_wait_for_past_its_time_is_given_up(later, monkeypatch) -> None:
    seen = later.seen.later
    run = _start(later)
    monkeypatch.setattr(settings, "skusac_run_seconds", 10 * 60)  # the run ends at 00:00, the card comes back at 00:05
    monkeypatch.setattr(settings, "skusac_come_back_minutes", 120)

    _drive(run.id)

    later.db.refresh(run)
    found = _results(later.db, run.id)
    assert run.status == RUN_DONE
    # The tool already refused 00:05 (past the run's end): the card was not put off and ended without a result.
    assert found[DETAIL].outcome == UNFINISHED and seen.slept == []

    # A card put off whose time the run cannot wait for — the run's time is measured on its own clock.
    ctx = types.SimpleNamespace(
        run_id=run.id,
        settings_container="app",
        secret_filter=lambda s: s,
        origins={},
        ends_at=None,
        run_accounts=_run_accounts(later),
    )
    put_off = runner._Later(
        runner.uat_guide.Section(title=SCHEDULE),
        2,
        [tools.ComeBack(NOW + timedelta(minutes=30), "x", "y")],
        {"smtp_host": _admin("pred", _run_accounts(later))},
        12.0,
        4,
        None,
    )
    monkeypatch.setattr(runner, "_now", lambda: NOW)

    async def go():
        return await runner._due(ctx, runner._Live(), [put_off], 2, runner.time.monotonic() + 60, wait=True)

    asyncio.run(go())

    left = _results(later.db, run.id)[SCHEDULE]
    assert left.outcome == UNFINISHED and left.steps == 4
    assert left.said == f"{runner.LATER_OUT_OF_TIME.format(minutes=10)} Vrátené: pred."


def test_a_restart_while_a_card_waits_says_which_settings_stayed_changed(later) -> None:
    run = _start(later)
    run.status = "running"
    run.come_backs = [
        {"card": DETAIL, "at": NOW.isoformat(), "check": "x", "settings": ["Server pošty (SMTP)", "Port"]}
    ]
    later.db.flush()

    assert runner.interrupted(later.db) == 1

    later.db.refresh(run)
    assert run.status == FAILED and run.come_backs == []
    assert run.error == runner.INTERRUPTED + runner.LATER_INTERRUPTED.format(
        card=DETAIL, labels="Server pošty (SMTP), Port"
    )


def test_the_uat_page_reads_the_cards_put_off_the_soonest_first(later) -> None:
    run = _start(later)
    run.status = "running"
    run.come_backs = [
        {"card": ISDOC, "at": (NOW + timedelta(minutes=40)).isoformat(), "check": "b", "settings": []},
        {"card": DETAIL, "at": (NOW + timedelta(minutes=10)).isoformat(), "check": "a", "settings": ["Port"]},
    ]
    later.db.flush()

    read = run_read(later.db, run)

    assert [(c.card, c.check) for c in read.come_backs] == [(DETAIL, "a"), (ISDOC, "b")]
    assert "settings" not in json.loads(read.model_dump_json())["come_backs"][0], "the labels stay in the run"


def test_a_card_whose_time_came_meanwhile_is_finished_before_the_next_card(later, monkeypatch) -> None:
    """A card put off to 00:05 is finished as soon as its time has come between two cards — not only after the last:
    what it waits for may not wait (a link that expires, say)."""
    seen = later.seen.later
    third = runner.uat_guide.Section(title=SCHEDULE)
    load = runner._load

    def with_a_third_card(run_id):
        ctx, cards = load(run_id)
        ctx.file_readers[SCHEDULE] = lambda name: None
        return ctx, [*cards, (SCHEDULE, third)]

    monkeypatch.setattr(runner, "_load", with_a_third_card)
    argv = runner.agent.run_argv

    def a_long_isdoc(*, token, network, call):
        line = argv(token=token, network=network, call=call)
        if f"## Karta: {ISDOC}" in call.prompt:
            runner_now = runner._now()
            monkeypatch.setattr(runner, "_now", lambda: runner_now + timedelta(minutes=20))
            monkeypatch.setattr(tools, "_now", lambda: runner_now + timedelta(minutes=20))
        return line

    monkeypatch.setattr(runner.agent, "run_argv", a_long_isdoc)
    run = _start(later)

    _drive(run.id)

    agents = [e for e in seen.events if e.startswith("agent")]
    assert agents == ["agent later", "agent works", "agent finish", "agent works"]
    assert seen.slept == [], "its time had come — nothing to wait for"
    later.db.refresh(run)
    assert run.status == RUN_DONE and set(_results(later.db, run.id)) == {DETAIL, ISDOC, SCHEDULE}
