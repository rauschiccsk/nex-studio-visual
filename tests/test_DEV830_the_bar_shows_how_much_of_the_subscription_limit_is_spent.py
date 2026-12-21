"""DEV-830 — the bar of the Claude subscription's limit in the top bar, with the white line and „Prekontroluj teraz“.

The Director, 21.12.2026: „Chcem mať aj indikátor a tú bielu čiaru, ktorá ukazuje orientačne kedy mám rezervu a kedy
som po. Farby chcem mať takto: zelená, pokiaľ indikátor je pred hranicou, modrá ak prekročí hranicu, žltá po
prekročení 75 % a červená po 95 %. Chcel by som mať tlačidlo prekontroluj teraz, to je na prípad ak Dedovia pracujú
a kokpit stojí.“

The events below have the shape Claude Code sent on 21.12.2026 (measured in the cockpit's container); the older one
is the shape a few events had before, with the window only in the event's head.
"""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from backend.core.agent_env import agent_env
from backend.core.security import get_current_user
from backend.db.models.foundation import User
from backend.db.models.subscription_usage import SubscriptionUsage
from backend.main import app
from backend.services import claude_agent, subscription_usage
from backend.services.poradca import runner

URL = "/api/v1/subscription-usage"
RESETS = 1798221600  # 25.12.2026 18:00 UTC
NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)


def event(spent: float = 0.24, *, five_hour: float | None = None, resets: int = RESETS) -> dict:
    windows = {"seven_day": {"utilization": spent, "resetsAt": resets, "status": "allowed"}}
    if five_hour is not None:
        windows["five_hour"] = {"utilization": five_hour, "resetsAt": resets - 3600, "status": "allowed_warning"}
    return {
        "type": "rate_limit_event",
        "rate_limit_info": {
            "status": "allowed",
            "resetsAt": resets,
            "rateLimitType": "seven_day",
            "overageStatus": "rejected",
            "isUsingOverage": False,
            "unifiedWindows": windows,
            "usageScopes": {"others": {"264d05e766ec": {"utilization": 0, "resets_at": resets, "at_limit": False}}},
        },
    }


OLDER = {
    "type": "rate_limit_event",
    "rate_limit_info": {
        "status": "allowed_warning",
        "resetsAt": RESETS,
        "rateLimitType": "seven_day",
        "utilization": 0.8,
    },
}


class _Ctx:
    """``SessionLocal()`` for the test: the same isolated session, not closed."""

    def __init__(self, session):
        self._s = session

    def __enter__(self):
        return self._s

    def __exit__(self, *exc):
        return False


@pytest.fixture
def db(db_session, monkeypatch):
    monkeypatch.setattr(subscription_usage, "SessionLocal", lambda: _Ctx(db_session))
    db_session.query(SubscriptionUsage).delete()
    db_session.flush()
    return db_session


def _rows(db) -> list[tuple]:
    db.expire_all()
    return [
        (r.window, r.utilization, r.resets_at, r.status)
        for r in db.scalars(select(SubscriptionUsage).order_by(SubscriptionUsage.window))
    ]


def _signed_in(db):
    suffix = uuid.uuid4().hex[:8]
    user = User(username=f"maria_{suffix}", email=f"maria_{suffix}@t.sk", password_hash="x", role="ha")
    db.add(user)
    db.flush()
    user_id = user.id
    app.dependency_overrides[get_current_user] = lambda: db.get(User, user_id)


# ── What an event says ────────────────────────────────────────────────────────────────────────────────────────────


def test_each_window_of_the_event_is_read_with_its_end_and_state():
    readings = subscription_usage.readings_from(event(0.24, five_hour=0.5))
    resets = datetime.fromtimestamp(RESETS, UTC)
    assert readings == [
        subscription_usage.Reading("seven_day", 0.24, resets, "allowed"),
        subscription_usage.Reading("five_hour", 0.5, resets - timedelta(hours=1), "allowed_warning"),
    ]


def test_an_older_event_with_the_window_in_its_head_is_read_too():
    assert subscription_usage.readings_from(OLDER) == [
        subscription_usage.Reading("seven_day", 0.8, datetime.fromtimestamp(RESETS, UTC), "allowed_warning")
    ]


@pytest.mark.parametrize(
    "other",
    [
        {"type": "assistant", "message": {}},
        {"type": "result", "result": "ok"},
        {"type": "rate_limit_event"},
        {"type": "rate_limit_event", "rate_limit_info": {"status": "allowed", "rateLimitType": "seven_day"}},
        {"type": "rate_limit_event", "rate_limit_info": {"unifiedWindows": {"seven_day": {"utilization": True}}}},
        {"type": "rate_limit_event", "rate_limit_info": {"unifiedWindows": {"seven_day": {"utilization": "24 %"}}}},
        "not an event",
    ],
)
def test_an_event_without_a_number_says_nothing(other):
    assert subscription_usage.readings_from(other) == []


# ── The white line and the colours ────────────────────────────────────────────────────────────────────────────────


