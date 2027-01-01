"""DEV-1331 — „Vyskúša sa v PROD“: the Manažér marks a card that cannot be tried in UAT for a thing outside the app
(group 4), and only such a card, always with why; it stops holding the acceptance and is tried at the deployment to
PROD for that customer and version, where a „Nefunguje“ files a ticket. It can be taken back before the acceptance.
Cards of the app's fault and of missing preparation hold the acceptance as before (:mod:`backend.services.
uat_prod_moves`, :class:`backend.services.uat_checks.MovedToProd`).

Director 01.01.2027: „ok“ to: „Manažér smie kartu, ktorá v UAT nejde vyskúšať pre vec mimo aplikácie (skupina 4), a len
takú, označiť ‚Vyskúša sa v PROD‘, vždy s dôvodom; karta sa presunie medzi skúšky pri nasadení do PROD, tam sa naozaj
vyskúša a pri zlyhaní z nej vznikne tiket; nefunkčné karty a karty s chýbajúcou prípravou blokujú akceptáciu ďalej“.

The world is MÁGERSTAV's UAT of DEV-1325: 0.3.0 on UAT (the card EXPORT) carrying 0.2.0 (DETAIL and ISDOC).
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from backend.db.models.deploy import DeployEvent
from backend.db.models.journeys import KIND_CHANGE_APP, Journey
from backend.db.models.projects import Project
from backend.db.models.skusac import BROKEN as SKUSAC_BROKEN
from backend.db.models.skusac import (
    HUMAN,
    REASON_DATA,
    REASON_JUDGEMENT,
    REASON_OTHER,
    REASON_OUTSIDE,
    REASON_TIME,
    UNFINISHED,
    SkusacResult,
)
from backend.db.models.skusac import TESTED as SKUSAC_TESTED
from backend.db.models.uat_card_decision import BY_AGENT, UatCardDecision
from backend.db.models.uat_check import BROKEN, TESTED, TICKET_BROKEN, UatTicket
from backend.db.models.uat_prod_move import UatProdMove
from backend.services import journeys, plane_tickets, uat_checks, uat_prod_moves, uat_triage
from backend.services.skusac import runner
from backend.tests.fake_plane import FakePlane, gateway_for
from tests.test_dedo_proposal_before_the_work_starts import _bearer
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_DEV769_a_uat_tester_only_tries_uat import _signed_in_for_real, _tester
from tests.test_DEV995_the_version_on_uat_and_the_cards_carried_into_it import ARRIVED, DETAIL, EXPORT, ISDOC
from tests.test_DEV1325_a_removed_card_is_not_carried import _world
from tests.test_DEV1331_the_latest_run_is_sorted import _record, _run

WHY = "Import z banky potrebuje ostré prihlásenie do banky, ktoré UAT nemá."


def _tried(project, export=(HUMAN, REASON_OUTSIDE)):  # noqa: F811
    """After a run: DETAIL and ISDOC work, EXPORT did not pass as *export* says."""
    db, customer, v020, v030 = _world(project, later_020=None)
    run = _run(
        db,
        customer,
        v030,
        [(EXPORT, *export), (DETAIL, SKUSAC_TESTED, None), (ISDOC, SKUSAC_TESTED, None)],
    )
    for card in (DETAIL, ISDOC):
        tried = db.query(SkusacResult).filter_by(run_id=run.id, item=card).one()
        _record(db, customer, v020, card, TESTED, result=tried.id)
    if export[0] == SKUSAC_BROKEN:
        broken = db.query(SkusacResult).filter_by(run_id=run.id, item=EXPORT).one()
        _record(db, customer, v030, EXPORT, BROKEN, result=broken.id)
    return db, customer, v020, v030, run


def _move(client, customer, item=EXPORT, reason=WHY, version="0.3.0"):
    return client.put(
        f"/api/v1/customers/{customer.id}/uat-checks/to-prod",
        json={"version_number": version, "item": item, "reason": reason},
    )


def _back(client, customer, item=EXPORT, version="0.3.0"):
    return client.delete(
        f"/api/v1/customers/{customer.id}/uat-checks/to-prod", params={"version": version, "item": item}
    )


def _refusal(db, customer) -> str | None:
    found = uat_checks.acceptance_progress(db, customer, db.get(Project, customer.project_id), "0.3.0")
    return uat_checks.acceptance_refusal(found)


def _event(db, customer, version, environment, event_type, hours=3) -> None:
    db.add(
        DeployEvent(
            customer_id=customer.id,
            project_id=customer.project_id,
            version_number=version,
            environment=environment,
            event_type=event_type,
            status="ok",
            finished_at=ARRIVED + timedelta(hours=hours),
        )
    )
    db.flush()


# ── the mark ─────────────────────────────────────────────────────────────────────────────────────────────────────────


def test_a_card_outside_the_app_marked_with_why_stops_holding_the_acceptance(client, project) -> None:  # noqa: F811
    db, customer, *_rest = _tried(project)
    owner = project[2]
    owner.first_name, owner.last_name = "Mária", "Manažérová"
    db.flush()
    assert _refusal(db, customer) is not None

    answer = _move(client, customer)

    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert EXPORT in body["at_deploy"] and EXPORT not in body["items"]
    assert [(m["item"], m["reason"], m["moved_by"]) for m in body["moved"]] == [(EXPORT, WHY, "Mária Manažérová")]
    assert body["triage"]["ready"] is True
    assert EXPORT not in {card["title"] for card in body["triage"]["cards"]}
    assert _refusal(db, customer) is None
    detail = uat_checks.acceptance_detail(
        uat_checks.acceptance_progress(db, customer, db.get(Project, customer.project_id), "0.3.0")
    )
    assert f"Vyskúša sa v PROD: 0.3.0: {EXPORT} ({WHY.rstrip('.')})." in detail


@pytest.mark.parametrize(
    ("export", "group"),
    [
        ((SKUSAC_BROKEN, None), 1),
        ((HUMAN, REASON_DATA), 2),
        ((HUMAN, REASON_JUDGEMENT), 3),
        ((UNFINISHED, REASON_TIME), 5),
    ],
    ids=["a fault of the app", "missing preparation", "a person's test", "a fault of the cockpit"],
)
def test_only_a_card_outside_the_app_may_be_marked(client, project, export, group) -> None:  # noqa: F811
    db, customer, *_rest = _tried(project, export)

    answer = _move(client, customer)

    assert (answer.status_code, answer.json()["detail"]) == (422, uat_prod_moves.ONLY_OUTSIDE)
    assert db.query(UatProdMove).count() == 0
    assert _refusal(db, customer) is not None, f"a card of group {group} holds the acceptance"


def test_the_mark_needs_why(client, project) -> None:  # noqa: F811
    db, customer, *_rest = _tried(project)

    answer = _move(client, customer, reason="   ")

    assert (answer.status_code, answer.json()["detail"]) == (422, uat_prod_moves.MOVE_WITHOUT_WHY)
    assert db.query(UatProdMove).count() == 0


def test_the_agents_group_outside_the_app_is_confirmed_before_the_mark(client, project) -> None:  # noqa: F811
    db, customer, _v020, v030, run = _tried(project, (HUMAN, REASON_OTHER))
    db.add(
        UatCardDecision(
            customer_id=customer.id,
            version_id=v030.id,
            item=EXPORT,
            run_id=run.id,
            group=uat_triage.GROUP_OUTSIDE,
            rule=uat_triage.RULE_AGENT,
            why="Export ide do banky.",
            decided_by=BY_AGENT,
        )
    )
    db.flush()

    refused = _move(client, customer)
    client.put(
        f"/api/v1/customers/{customer.id}/uat-checks/group",
        json={"version_number": "0.3.0", "item": EXPORT, "group": None, "reason": None},
    )
    moved = _move(client, customer)

    assert (refused.status_code, refused.json()["detail"]) == (422, uat_prod_moves.CONFIRM_FIRST)
    assert moved.status_code == 200, moved.text


def test_the_mark_can_be_taken_back_before_the_acceptance(client, project) -> None:  # noqa: F811
    db, customer, *_rest = _tried(project)
    _move(client, customer)

    answer = _back(client, customer)

    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert (body["moved"], EXPORT in body["items"], EXPORT in body["at_deploy"]) == ([], True, False)
    (card,) = [c for c in body["triage"]["cards"] if c["title"] == EXPORT]
    assert card["group"] == uat_triage.GROUP_OUTSIDE
    assert _refusal(db, customer) is not None


def test_after_the_acceptance_the_mark_stays(client, project) -> None:  # noqa: F811
    db, customer, *_rest = _tried(project)
    _move(client, customer)
    _event(db, customer, "0.3.0", "uat", "accept")

    answer = _back(client, customer)

    assert (answer.status_code, answer.json()["detail"]) == (422, uat_prod_moves.ACCEPTED_ALREADY)
    assert db.query(UatProdMove).count() == 1


def test_after_the_acceptance_a_card_is_not_marked(client, project) -> None:  # noqa: F811
    db, customer, *_rest = _tried(project)
    _event(db, customer, "0.3.0", "uat", "accept")

    answer = _move(client, customer)

    assert (answer.status_code, answer.json()["detail"]) == (422, uat_prod_moves.ACCEPTED_ALREADY)
    assert db.query(UatProdMove).count() == 0


def test_tester_uat_does_not_try_a_card_marked_for_prod(client, project) -> None:  # noqa: F811
    db, customer, _v020, v030, _run_ = _tried(project)
    _move(client, customer)

    assert EXPORT not in [s.title for s in runner.cards_to_try(db, customer, v030).sections]


def test_a_uat_tester_may_not_mark(client, project, db_session) -> None:  # noqa: F811
    db, customer, *_rest = _tried(project)
    tester = _tester(db_session)
    _signed_in_for_real()

    answer = client.put(
        f"/api/v1/customers/{customer.id}/uat-checks/to-prod",
        json={"version_number": "0.3.0", "item": EXPORT, "reason": WHY},
        headers=_bearer(tester),
    )

    assert answer.status_code == 403
    assert db.query(UatProdMove).count() == 0


# ── at the deployment to PROD ────────────────────────────────────────────────────────────────────────────────────────


@pytest.fixture
def plane(project, monkeypatch) -> FakePlane:  # noqa: F811
    fake = FakePlane()
    monkeypatch.setattr(plane_tickets, "gateway", lambda: gateway_for(fake))
    return fake


def _with_plane(db, customer, fake) -> None:
    project_row = db.get(Project, customer.project_id)
    project_row.plane_module_id = "m1"
    fake.modules += [{"id": "m1", "name": project_row.name}]
    db.flush()


def test_a_nefunguje_at_the_deployment_files_a_ticket_once(client, project, plane) -> None:  # noqa: F811
    db, customer, *_rest = _tried(project)
    owner = project[2]
    owner.first_name, owner.last_name = "Zoltán", "Rausch"
    _with_plane(db, customer, plane)
    _move(client, customer)
    _event(db, customer, "0.3.0", "uat", "accept")
    _event(db, customer, "0.3.0", "prod", "deploy", hours=4)

    answer = client.put(
        f"/api/v1/customers/{customer.id}/uat-checks",
        json={"version_number": "0.3.0", "item": EXPORT, "status": "broken", "note": "Banka export odmietla."},
    )

    assert answer.status_code == 200, answer.text
    (moved,) = answer.json()["moved"]
    (issue,) = plane.issues.values()
    assert issue["name"] == f"Nefunguje v PROD: {EXPORT}"
    assert "Banka export odmietla." in issue["description_html"] and WHY.rstrip(".") in issue["description_html"]
    (row,) = db.query(UatTicket).all()
    assert (row.kind, row.item, moved["ticket"]) == (TICKET_BROKEN, EXPORT, row.plane_identifier)

    again = client.put(
        f"/api/v1/customers/{customer.id}/uat-checks",
        json={"version_number": "0.3.0", "item": EXPORT, "status": "broken", "note": "Stále nie."},
    )
    assert again.json()["moved"][0]["ticket"] == row.plane_identifier
    assert len(plane.issues) == 1, "not a second ticket"


def test_the_journey_leads_to_the_card_at_the_deployment_until_its_result_is_in(client, project) -> None:  # noqa: F811
    db, customer, _v020, v030, _run_ = _tried(project)
    journey = Journey(user_id=project[2].id, kind=KIND_CHANGE_APP, project_id=v030.project_id, version_id=v030.id)
    db.add(journey)
    db.flush()
    _move(client, customer)
    _event(db, customer, "0.3.0", "uat", "accept")

    before = journeys.facts_of(db, journey)
    assert EXPORT in before.at_deploy

    _event(db, customer, "0.3.0", "prod", "deploy", hours=4)
    assert journeys.facts_of(db, journey).at_deploy_open == (EXPORT,)

    client.put(
        f"/api/v1/customers/{customer.id}/uat-checks",
        json={"version_number": "0.3.0", "item": EXPORT, "status": "tested", "note": None},
    )
    assert journeys.facts_of(db, journey).at_deploy_open == ()
