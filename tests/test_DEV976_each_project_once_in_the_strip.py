"""DEV-976 — the strip „Rozpracované“ shows each project once, at the one step its newest version stands at on its way
to PROD, and the project leaves the strip once that version runs on PROD.

28.12.2026 the Director, with NEX Manager 1.12.1 twice in the strip — „Skúška MÁGERSTAV s.r.o. · otestované 16 z 20“ and
„Skúška ICC s.r.o. · otestované 16 z 20“: „projekt nemôže mať súčasne niekoľko stavov, treba to prerobiť tak aby bola
absolútne jasné, že projekt v akom stave je, záložka projektu vždy bude zobrazený len raz a z horného pásiku zmizne po
nasadení do PROD.“ The strip had drawn every open build, every begun UAT test per customer and every journey on its
own; a version on UAT nobody had begun to test, and one accepted but not on PROD yet, it did not draw at all.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import update

from backend.db.models.customers import Customer
from backend.db.models.deploy import DeployEvent
from backend.db.models.foundation import User
from backend.db.models.pipeline import PipelineState
from backend.db.models.projects import Project
from backend.db.models.versions import Version
from backend.schemas.standing import STEP_BUILD, STEP_PROD_DEPLOY, STEP_UAT_DEPLOY, STEP_UAT_TEST
from backend.services import standing
from tests.test_a_change_that_cannot_be_tried_now_waits import MAIL, THEMES, _put, _world
from tests.test_delivered_tokens_statement import _as, project  # noqa: F401 — the fixture is used by name


def _at(day: int) -> datetime:
    return datetime(2026, 12, day, 9, 0, tzinfo=timezone.utc)


def _owner(db) -> User:
    suffix = uuid.uuid4().hex[:8]
    owner = User(username=f"u_{suffix}", email=f"{suffix}@t.sk", password_hash="x", role="ri")
    db.add(owner)
    db.flush()
    return owner


def _project(db, owner: User, name: str) -> Project:
    founded = Project(
        name=name,
        slug=f"p-{uuid.uuid4().hex[:8]}",
        type="standard",
        auth_mode="password",
        description="",
        created_by=owner.id,
    )
    db.add(founded)
    db.flush()
    return founded


def _version(db, app: Project, number: str, day: int, stage="done", status="done", flow="new_version") -> Version:
    version = Version(project_id=app.id, version_number=number, name=number, status="active", created_at=_at(day))
    db.add(version)
    db.flush()
    db.add(
        PipelineState(
            version_id=version.id,
            flow_type=flow,
            current_stage=stage,
            current_actor="auditor" if stage == "done" else "ai_agent",
            status=status,
            next_action="",
        )
    )
    db.flush()
    return version


def _customers(db, app: Project, *names: str) -> list[Customer]:
    customers = [Customer(project_id=app.id, name=name, slug=f"c{i}") for i, name in enumerate(names)]
    db.add_all(customers)
    db.flush()
    return customers


def _event(db, customer: Customer, number: str, environment: str, event_type="deploy") -> None:
    db.add(
        DeployEvent(
            customer_id=customer.id,
            project_id=customer.project_id,
            version_number=number,
            environment=environment,
            event_type=event_type,
            status="ok",
        )
    )
    db.flush()


def _tabs(db, owner: User) -> list[dict]:
    return [tab.model_dump(mode="json") for tab in standing.strip(db, owner)]


def _step(tab: dict) -> tuple:
    return (
        tab["project_name"],
        tab["version_number"],
        tab["step"],
        tab["customers_on_uat"],
        tab["customers_accepted"],
        tab["customer_name"],
        tab["tested"],
        tab["total"],
    )


def test_a_version_on_uat_at_five_customers_is_one_tab_that_counts_the_acceptances(db_session):
    db = db_session
    owner = _owner(db)
    manager = _project(db, owner, "NEX Manager")
    _version(db, manager, "1.12.0", 20)
    _version(db, manager, "1.12.1", 27, flow="fast_fix")
    customers = _customers(db, manager, "ANDROS s.r.o.", "ICC s.r.o.", "MÁGERSTAV s.r.o.", "SKIT o.z.", "TIBOR")
    for customer in customers:
        _event(db, customer, "1.9.0", "prod")
        _event(db, customer, "1.12.1", "uat")
    for customer in customers[:2]:
        _event(db, customer, "1.12.1", "uat", event_type="accept")

    assert [_step(t) for t in _tabs(db, owner)] == [("NEX Manager", "1.12.1", STEP_UAT_TEST, 5, 2, None, None, None)]


def test_accepted_everywhere_it_waits_for_prod_and_leaves_the_strip_once_it_runs_there(db_session):
    db = db_session
    owner = _owner(db)
    manager = _project(db, owner, "NEX Manager")
    _version(db, manager, "1.12.1", 27)
    icc, mager = _customers(db, manager, "ICC s.r.o.", "MÁGERSTAV s.r.o.")
    for customer in (icc, mager):
        _event(db, customer, "1.12.1", "uat")
        _event(db, customer, "1.12.1", "uat", event_type="accept")

    assert [_step(t) for t in _tabs(db, owner)] == [("NEX Manager", "1.12.1", STEP_PROD_DEPLOY, 2, 2, None, None, None)]

    _event(db, icc, "1.12.1", "prod")

    assert _tabs(db, owner) == []


def test_a_verified_version_on_no_uat_waits_for_its_deploy_there(db_session):
    db = db_session
    owner = _owner(db)
    archive = _project(db, owner, "NEX Archive")
    _version(db, archive, "0.2.1", 20)
    _version(db, archive, "0.2.2", 28)
    [icc] = _customers(db, archive, "ICC s.r.o.")
    _event(db, icc, "0.2.1", "uat")

    assert [_step(t) for t in _tabs(db, owner)] == [("NEX Archive", "0.2.2", STEP_UAT_DEPLOY, 0, 0, None, None, None)]


def test_the_newer_build_stands_for_the_project_not_the_older_version_on_uat(db_session):
    db = db_session
    owner = _owner(db)
    dualbook = _project(db, owner, "NEX DualBook")
    _version(db, dualbook, "0.8.1", 20)
    building = _version(db, dualbook, "0.8.2", 27, stage="verifikacia", status="agent_working")
    icc, mager = _customers(db, dualbook, "ICC s.r.o.", "MÁGERSTAV s.r.o.")
    _event(db, icc, "0.8.1", "uat")
    _event(db, mager, "0.8.1", "uat")

    [tab] = _tabs(db, owner)

    assert _step(tab) == ("NEX DualBook", "0.8.2", STEP_BUILD, 0, 0, None, None, None)
    assert (tab["build"]["version_id"], tab["build"]["stage"], tab["build"]["status"]) == (
        str(building.id),
        "verifikacia",
        "agent_working",
    )


def test_an_older_build_waiting_on_the_person_does_not_hide_behind_a_newer_version(db_session):
    db = db_session
    owner = _owner(db)
    inbox = _project(db, owner, "NEX Inbox")
    _version(db, inbox, "2.5.1", 25, stage="programovanie", status="awaiting_manazer", flow="fast_fix")
    _version(db, inbox, "2.6.0", 27, stage="programovanie", status="agent_working")

    [tab] = _tabs(db, owner)

    assert (tab["version_number"], tab["step"], tab["build"]["status"]) == ("2.5.1", STEP_BUILD, "awaiting_manazer")


def test_an_older_build_waiting_on_github_stays_behind_the_newer_version(db_session):
    db = db_session
    owner = _owner(db)
    inbox = _project(db, owner, "NEX Inbox")
    older = _version(db, inbox, "2.5.1", 25, stage="programovanie", status="awaiting_manazer", flow="fast_fix")
    db.execute(update(PipelineState).where(PipelineState.version_id == older.id).values(ci_pending_since=_at(25)))
    _version(db, inbox, "2.6.0", 27, stage="programovanie", status="agent_working")
    db.flush()
    other = _project(db, owner, "NEX DualBook")
    _version(db, other, "0.9.0", 26, stage="programovanie", status="agent_working")

    tab = next(t for t in _tabs(db, owner) if t["project_name"] == "NEX Inbox")

    assert (tab["version_number"], tab["build"]["status"]) == ("2.6.0", "agent_working")


def test_one_customer_names_itself_and_says_how_far_its_test_is(client, project):  # noqa: F811
    db, customer, _dualbook_customer = _world(project)
    _db, _root, owner, v010, v011, *_ = project
    for version, day in ((v010, 1), (v011, 5)):
        db.execute(update(Version).where(Version.id == version.id).values(created_at=_at(day)))
    db.execute(
        update(Version)
        .where(Version.project_id == customer.project_id, Version.version_number == "0.2.0")
        .values(created_at=_at(10))
    )
    db.flush()
    name = db.get(Project, customer.project_id).name

    not_begun = (name, "0.2.0", STEP_UAT_TEST, 1, 0, "MÁGERSTAV s.r.o.", None, None)
    assert [_step(t) for t in _tabs(db, owner)] == [not_begun]
    assert _tabs(db, owner)[0]["customer_id"] == str(customer.id)

    _put(client, customer, MAIL, "postponed", "Poštový server ešte nie je nastavený.")
    _put(client, customer, THEMES, "tested")

    assert [_step(t) for t in _tabs(db, owner)] == [(name, "0.2.0", STEP_UAT_TEST, 1, 0, "MÁGERSTAV s.r.o.", 1, 3)]


def test_the_projects_stand_in_the_order_their_versions_were_founded_and_one_on_prod_or_without_versions_is_not_there(
    db_session,
):
    db = db_session
    owner = _owner(db)
    later = _project(db, owner, "Shopping Assistant")
    _version(db, later, "0.1.0", 26, stage="programovanie", status="awaiting_manazer")
    earlier = _project(db, owner, "NEX Finance")
    _version(db, earlier, "0.7.0", 21)
    [mager] = _customers(db, earlier, "MÁGERSTAV s.r.o.")
    _event(db, mager, "0.7.0", "uat")
    released = _project(db, owner, "NEX Websites")
    _version(db, released, "1.3.0", 22)
    [icc] = _customers(db, released, "ICC s.r.o.")
    _event(db, icc, "1.3.0", "uat")
    _event(db, icc, "1.3.0", "uat", event_type="accept")
    _event(db, icc, "1.3.0", "prod")
    _project(db, owner, "Bez verzie")

    assert [(t["project_name"], t["step"]) for t in _tabs(db, owner)] == [
        ("NEX Finance", STEP_UAT_TEST),
        ("Shopping Assistant", STEP_BUILD),
    ]


def test_the_standing_gives_the_strip_and_no_longer_the_tests_one_by_one(client, db_session):
    db = db_session
    owner = _owner(db)
    finance = _project(db, owner, "NEX Finance")
    _version(db, finance, "0.7.0", 21)
    mager, icc = _customers(db, finance, "MÁGERSTAV s.r.o.", "ICC s.r.o.")
    _event(db, mager, "0.7.0", "uat")
    _event(db, icc, "0.7.0", "uat")
    _as(db, owner)

    response = client.get("/api/v1/standing")

    assert response.status_code == 200, response.text
    body = response.json()
    assert "uat_tests" not in body
    assert [(t["project_name"], t["step"], t["customers_on_uat"]) for t in body["strip"]] == [
        ("NEX Finance", STEP_UAT_TEST, 2)
    ]


def test_the_steps_the_screen_is_told_are_the_steps_the_standing_names():
    from typing import get_args

    from backend.schemas.standing import StripStep

    assert set(get_args(StripStep)) == {STEP_BUILD, STEP_UAT_DEPLOY, STEP_UAT_TEST, STEP_PROD_DEPLOY}
