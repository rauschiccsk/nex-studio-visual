"""DEV-1331 — the UAT page gets every card that did not pass after Tester UAT in its group, with why and its one step,
and a person confirms the agent's verdict or chooses another group (``GET /customers/{id}/uat-checks``,
``PUT /customers/{id}/uat-checks/group``, :func:`backend.services.uat_card_decisions.decide`).

The world is MÁGERSTAV's UAT of DEV-1325: 0.3.0 on UAT (the card EXPORT) carrying 0.2.0 (DETAIL and ISDOC).
"""

from __future__ import annotations

from backend.db.models.cockpit_fault import CockpitFault
from backend.db.models.skusac import BROKEN as SKUSAC_BROKEN
from backend.db.models.skusac import HUMAN, REASON_DATA, REASON_OTHER, REASON_TIME, UNFINISHED, SkusacResult
from backend.db.models.uat_card_decision import BY_AGENT, BY_PERSON, UatCardDecision
from backend.db.models.uat_check import BROKEN, TICKET_BROKEN, UatTicket
from backend.services import uat_card_decisions, uat_triage, vendor_report
from tests.test_dedo_proposal_before_the_work_starts import _bearer, _make_user
from tests.test_delivered_tokens_statement import _as, project  # noqa: F401 — the fixture is used by name
from tests.test_DEV769_a_uat_tester_only_tries_uat import _signed_in_for_real, _tester
from tests.test_DEV995_the_version_on_uat_and_the_cards_carried_into_it import DETAIL, EXPORT, ISDOC
from tests.test_DEV1325_a_removed_card_is_not_carried import _world
from tests.test_DEV1331_the_latest_run_is_sorted import _record, _run


def _checks(client, customer, version="0.3.0") -> dict:
    answer = client.get(f"/api/v1/customers/{customer.id}/uat-checks", params={"version": version})
    assert answer.status_code == 200, answer.text
    return answer.json()


def _cards(body) -> dict[str, dict]:
    return {card["title"]: card for card in body["triage"]["cards"]}


def _agent(db, customer, version, run, card, group, why="Agent: chýba faktúra na export.") -> UatCardDecision:
    row = UatCardDecision(
        customer_id=customer.id,
        version_id=version.id,
        item=card,
        run_id=run.id,
        group=group,
        rule=uat_triage.RULE_AGENT,
        why=why,
        decided_by=BY_AGENT,
    )
    db.add(row)
    db.flush()
    return row


def _decide(client, customer, item, group=None, reason=None, version="0.3.0"):
    return client.put(
        f"/api/v1/customers/{customer.id}/uat-checks/group",
        json={"version_number": version, "item": item, "group": group, "reason": reason},
    )


def _tried(project):  # noqa: F811
    """After a run: EXPORT left to the agent, DETAIL out of time (the cockpit's), ISDOC found broken by Tester."""
    db, customer, v020, v030 = _world(project, later_020=None)
    run = _run(
        db,
        customer,
        v030,
        [
            (EXPORT, HUMAN, REASON_OTHER),
            (DETAIL, UNFINISHED, REASON_TIME),
            (ISDOC, SKUSAC_BROKEN, None, {"ticket": "DEV-77"}),
        ],
    )
    broken = db.query(SkusacResult).filter_by(run_id=run.id, item=ISDOC).one()
    _record(db, customer, v020, ISDOC, BROKEN, result=broken.id)
    return db, customer, v020, v030, run


# ── the groups on the UAT page ───────────────────────────────────────────────────────────────────────────────────────


