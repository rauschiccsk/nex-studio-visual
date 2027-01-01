"""DEV-1331 — the facts the rule sorts a card by come from the acceptance and the customer's latest run only, and a
decision the rule could not make alone is laid over its verdict (:mod:`backend.services.uat_card_decisions`).

The world is MÁGERSTAV's UAT of DEV-1325: 0.3.0 on UAT (the card EXPORT) carrying 0.2.0 (DETAIL and ISDOC).
"""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

from backend.db.models.projects import Project
from backend.db.models.skusac import BROKEN as SKUSAC_BROKEN
from backend.db.models.skusac import (
    DONE,
    HUMAN,
    REASON_DATA,
    REASON_JUDGEMENT,
    REASON_OTHER,
    REASON_TIME,
    RUNNING,
    UNFINISHED,
    SkusacResult,
    SkusacRun,
)
from backend.db.models.skusac import TESTED as SKUSAC_TESTED
from backend.db.models.uat_card_decision import BY_AGENT, BY_PERSON, BY_RULE, UatCardDecision
from backend.db.models.uat_check import BROKEN, POSTPONED, TESTED, UatCheck
from backend.services import uat_card_decisions, uat_guide, uat_triage
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_DEV995_the_version_on_uat_and_the_cards_carried_into_it import ARRIVED, DETAIL, EXPORT, ISDOC
from tests.test_DEV1325_a_removed_card_is_not_carried import _world


class _Ctx:
    def __init__(self, db):
        self.db = db

    def __enter__(self):
        return self.db

    def __exit__(self, *exc):
        return False


def _run(db, customer, version, results, *, hours=1, status=DONE) -> SkusacRun:
    """A run of Tester UAT on *version* *hours* after 0.3.0 came, with *results*: ``(card, outcome, reason, more)``."""
    at = ARRIVED + timedelta(hours=hours)
    run = SkusacRun(
        customer_id=customer.id,
        version_id=version.id,
        status=status,
        cards=[card for card, *_ in results],
        created_at=at,
    )
    db.add(run)
    db.flush()
    for n, (card, outcome, reason, *more) in enumerate(results):
        if outcome is None:
            continue
        db.add(
            SkusacResult(
                run_id=run.id,
                item=card,
                outcome=outcome,
                reason=reason,
                said=f"Tester o karte {card}.",
                created_at=at + timedelta(minutes=n),
                **(more[0] if more else {}),
            )
        )
    db.flush()
    return run


def _record(db, customer, version, card, status, *, by=None, note=None, result=None) -> None:
    db.add(
        UatCheck(
            customer_id=customer.id,
            version_id=version.id,
            item=card,
            status=status,
            note=note,
            checked_by=by,
            skusac_result_id=result,
            updated_at=ARRIVED + timedelta(hours=5),
        )
    )
    db.flush()


def _sorted(db, customer) -> dict[str, tuple]:
    found = uat_card_decisions.triage(db, customer, db.get(Project, customer.project_id), "0.3.0")
    return {card.facts.item: (card.verdict.group, card.verdict.rule, card.decided_by, card.confirmed) for card in found}


def test_each_card_is_sorted_by_its_result_in_the_latest_run_with_the_version_it_is_in(project) -> None:  # noqa: F811
    db, customer, v020, v030 = _world(project, later_020=None)
    run = _run(
        db,
        customer,
        v030,
        [(EXPORT, HUMAN, REASON_DATA), (DETAIL, UNFINISHED, REASON_TIME), (ISDOC, SKUSAC_TESTED, None)],
    )
    tried = db.query(SkusacResult).filter_by(run_id=run.id, item=ISDOC).one()
    _record(db, customer, v020, ISDOC, TESTED, result=tried.id)

    assert _sorted(db, customer) == {
        f"0.3.0: {EXPORT}": (2, uat_triage.RULE_PREPARATION, BY_RULE, False),
        f"0.2.0: {DETAIL}": (5, uat_triage.RULE_OUT_OF_TIME, BY_RULE, False),
    }
    facts = {
        f.title: f for f in uat_card_decisions.card_facts(db, customer, db.get(Project, customer.project_id), "0.3.0")
    }
    assert (facts[DETAIL].version_id, facts[DETAIL].run_id) == (v020.id, run.id)
    assert facts[DETAIL].steps == ("Otvor zoznam faktúr.", "Klikni na faktúru EMOS."), "the guide's steps for the agent"
    assert facts[DETAIL].expected == ("Detail sa otvorí aj s PDF.",)


def test_only_the_latest_run_counts_nothing_back_in_time(project) -> None:  # noqa: F811
    db, customer, _v020, v030 = _world(project, later_020=None)
    _run(db, customer, v030, [(EXPORT, HUMAN, REASON_DATA), (DETAIL, HUMAN, REASON_DATA)], hours=1)
    _run(db, customer, v030, [(EXPORT, HUMAN, REASON_JUDGEMENT)], hours=2)

    assert _sorted(db, customer) == {f"0.3.0: {EXPORT}": (3, uat_triage.RULE_JUDGEMENT, BY_RULE, False)}