def test_the_white_line_is_how_much_of_the_week_has_gone_by():
    resets = NOW + timedelta(days=4)
    assert subscription_usage.elapsed("seven_day", resets, NOW) == pytest.approx(3 / 7)
    assert subscription_usage.elapsed("seven_day", NOW + timedelta(days=7), NOW) == 0.0
    assert subscription_usage.elapsed("seven_day", NOW - timedelta(hours=1), NOW) == 1.0
    assert subscription_usage.elapsed("five_hour", NOW + timedelta(hours=1), NOW) == pytest.approx(4 / 5)
    assert subscription_usage.elapsed("seven_day", None, NOW) is None
    assert subscription_usage.elapsed("thirty_day", resets, NOW) is None


@pytest.mark.parametrize(
    ("spent", "gone_by", "expected"),
    [
        (0.20, 0.43, "green"),  # before the white line — reserve
        (0.43, 0.43, "green"),  # on the line, not past it
        (0.50, 0.43, "blue"),  # past the white line
        (0.75, 0.90, "green"),  # 75 % is not past 75 %
        (0.76, 0.90, "yellow"),  # past 75 %, even before the line
        (0.95, 0.99, "yellow"),
        (0.96, 0.99, "red"),  # past 95 %
        (0.50, None, "green"),  # no line known — only the thresholds speak
        (0.80, None, "yellow"),
    ],
)
def test_the_colour_is_as_the_director_set_it(spent, gone_by, expected):
    assert subscription_usage.tone(spent, gone_by, 75, 95) == expected


# ── What is kept ──────────────────────────────────────────────────────────────────────────────────────────────────


def test_the_newest_event_is_the_state_and_a_window_it_no_longer_carries_goes(db):
    assert subscription_usage.record_event(event(0.2, five_hour=0.5)) is True
    assert [r[:2] for r in _rows(db)] == [("five_hour", 0.5), ("seven_day", 0.2)]

    assert subscription_usage.record_event(event(0.24)) is True
    assert _rows(db) == [("seven_day", 0.24, datetime.fromtimestamp(RESETS, UTC), "allowed")]

    assert subscription_usage.record_event({"type": "result", "result": "ok"}) is False
    assert [r[:2] for r in _rows(db)] == [("seven_day", 0.24)]


def test_the_state_says_the_colour_the_line_and_the_thresholds_from_nastavenia(db):
    subscription_usage.save(db, subscription_usage.readings_from(event(0.5)), NOW)
    resets = datetime.fromtimestamp(RESETS, UTC)
    now = resets - timedelta(days=4)
    state = subscription_usage.state(db, now)
    assert (state["yellow_percent"], state["red_percent"], state["check_interval_seconds"]) == (75, 95, 60)
    [week] = state["windows"]
    assert (week["label"], week["percent"], week["tone"], week["outdated"]) == ("Týždeň", 50, "blue", False)
    assert week["elapsed"] == pytest.approx(3 / 7)
    assert (week["resets_at"], week["measured_at"]) == (resets, NOW)


def test_a_reading_from_before_the_window_started_again_is_grey_and_says_so(db):
    subscription_usage.save(db, subscription_usage.readings_from(event(0.97)), NOW)
    [week] = subscription_usage.state(db, datetime.fromtimestamp(RESETS, UTC) + timedelta(minutes=1))["windows"]
    assert (week["tone"], week["outdated"]) == ("grey", True)


# ── Every turn brings the state ───────────────────────────────────────────────────────────────────────────────────


class _Stdout:
    def __init__(self, lines: list[str]) -> None:
        self._lines = list(lines)

    def __aiter__(self):
        return self

    async def __anext__(self) -> bytes:
        if not self._lines:
            raise StopAsyncIteration
        await asyncio.sleep(0)
        return (self._lines.pop(0) + "\n").encode()


class _Proc:
    def __init__(self, lines: list[str]) -> None:
        self.stdout = _Stdout(lines)
        self.returncode = 0
        self.pid = 4242

    async def wait(self):
        return 0


async def test_a_turn_of_an_agent_keeps_the_state_its_stream_carries(db):
    seen: list[str] = []

    async def on_event(evt) -> None:
        seen.append(evt.get("type"))

    lines = [
        json.dumps({"type": "assistant", "message": {}}),
        json.dumps(event(0.31)),
        '{"type":"result","result":"ok"}',
    ]
    text, _usage, _structured = await claude_agent._invoke_streaming(_Proc(lines), timeout=30, on_event=on_event)

    assert text == "ok"
    assert seen == ["assistant", "rate_limit_event", "result"]
    assert [r[:2] for r in _rows(db)] == [("seven_day", 0.31)]


async def test_a_turn_goes_on_when_the_state_cannot_be_kept(db, monkeypatch):
    def _broken(_evt):
        raise RuntimeError("the database is gone")

    monkeypatch.setattr(subscription_usage, "record_event", _broken)

    async def on_event(_evt) -> None:
        return None

    lines = [json.dumps(event(0.31)), '{"type":"result","result":"ok"}']
    text, _usage, _structured = await claude_agent._invoke_streaming(_Proc(lines), timeout=30, on_event=on_event)
    assert text == "ok"