def test_the_version_on_uat_carries_every_card_in_its_group_with_why_and_its_step(client, project) -> None:  # noqa: F811
    db, customer, v020, _v030, _run_ = _tried(project)
    db.add(
        UatTicket(
            customer_id=customer.id,
            version_id=v020.id,
            item=ISDOC,
            plane_issue_id="issue-77",
            plane_identifier="DEV-77",
            kind=TICKET_BROKEN,
        )
    )
    vendor_report.enqueue(
        db, kind=uat_triage.RULE_OUT_OF_TIME, version_id=v020.id, card=DETAIL, title="Tester UAT: došiel čas", body="."
    )
    db.query(CockpitFault).one().vendor_ref = "NSV-5"
    db.flush()

    triage = _checks(client, customer)["triage"]
    cards = _cards({"triage": triage})

    assert (triage["version_number"], triage["run"], triage["ready"]) == ("0.3.0", "ended", False)
    assert triage["summary"].startswith("Po Testerovi UAT u zákazníka MÁGERSTAV: chyba NEX Studio Visual 1, ")
    assert {k: cards[EXPORT][k] for k in ("group", "label", "decided_by", "confirmed", "step", "may_decide")} == {
        "group": None,
        "label": "Posudzuje agent",
        "decided_by": "agent",
        "confirmed": False,
        "step": "agent",
        "may_decide": True,
    }
    assert cards[EXPORT]["said"] == "Kartu ešte posudzuje agent — nemusíš nič robiť, skupinu navrhne sám."
    assert (cards[DETAIL]["group"], cards[DETAIL]["label"], cards[DETAIL]["step"]) == (
        5,
        "Chyba NEX Studio Visual",
        "person",
    )
    assert cards[DETAIL]["why"] == uat_triage.WHY_OUT_OF_TIME
    assert cards[DETAIL]["fault"] == "NSV-5"
    assert cards[DETAIL]["said"].startswith("Problém NEX Studio Visual je nahlásený (NSV-5). Vyskúšaj kartu")
    assert (cards[DETAIL]["item"], cards[DETAIL]["version_number"]) == (f"0.2.0: {DETAIL}", "0.2.0")
    assert (cards[ISDOC]["group"], cards[ISDOC]["step"], cards[ISDOC]["tickets"]) == (1, "new_version", ["DEV-77"])
    assert cards[ISDOC]["said"] == "Založiť novú verziu s tiketom DEV-77 — chybu opraví."
    assert cards[ISDOC]["may_decide"] is False, "the rule's group is the rule's"
    assert [g["label"] for g in triage["groups"]] == [
        "Chyba aplikácie",
        "Chýba príprava",
        "Skúška pre človeka",
        "Mimo aplikácie",
        "Chyba NEX Studio Visual",
    ]


def test_an_earlier_version_the_uat_carries_has_no_sorting_of_its_own(client, project) -> None:  # noqa: F811
    _db, customer, *_rest = _tried(project)

    assert _checks(client, customer, "0.2.0")["triage"] is None


def test_the_missing_preparation_names_its_ticket(client, project) -> None:  # noqa: F811
    db, customer, _v020, v030 = _world(project, later_020=None)
    _run(db, customer, v030, [(EXPORT, HUMAN, REASON_DATA, {"ticket": "DEV-90"})])

    card = _cards(_checks(client, customer))[EXPORT]

    assert (card["group"], card["tickets"]) == (2, ["DEV-90"])
    assert (
        card["said"]
        == "Založiť novú verziu s tiketom „Chýba príprava v UAT“ DEV-90 — prípravu doplní jej skúšobná sada."
    )


# ── a person's decision ──────────────────────────────────────────────────────────────────────────────────────────────


def test_the_agents_verdict_waits_for_the_person_who_confirms_it(client, project) -> None:  # noqa: F811
    db, customer, _v020, v030, run = _tried(project)
    _, _root, owner, *_more = project
    verdict = _agent(db, customer, v030, run, EXPORT, 4)

    before = _cards(_checks(client, customer))[EXPORT]
    assert (before["group"], before["step"], before["confirmed"]) == (4, "confirm", False)
    assert before["said"] == "Agent navrhol skupinu „Mimo aplikácie“ — potvrď ju alebo vyber inú."

    answer = _decide(client, customer, EXPORT)

    assert answer.status_code == 200, answer.text
    after = _cards(answer.json())[EXPORT]
    assert (after["group"], after["decided_by"], after["confirmed"], after["step"]) == (4, "agent", True, "outside")
    db.refresh(verdict)
    assert (verdict.confirmed_by, verdict.confirmed_at is not None) == (owner.id, True)


def test_another_group_needs_why_and_is_the_persons(client, project) -> None:  # noqa: F811
    db, customer, _v020, v030, run = _tried(project)
    _agent(db, customer, v030, run, EXPORT, 4)

    refused = _decide(client, customer, EXPORT, group=3, reason="  ")
    assert refused.status_code == 422
    assert refused.json()["detail"] == uat_card_decisions.OTHER_GROUP_WITHOUT_WHY

    answer = _decide(client, customer, EXPORT, group=3, reason="Vzhľad exportu posúdi človek.")

    assert answer.status_code == 200, answer.text
    card = _cards(answer.json())[EXPORT]
    assert (card["group"], card["decided_by"], card["confirmed"], card["step"]) == (3, "person", True, "person")
    assert card["why"] == "Skupinu vybral človek: Vzhľad exportu posúdi človek."
    (row,) = db.query(UatCardDecision).filter_by(decided_by=BY_PERSON).all()
    assert (row.run_id, row.override_reason, row.confirmed_at is not None) == (
        run.id,
        "Vzhľad exportu posúdi človek.",
        True,
    )