def test_a_card_of_the_version_on_uat_carried_under_the_same_title_gets_the_result_once(project) -> None:  # noqa: F811
    """The run tries the card once, as the version on UAT's (``runner.cards_to_try``) — so it is that card's result."""

    def also_detail(root) -> dict[str, str]:
        guide = f"# Návod na skúšku v UAT\n\n## {EXPORT}\n1. Klikni Export.\n\n## {DETAIL}\n1. Otvor detail.\n"
        return {uat_guide.relative_path("0.3.0"): guide}

    db, customer, _v020, v030 = _world(project, later_020=also_detail)
    _run(db, customer, v030, [(EXPORT, SKUSAC_TESTED, None), (DETAIL, HUMAN, REASON_DATA)])

    assert _sorted(db, customer) == {f"0.3.0: {DETAIL}": (2, uat_triage.RULE_PREPARATION, BY_RULE, False)}


def test_a_card_the_live_run_still_tries_is_not_sorted(project) -> None:  # noqa: F811
    db, customer, v020, v030 = _world(project, later_020=None)
    earlier = _run(db, customer, v030, [(DETAIL, SKUSAC_BROKEN, None)], hours=1)
    broken = db.query(SkusacResult).filter_by(run_id=earlier.id).one()
    _record(db, customer, v020, DETAIL, BROKEN, result=broken.id)
    _run(db, customer, v030, [(EXPORT, HUMAN, REASON_DATA), (DETAIL, None, None)], hours=2, status=RUNNING)

    assert _sorted(db, customer) == {f"0.3.0: {EXPORT}": (2, uat_triage.RULE_PREPARATION, BY_RULE, False)}


def test_the_acceptance_gives_a_persons_nefunguje_and_postponement(project) -> None:  # noqa: F811
    db, customer, v020, v030 = _world(project, later_020=None)
    _, _root, owner, *_rest = project
    _run(db, customer, v030, [(DETAIL, UNFINISHED, REASON_TIME)])
    _record(db, customer, v020, DETAIL, BROKEN, by=owner.id, note="PDF sa neotvorí.")
    _record(db, customer, v030, EXPORT, POSTPONED, by=owner.id, note="Zákazník CSV zatiaľ nechce")

    found = uat_card_decisions.triage(db, customer, db.get(Project, customer.project_id), "0.3.0")

    assert {c.facts.item: (c.verdict.group, c.verdict.rule) for c in found} == {
        f"0.2.0: {DETAIL}": (1, uat_triage.RULE_PERSON_BROKEN),
        f"0.3.0: {EXPORT}": (4, uat_triage.RULE_POSTPONED),
    }
    assert found[1].verdict.why == "Skúšku odložil človek: Zákazník CSV zatiaľ nechce."


def test_a_card_the_run_tried_that_no_guide_in_uat_has_is_the_cockpits(project) -> None:  # noqa: F811
    db, customer, _v020, v030 = _world(project, later_020=None)
    _run(db, customer, v030, [(EXPORT, SKUSAC_TESTED, None), ("Import z Pohody", HUMAN, REASON_DATA)])

    assert _sorted(db, customer) == {
        "0.3.0: Import z Pohody": (5, uat_triage.RULE_NOT_IN_GUIDE, BY_RULE, False),
    }


def test_a_card_of_an_earlier_guide_in_uat_the_run_tried_is_not_sorted_at_all(project) -> None:  # noqa: F811
    # Tester tried a card of 0.1.1, accepted already: its guide is in the code in UAT, so the cockpit did not try a card
    # no guide has; not in the acceptance, it is not sorted. NEX Dualbook 0.8.5 at ICC, 01.01.2027: 34 such cards,
    # green ones too, were the cockpit's fault. A card no guide has stays the cockpit's.
    printing = "Tlač faktúry"
    earlier = {uat_guide.relative_path("0.1.1"): f"# Návod na skúšku v UAT\n\n## {printing}\n1. Klikni Tlač.\n"}
    db, customer, _v020, v030 = _world(project, later_020=lambda root: earlier)
    _run(
        db,
        customer,
        v030,
        [(EXPORT, SKUSAC_TESTED, None), (printing, SKUSAC_TESTED, None), ("Import z Pohody", HUMAN, REASON_DATA)],
    )

    assert _sorted(db, customer) == {
        "0.3.0: Import z Pohody": (5, uat_triage.RULE_NOT_IN_GUIDE, BY_RULE, False),
    }


# --- the decisions the rule could not make alone ---------------------------------------------------------------------


def _decision(db, customer, version, run, card, group, decided_by, *, confirmed=None, why="Preto.", reason=None):
    db.add(
        UatCardDecision(
            customer_id=customer.id,
            version_id=version.id,
            item=card,
            run_id=run.id,
            group=group,
            rule=uat_triage.RULE_AGENT if decided_by == BY_AGENT else "moved",
            why=why,
            decided_by=decided_by,
            confirmed_at=confirmed,
            override_reason=reason,
        )
    )
    db.flush()


