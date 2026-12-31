"""DEV-1094 — Tester UAT prepares everything that shows at the same event before it puts a card off, and when it
finishes the card it may put it off again, up to a cap per card (``settings.skusac_come_backs_per_card``); each
finishing session is told every earlier part, the app's settings go back only after the last part (at once when the
run is stopped), and the UAT page says which time the card is put off.

30.12.2026, the run on NEX Finance 0.7.0 at MÁGERSTAV (DEV-1088 checked live): the card „E-maily s výkazmi
a skúšobný e-mail“ put its check off to the schedule's next run at 1:00 and checked the e-mail; the step „a person
taken out of Vedenie gets no e-mail“ needed the run after that — the card could not be put off again and the step
stayed unchecked („ďalší rozvrh až o 2:00“). The Director approved the package with this ticket: „súhlasím“.
"""

from __future__ import annotations

import asyncio
import sys
import textwrap
import types
from datetime import timedelta

import pytest

from backend.api.routes.skusac import run_read
from backend.config.settings import settings
from backend.db.models.skusac import DONE as RUN_DONE
from backend.db.models.skusac import STOPPED, TESTED, UNFINISHED
from backend.services.poradca import sandbox as poradca_sandbox
from backend.services.skusac import agent, runner, tools
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_DEV980_skusac_tries_the_cards import _drive, _results, wired  # noqa: F401 — fixtures used by name
from tests.test_DEV1088_skusac_comes_back_to_a_card_put_off import (  # noqa: F401 — the fixture is used by name
    NOW,
    _start,
    later,
)
from tests.test_uat_checks import DETAIL, ISDOC

FIRST = "Rozvrh denne o celej hodine; správca aj člen sú vo Vedení, člena som vyradil ešte pred rozvrhom."
SECOND = "O 00:00 prišiel e-mail správcovi, člen ho nedostal; druhý beh rozvrhu o 01:00 ukáže, či ostane bez neho."

