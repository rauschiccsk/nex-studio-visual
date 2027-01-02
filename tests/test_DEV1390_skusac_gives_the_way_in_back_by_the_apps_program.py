"""DEV-1390 — a card that took Tester's person the way into the app: the app's own program that made Tester's accounts
valid before the first card runs again, and only when it does not bring the way in back, the administrator's turn.

02.01.2027, Orthodox Register 0.4.0 on NEX Studio Visual 6.19.0: the card „Kým je vo vedení jediný schválený člen,
Prehľad na to upozorňuje“ took the person out of the management. The administrator's turn (DEV-1385) pressed „Pridať
člena“ and added it back, but the membership waited for the management's approval — the way in stayed closed and the
run ended after 39 of 103 cards. At the run's start the same account had got in: the app's program
(docs/specs/uat/tester_accounts.py) approves the membership the deployment's way.
"""

from __future__ import annotations

from backend.db.models.skusac import DONE as RUN_DONE
from backend.db.models.uat_check import TESTED
from backend.services import uat_guide
from backend.services.skusac import accounts
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_DEV980_skusac_tries_the_cards import wired  # noqa: F401 — the fixture is used by name
from tests.test_DEV1385_skusac_gives_its_account_the_way_in_back import (
    _arrange,
    _faults,
    _results,
    _run,
    _Taking,
    _turns,
)
from tests.test_uat_checks import DETAIL, ISDOC

PROGRAM = "print('Kontá Testera sú platné.')\n".encode()


def _program(monkeypatch, *, gives_back=True, fails=False) -> list:
    """The app has its program in the verified commit; each run of it is noted, and it lets the person in again —
    unless it fails or does not (*gives_back*). The program's first run, at the run's start, never does: the person is
    not locked then."""
    runs: list = []
    original = uat_guide.repo_file

    def repo_file(repo, sha, rel):
        return PROGRAM if rel == accounts.PREPARE_PROGRAM else original(repo, sha, rel)

    def prepare(folder, run_accounts, program):
        runs.append((program, list(run_accounts.usernames)))
        if len(runs) > 1 and fails:
            raise accounts.AccountsUnavailable("program aplikácie docs/specs/uat/tester_accounts.py zlyhal: x")
        if len(runs) > 1 and gives_back:
            _Taking.locked = False
        return "Kontá Testera sú platné."

    monkeypatch.setattr(uat_guide, "repo_file", repo_file)
    monkeypatch.setattr(accounts, "prepare", prepare)
    return runs


def test_the_apps_program_gives_the_way_in_back_without_a_turn(wired, monkeypatch) -> None:  # noqa: F811
    _arrange(wired, monkeypatch, gives_back=False)
    runs = _program(monkeypatch)

    run = _run(wired, "works")

    assert (run.status, run.error) == (RUN_DONE, None)
    assert _turns(wired) == [DETAIL, ISDOC], "the app's program gave the way in back — no administrator's turn"
    assert len(runs) == 2, "once before the first card, once after the card that took the way in"
    assert runs[1][0] == PROGRAM, "the same program of the verified commit"
    assert {item: r.outcome for item, r in _results(wired.db, run).items()} == {DETAIL: TESTED, ISDOC: TESTED}
    assert _faults(wired.db) == []


def test_a_program_that_leaves_the_way_in_closed_is_followed_by_the_turn(wired, monkeypatch) -> None:  # noqa: F811
    _arrange(wired, monkeypatch)
    runs = _program(monkeypatch, gives_back=False)

    run = _run(wired, "works")

    assert (run.status, run.error) == (RUN_DONE, None)
    assert _turns(wired) == [DETAIL, "give back", ISDOC], "the turn once the program did not bring the way in back"
    assert len(runs) == 2
    assert _faults(wired.db) == []


def test_a_program_that_fails_is_followed_by_the_turn(wired, monkeypatch) -> None:  # noqa: F811
    _arrange(wired, monkeypatch)
    runs = _program(monkeypatch, fails=True)

    run = _run(wired, "works")

    assert (run.status, run.error) == (RUN_DONE, None)
    assert _turns(wired) == [DETAIL, "give back", ISDOC], "a failed program is not the run's end — the turn follows"
    assert len(runs) == 2


def test_a_card_that_keeps_the_way_in_does_not_run_the_program_again(wired, monkeypatch) -> None:  # noqa: F811
    _arrange(wired, monkeypatch, takes=None)
    runs = _program(monkeypatch)

    run = _run(wired, "works")

    assert (run.status, run.error) == (RUN_DONE, None)
    assert _turns(wired) == [DETAIL, ISDOC]
    assert len(runs) == 1, "only before the first card"


def test_a_person_locked_out_at_the_start_gets_the_turn_not_the_program_again(wired, monkeypatch) -> None:  # noqa: F811
    _arrange(wired, monkeypatch, takes=None, locked=True)
    runs = _program(monkeypatch)

    run = _run(wired, "works")

    assert (run.status, run.error) == (RUN_DONE, None)
    assert _turns(wired) == ["give back", DETAIL, ISDOC], "the program has just run before the first card"
    assert len(runs) == 1