def test_an_old_result_waits_for_the_agent_and_then_carries_its_unconfirmed_verdict(project) -> None:  # noqa: F811
    db, customer, _v020, v030 = _world(project, later_020=None)
    run = _run(db, customer, v030, [(EXPORT, HUMAN, REASON_OTHER)])

    assert _sorted(db, customer) == {f"0.3.0: {EXPORT}": (None, uat_triage.RULE_OLD_RESULT, BY_AGENT, False)}

    _decision(db, customer, v030, run, EXPORT, 2, BY_AGENT, why="Chýba súbor CSV na porovnanie.")

    assert _sorted(db, customer) == {f"0.3.0: {EXPORT}": (2, uat_triage.RULE_AGENT, BY_AGENT, False)}


def test_the_agents_verdict_never_overrules_the_rule(project) -> None:  # noqa: F811
    db, customer, _v020, v030 = _world(project, later_020=None)
    run = _run(db, customer, v030, [(EXPORT, HUMAN, REASON_DATA)])
    _decision(db, customer, v030, run, EXPORT, 5, BY_AGENT)

    assert _sorted(db, customer) == {f"0.3.0: {EXPORT}": (2, uat_triage.RULE_PREPARATION, BY_RULE, False)}


def test_a_persons_choice_for_the_run_comes_first_and_an_older_runs_does_not(project) -> None:  # noqa: F811
    db, customer, _v020, v030 = _world(project, later_020=None)
    older = _run(db, customer, v030, [(EXPORT, HUMAN, REASON_DATA)], hours=1)
    _decision(db, customer, v030, older, EXPORT, 4, BY_PERSON, confirmed=ARRIVED, reason="Zákazník CSV nechce.")
    run = _run(db, customer, v030, [(EXPORT, HUMAN, REASON_DATA)], hours=2)

    assert _sorted(db, customer) == {f"0.3.0: {EXPORT}": (2, uat_triage.RULE_PREPARATION, BY_RULE, False)}

    _decision(db, customer, v030, run, EXPORT, 4, BY_PERSON, confirmed=ARRIVED, reason="Zákazník CSV nechce.")

    assert _sorted(db, customer) == {f"0.3.0: {EXPORT}": (4, "moved", BY_PERSON, True)}


def test_a_confirmed_rule_verdict_is_confirmed_only_while_the_rule_still_says_it(project) -> None:  # noqa: F811
    db, customer, _v020, v030 = _world(project, later_020=None)
    run = _run(db, customer, v030, [(EXPORT, HUMAN, REASON_DATA)])
    db.add(
        UatCardDecision(
            customer_id=customer.id,
            version_id=v030.id,
            item=EXPORT,
            run_id=run.id,
            group=2,
            rule=uat_triage.RULE_PREPARATION,
            why=uat_triage.WHY_PREPARATION,
            decided_by=BY_RULE,
            confirmed_at=ARRIVED,
        )
    )
    db.flush()

    assert _sorted(db, customer) == {f"0.3.0: {EXPORT}": (2, uat_triage.RULE_PREPARATION, BY_RULE, True)}


# --- at the end of a run ---------------------------------------------------------------------------------------------


def _heard(caplog, monkeypatch) -> None:
    """``backend.main`` stops the ``backend`` logger at its own handler; caplog listens on the root (test_build_db)."""
    monkeypatch.setattr(logging.getLogger("backend"), "propagate", True)
    caplog.set_level(logging.INFO, logger=uat_card_decisions.__name__)


def test_the_end_of_a_run_sorts_its_cards_and_an_older_run_sorts_nothing(project, caplog, monkeypatch) -> None:  # noqa: F811
    db, customer, _v020, v030 = _world(project, later_020=None)
    older = _run(db, customer, v030, [(EXPORT, HUMAN, REASON_DATA)], hours=1)
    run = _run(db, customer, v030, [(EXPORT, HUMAN, REASON_DATA), (DETAIL, UNFINISHED, REASON_TIME)], hours=2)
    _heard(caplog, monkeypatch)

    asyncio.run(uat_card_decisions.settle_run(older.id, lambda: _Ctx(db)))
    asyncio.run(uat_card_decisions.settle_run(run.id, lambda: _Ctx(db)))

    said = [r.getMessage() for r in caplog.records if "sorted its cards" in r.getMessage()]
    assert said == [f"skusac: run {run.id} sorted its cards into groups {{2: 1, 5: 1}}"]


def test_a_sorting_that_fails_does_not_fail_the_run(project, caplog, monkeypatch) -> None:  # noqa: F811
    def broken():
        raise RuntimeError("no database")

    _heard(caplog, monkeypatch)

    asyncio.run(uat_card_decisions.settle_run(_world(project, later_020=None)[3].id, broken))

    assert any("could not be sorted" in r.getMessage() for r in caplog.records)