AGENT = (
    textwrap.dedent(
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
    if mode == "first":
        call("come_back", {"at": "00:05", "check": "Správca e-mail dostal, vyradený člen nie.", "so_far": FIRST})
    if mode == "second":
        call("come_back", {"at": "01:05", "check": "Ani druhý beh rozvrhu vyradenému e-mail nepošle.",
                           "so_far": SECOND})
    if mode == "last":
        call("record_result", {"result": "vyskusane", "said": "Vyradený e-mail nedostal ani raz.", "quote": "Výkazy"})
    if mode == "over":
        said = call("come_back", {"at": "02:05", "check": "x", "so_far": "y"})
        print(json.dumps({"type": "progress", "refused": said["content"][0]["text"]}), flush=True)
        call("record_result", {"result": "vyskusane", "said": "Vyradený e-mail nedostal ani raz.", "quote": "Výkazy"})
    if mode == "works":
        call("record_result", {"result": "vyskusane", "said": "Funguje.", "quote": "Výkazy"})
    usage = {"input_tokens": 10, "output_tokens": 5}
    print(json.dumps({"type": "result", "result": "hotovo", "is_error": False, "usage": usage,
                      "modelUsage": {"claude-sonnet-test": {"inputTokens": 10, "outputTokens": 5}}}), flush=True)
    """
    )
    .replace("FIRST", repr(FIRST))
    .replace("SECOND", repr(SECOND))
)


@pytest.fixture
def again(later, monkeypatch, tmp_path):  # noqa: F811
    """DEV-1088's run of DETAIL and ISDOC, but DETAIL is put off to 00:05, put off again when finished to 01:05, and
    its last part records its result — or, with ``seen.over``, tries to put it off once more first."""
    seen = later.seen.later
    seen.over = False
    script = tmp_path / "agent_again.py"
    script.write_text(AGENT)
    # The run's own clock (only the runner's — asyncio keeps the real one): every part of a card takes 1000 s.
    real = runner.time.monotonic
    worked = {"s": 0.0}
    monkeypatch.setattr(runner, "time", types.SimpleNamespace(monotonic=lambda: real() + worked["s"]))

    def run_argv(*, token, network, call):
        worked["s"] += 1000
        seen.prompts.append(call.prompt)
        if f"## Karta: {DETAIL}" not in call.prompt:  # DEV-1288 — another card is told its name
            mode = "works"
        elif "## Dokončenie odloženej karty" not in call.prompt:
            mode = "first"
        else:
            mode = "second" if "odložil do 00:05" in call.prompt else ("over" if seen.over else "last")
        seen.events.append(f"agent {mode}")
        return [sys.executable, str(script), str(poradca_sandbox.run_dir(token) / agent.SOCKET_NAME), mode]

    monkeypatch.setattr(agent, "run_argv", run_argv)
    return later


def test_a_card_finished_may_be_put_off_again_and_the_run_comes_back_to_it_once_more(again) -> None:
    seen = again.seen.later
    run = _start(again)

    _drive(run.id)

    again.db.refresh(run)
    assert (run.status, run.error, run.current, run.come_backs) == (RUN_DONE, None, None, [])
    found = _results(again.db, run.id)
    assert (found[DETAIL].outcome, found[ISDOC].outcome) == (TESTED, TESTED)
    # Waited 23:50 → 00:05, then 00:05 → 01:05; the card's settings stayed changed all along and went back at its end.
    assert seen.slept == [15 * 60, 60 * 60]
    assert seen.events == [
        "read 1",
        "agent first",
        "read 2",  # which settings it left changed
        "read 3",
        "agent works",
        "put back stav 3",
        "agent second",
        "read 4",  # which settings it left changed, put off again
        "agent last",
        "put back stav 1",
    ]
    # The UAT page saw the second put-off: its new time, what it checks then, and that it is the second.
    second_wait = seen.marks[1][1]
    assert [(m["at"], m["check"], m["times"]) for m in second_wait] == [
        ("2026-12-30T00:05:00+00:00", "Ani druhý beh rozvrhu vyradenému e-mail nepošle.", 2)
    ]
    # All three parts count: 1 step, 1 step, then 2 (the evidence screenshot of the result is one); 5 tokens each;
    # 1000 s each on the run's clock.
    assert found[DETAIL].steps == 4 and found[DETAIL].usage["output_tokens"] == 15
    assert 3000 <= found[DETAIL].seconds < 3100 and 1000 <= found[ISDOC].seconds < 1100


def test_each_finishing_session_is_told_every_earlier_part_and_how_many_times_it_may_put_the_card_off(again) -> None:
    seen = again.seen.later
    run = _start(again)

    _drive(run.id)

    _first, _isdoc, second, last = seen.prompts
    assert "Túto kartu si odložil do 00:05. Čo si v nej dovtedy urobil a zistil:\n" + FIRST in second
    assert "kartu odlož znova nástrojom come_back — ešte 2-krát." in second
    assert (
        "Túto kartu si odložil 2-krát. Čo si v nej urobil a zistil, po častiach:\n"
        "1. časť (odložená do 00:05, potom si mal overiť: Správca e-mail dostal, vyradený člen nie.):\n"
        f"{FIRST}\n"
        "2. časť (odložená do 01:05, potom si mal overiť: Ani druhý beh rozvrhu vyradenému e-mail nepošle.):\n"
        f"{SECOND}\n\n"
        "Teraz over: Ani druhý beh rozvrhu vyradenému e-mail nepošle.\n"
    ) in last
    assert "ešte 1-krát." in last


def test_a_card_put_off_as_often_as_allowed_records_its_result(again, monkeypatch) -> None:
    seen = again.seen.later
    monkeypatch.setattr(settings, "skusac_come_backs_per_card", 2)
    seen.over = True
    run = _start(again)

    _drive(run.id)

    *_, last = seen.prompts
    assert "Znova ju odložiť sa už nedá." in last
    found = _results(again.db, run.id)
    assert found[DETAIL].outcome == TESTED and seen.slept == [15 * 60, 60 * 60]
    refused = [s for s in again.db.get(type(run), run.id).steps if s["card"] == DETAIL]
    assert refused[-2:] == [
        {**refused[-2], "tool": "come_back"},
        {**refused[-1], "tool": "record_result"},
    ]


def test_a_run_stopped_while_the_card_waits_the_second_time_puts_its_settings_back_at_once(again, monkeypatch) -> None:
    seen = again.seen.later
    run = _start(again)
    waits = {"n": 0}
    clock_sleep = runner._sleep

    async def stopped_the_second_time(seconds):
        waits["n"] += 1
        if waits["n"] == 2:
            runner._live[run.id].stop = True
            raise asyncio.CancelledError
        await clock_sleep(seconds)

    monkeypatch.setattr(runner, "_sleep", stopped_the_second_time)

    _drive(run.id)

    again.db.refresh(run)
    assert (run.status, run.come_backs) == (STOPPED, [])
    found = _results(again.db, run.id)
    assert found[DETAIL].outcome == UNFINISHED
    assert found[DETAIL].said == f"{runner.LATER_LEFT} Vrátené: stav 1."
    assert seen.events[-2:] == ["read 4", "put back stav 1"] and "agent last" not in seen.events


def test_the_uat_page_reads_which_time_a_card_is_put_off(again) -> None:
    run = _start(again)
    run.status = "running"
    run.come_backs = [
        {"card": DETAIL, "at": NOW.isoformat(), "check": "a", "settings": [], "times": 2},
        {"card": ISDOC, "at": (NOW + timedelta(minutes=5)).isoformat(), "check": "b", "settings": []},
    ]
    again.db.flush()

    assert [(c.card, c.times) for c in run_read(again.db, run).come_backs] == [(DETAIL, 2), (ISDOC, 1)]


def test_the_tool_and_the_charter_say_to_prepare_first_and_how_many_times() -> None:
    card = tools.CardSession(None, [], [], lambda name: None)
    with pytest.MonkeyPatch.context() as m:
        m.setattr(settings, "skusac_come_backs_per_card", 5)
        [come_back] = [t for t in tools.build_tools(card) if t.name == "come_back"]
    assert "Pred odložením priprav všetko, čo sa má ukázať pri tej istej udalosti." in come_back.description
    assert "Kartu odložíš najviac 5-krát, aj pri jej dokončení" in come_back.description
    charter = runner.CHARTER.read_text(encoding="utf-8")
    assert "Pred odložením priprav v aplikácii všetko, čo sa má ukázať pri tej istej udalosti" in charter
    assert "Kartu odložíš len raz" not in charter