async def test_a_question_to_poradca_keeps_the_state_its_stream_carries(db):
    lines = [json.dumps(event(0.42)), json.dumps({"type": "result", "result": "Odpoveď.", "is_error": False})]
    script = "import sys\nfor line in sys.argv[1:]:\n    print(line, flush=True)\n"
    entry = SimpleNamespace(
        process=None, stop_requested=False, secret_filter=lambda text: text, agent=SimpleNamespace(name="Poradca")
    )

    answer, _usage = await runner._stream([sys.executable, "-c", script, *lines], entry, uuid.uuid4(), "/tmp")

    assert answer == "Odpoveď."
    assert [r[:2] for r in _rows(db)] == [("seven_day", 0.42)]


# ── The routes: everyone signed in sees it, „Prekontroluj teraz“ ─────────────────────────────────────────────────


def test_nobody_signed_out_reads_the_state(client):
    app.dependency_overrides.pop(get_current_user, None)
    assert client.get(URL).status_code == 401
    assert client.post(f"{URL}/check").status_code == 401


def test_a_person_signed_in_sees_the_state_and_nothing_measured_yet_is_an_empty_list(client, db):
    _signed_in(db)
    assert client.get(URL).json()["windows"] == []
    subscription_usage.record_event(event(0.24))
    [week] = client.get(URL).json()["windows"]
    assert (week["window"], week["label"], week["percent"]) == ("seven_day", "Týždeň", 24)


class _Cli:
    """``subprocess.run`` of the check: the argv is kept, the output is what Claude Code printed."""

    def __init__(self, stdout: str = "", exc: Exception | None = None) -> None:
        self.stdout, self.exc, self.calls = stdout, exc, []

    def __call__(self, argv, **kwargs):
        self.calls.append((argv, kwargs))
        if self.exc is not None:
            raise self.exc
        return subprocess.CompletedProcess(argv, 0, stdout=self.stdout, stderr="")


def _printed(*events: dict) -> str:
    return "\n".join([json.dumps({"type": "system", "subtype": "init"}), *map(json.dumps, events)]) + "\n"


def test_prekontroluj_teraz_runs_one_turn_of_the_cheapest_model_without_tools_and_keeps_its_state(
    client, db, monkeypatch
):
    _signed_in(db)
    cli = _Cli(_printed(event(0.37), {"type": "result", "result": "ok", "is_error": False}))
    monkeypatch.setattr(subscription_usage.subprocess, "run", cli)

    body = client.post(f"{URL}/check").json()

    assert body["checked"] is True
    assert [(w["window"], w["percent"]) for w in body["windows"]] == [("seven_day", 37)]
    [(argv, kwargs)] = cli.calls
    assert argv[1:] == [
        "-p", "--output-format", "stream-json", "--verbose", "--model", "haiku", "--tools", "",
        "--no-session-persistence", "--strict-mcp-config", "--setting-sources", "", "--disable-slash-commands",
        subscription_usage.CHECK_PROMPT,
    ]  # fmt: skip
    assert kwargs["timeout"] == 90
    assert kwargs["env"] == agent_env()  # the agent's environment — the subscription's login, nothing else
    assert "/subscription-check-" in kwargs["cwd"]  # an empty folder of its own, gone after the run


def test_a_fresh_state_is_shown_without_a_run(client, db, monkeypatch):
    _signed_in(db)
    subscription_usage.record_event(event(0.24))
    cli = _Cli(_printed(event(0.99)))
    monkeypatch.setattr(subscription_usage.subprocess, "run", cli)

    body = client.post(f"{URL}/check").json()

    assert body["checked"] is False and cli.calls == []
    assert [w["percent"] for w in body["windows"]] == [24]


def test_a_state_older_than_the_interval_is_checked_again(client, db, monkeypatch):
    _signed_in(db)
    subscription_usage.save(
        db, subscription_usage.readings_from(event(0.24)), datetime.now(UTC) - timedelta(seconds=61)
    )
    cli = _Cli(_printed(event(0.25)))
    monkeypatch.setattr(subscription_usage.subprocess, "run", cli)

    body = client.post(f"{URL}/check").json()

    assert body["checked"] is True and len(cli.calls) == 1
    assert [w["percent"] for w in body["windows"]] == [25]


@pytest.mark.parametrize(
    ("cli", "says"),
    [
        (_Cli(_printed({"type": "result", "result": "ok", "is_error": False})), "Claude stav limitu neposlal."),
        (_Cli(exc=subprocess.TimeoutExpired(["claude"], 90)), "Claude neodpovedal do 90 s."),
        (_Cli(exc=FileNotFoundError("claude")), "Claude sa nepodarilo spustiť."),
    ],
)
def test_a_check_that_brought_no_state_says_so_and_keeps_the_last_one(client, db, monkeypatch, cli, says):
    _signed_in(db)
    subscription_usage.save(db, subscription_usage.readings_from(event(0.24)), datetime.now(UTC) - timedelta(hours=1))
    monkeypatch.setattr(subscription_usage.subprocess, "run", cli)

    response = client.post(f"{URL}/check")

    assert response.status_code == 503
    assert response.json()["detail"].startswith(says)
    assert [r[:2] for r in _rows(db)] == [("seven_day", 0.24)]