def test_confirming_again_takes_back_the_persons_other_group(client, project) -> None:  # noqa: F811
    db, customer, _v020, v030, run = _tried(project)
    _agent(db, customer, v030, run, EXPORT, 4)
    _decide(client, customer, EXPORT, group=3, reason="Posúdi človek.")

    card = _cards(_decide(client, customer, EXPORT).json())[EXPORT]

    assert (card["group"], card["decided_by"], card["confirmed"]) == (4, "agent", True)
    assert db.query(UatCardDecision).filter_by(decided_by=BY_PERSON).count() == 0


def test_a_group_the_rule_gave_is_not_the_persons_to_change(client, project) -> None:  # noqa: F811
    _db, customer, *_rest = _tried(project)

    answer = _decide(client, customer, DETAIL, group=3, reason="Skúsim sám.", version="0.2.0")

    assert answer.status_code == 422
    assert answer.json()["detail"] == uat_card_decisions.NOT_THE_AGENTS


def test_nothing_to_confirm_before_the_agent_judged_but_a_group_can_be_chosen(client, project) -> None:  # noqa: F811
    _db, customer, *_rest = _tried(project)

    refused = _decide(client, customer, EXPORT)
    chosen = _decide(client, customer, EXPORT, group=2, reason="Chýba súbor CSV na porovnanie.")

    assert (refused.status_code, refused.json()["detail"]) == (422, uat_card_decisions.NOTHING_TO_CONFIRM)
    assert chosen.status_code == 200, chosen.text
    assert _cards(chosen.json())[EXPORT]["group"] == 2


def test_only_the_latest_run_is_decided(client, project) -> None:  # noqa: F811
    db, customer, _v020, v030 = _world(project, later_020=None)
    older = _run(db, customer, v030, [(EXPORT, HUMAN, REASON_OTHER)], hours=1)
    _agent(db, customer, v030, older, EXPORT, 4)
    _run(db, customer, v030, [(EXPORT, HUMAN, REASON_DATA)], hours=2)

    answer = _decide(client, customer, EXPORT)

    assert (answer.status_code, answer.json()["detail"]) == (422, uat_card_decisions.NOT_THE_AGENTS)


def test_a_person_who_chooses_the_cockpits_fault_reports_it_to_the_vendor(client, project) -> None:  # noqa: F811
    db, customer, _v020, v030, run = _tried(project)

    answer = _decide(client, customer, EXPORT, group=5, reason="Tester nevedel stlačiť tlačidlo, ktoré človek stlačí.")

    assert answer.status_code == 200, answer.text
    kinds = {f.kind for f in db.query(CockpitFault).all()}
    assert uat_triage.RULE_PERSON in kinds


def test_confirming_the_agents_cockpit_fault_reports_it_to_the_vendor(client, project) -> None:  # noqa: F811
    db, customer, _v020, v030, run = _tried(project)
    _agent(db, customer, v030, run, EXPORT, 5, why="Tester nevedel stlačiť tlačidlo.")

    _decide(client, customer, EXPORT)

    assert uat_triage.RULE_AGENT in {f.kind for f in db.query(CockpitFault).all()}


def test_only_the_projects_operators_decide(client, project, db_session) -> None:  # noqa: F811
    db, customer, _v020, v030, run = _tried(project)
    _agent(db, customer, v030, run, EXPORT, 4)

    _as(db, _make_user(db_session, role="shu"))
    stranger = _decide(client, customer, EXPORT)
    tester = _tester(db_session)
    _signed_in_for_real()
    refused = client.put(
        f"/api/v1/customers/{customer.id}/uat-checks/group",
        json={"version_number": "0.3.0", "item": EXPORT, "group": None, "reason": None},
        headers=_bearer(tester),
    )

    assert stranger.status_code in (403, 404)
    assert refused.status_code == 403
    assert db.query(UatCardDecision).filter(UatCardDecision.confirmed_at.isnot(None)).count() == 0
