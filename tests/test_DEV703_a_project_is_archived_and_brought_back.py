"""DEV-703 — a project that will not be developed for a long time is archived and brought back with one click.

09.12.2026 the Director: „Chcel by som niečo navrhnúť do kokpitu, aby sa dali označiť aplikácie, ktoré dlhšiu dobu
nebudeme vyvíjať. … aby zbytočne neskomplikovali nás zoznam aplikácii…“ — the project's own archived state, not an
account „Archive“: „Súhlasím“. Archived = not developed, not switched off: its owner stays, its installations stay on
the Inštalácie page, nothing is built on it until it is brought back.
"""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest

from backend.core.security import get_current_user
from backend.db.models.customers import Customer
from backend.db.models.foundation import User
from backend.db.models.pipeline import PipelineState
from backend.db.models.projects import Project
from backend.db.models.versions import Version
from backend.main import app
from backend.services import deploy_progress, installations, orchestrator, project_archive
from backend.services.orchestrator import OrchestratorConflict
from tests import founding


def _user(db, name: str = "z") -> User:
    user = User(username=f"{name}_{uuid.uuid4().hex[:6]}", email=f"{uuid.uuid4().hex[:6]}@t.sk", password_hash="x")
    user.role = "ri"
    db.add(user)
    db.flush()
    return user


def _project(db, owner: User) -> Project:
    project = Project(
        name="NEX ProductCatalogs",
        slug=f"nex-productcatalogs-{uuid.uuid4().hex[:6]}",
        type="standard",
        auth_mode="password",
        description="",
        created_by=owner.id,
    )
    db.add(project)
    db.flush()
    return project


def _version(db, project: Project, status: str, number: str = "0.1.1") -> Version:
    version = Version(project_id=project.id, version_number=number)
    db.add(version)
    db.flush()
    db.add(
        PipelineState(
            version_id=version.id,
            flow_type="new_version",
            current_stage="programovanie",
            current_actor="ai_agent",
            status=status,
            next_action="x",
        )
    )
    db.flush()
    return version


def _as(db, user: User) -> None:
    user_id = user.id
    app.dependency_overrides[get_current_user] = lambda: db.get(User, user_id)


@pytest.fixture(autouse=True)
def _no_deploys():
    deploy_progress._vycisti_vsetko()
    yield
    deploy_progress._vycisti_vsetko()
    app.dependency_overrides.pop(get_current_user, None)


def test_the_owner_archives_and_brings_back_the_project_as_it_was(client, db_session):
    owner = _user(db_session)
    project = _project(db_session, owner)
    version = _version(db_session, project, "awaiting_manazer")
    _as(db_session, owner)

    archived = client.post(f"/api/v1/projects/{project.id}/archive")
    db_session.expire_all()
    state_while = (db_session.get(Project, project.id).status, db_session.get(Project, project.id).created_by)
    restored = client.post(f"/api/v1/projects/{project.id}/restore")

    assert archived.status_code == 200 and archived.json() == {"archived": True, "refusal": None}
    assert state_while == ("archived", owner.id), "the owner stays"
    assert restored.status_code == 200 and restored.json() == {"archived": False, "refusal": None}
    db_session.expire_all()
    assert db_session.get(Project, project.id).status == "active"
    assert orchestrator._get_state(db_session, version.id).status == "awaiting_manazer", "the version as it was"


def test_a_project_is_not_archived_while_an_agent_works_on_it(client, db_session):
    owner = _user(db_session)
    project = _project(db_session, owner)
    _version(db_session, project, "agent_working", "0.2.0")
    _as(db_session, owner)

    shown = client.get(f"/api/v1/projects/{project.id}/archive").json()
    refused = client.post(f"/api/v1/projects/{project.id}/archive")
    patched = client.patch(f"/api/v1/projects/{project.id}", json={"status": "archived"})

    reason = "Na verzii 0.2.0 práve pracuje agent — archivovať projekt môžeš, keď práca skončí alebo ju pozastavíš."
    assert shown == {"archived": False, "refusal": reason}
    assert (refused.status_code, refused.json()["detail"]) == (409, reason)
    assert (patched.status_code, patched.json()["detail"]) == (409, reason), "PATCH is no way around the rule"
    db_session.expire_all()
    assert db_session.get(Project, project.id).status == "active"


def test_a_project_is_not_archived_while_one_of_its_installations_is_deployed(client, db_session):
    owner = _user(db_session)
    project = _project(db_session, owner)
    deploy_progress.zacni(Path("/opt/uat/mager") / project.slug)
    _as(db_session, owner)

    refused = client.post(f"/api/v1/projects/{project.id}/archive")

    assert (refused.status_code, refused.json()["detail"]) == (409, project_archive.DEPLOY_RUNS)


def test_a_deploy_of_another_project_does_not_hold_it():
    deploy_progress._vycisti_vsetko()
    deploy_progress.zacni(Path("/opt/uat/mager/nex-productcatalogs-other"))

    assert deploy_progress.runs_for_project("nex-productcatalogs") is False
    assert deploy_progress.runs_for_project("nex-productcatalogs-other") is True


def test_someone_else_neither_archives_nor_brings_it_back(client, db_session):
    owner, stranger = _user(db_session, "o"), _user(db_session, "s")
    project = _project(db_session, owner)
    _as(db_session, stranger)

    assert client.post(f"/api/v1/projects/{project.id}/archive").status_code in (403, 404)
    assert client.get(f"/api/v1/projects/{project.id}/archive").status_code in (403, 404)


def test_no_version_is_founded_on_an_archived_project(client, db_session):
    owner = _user(db_session)
    project = _project(db_session, owner)
    project.status = "archived"
    db_session.flush()
    _as(db_session, owner)

    # DEV-1329: neither the proposal nor the founding — of a new version or of a fast fix — works on it.
    asked = founding.ask(client, project.id)
    new = founding.found_directly(client, project.id, number="0.2.0")
    fix = founding.found_directly(client, project.id, number="0.1.1", kind=founding.FAST_FIX, work_kind="fix")

    told = (
        "Projekt NEX ProductCatalogs je archivovaný — nevyvíja sa. Ak na ňom chceš pracovať, vráť ho z archívu: "
        "Projekty → NEX ProductCatalogs → Vrátiť z archívu."
    )
    assert (asked.status_code, asked.json()["detail"]) == (409, told)
    assert (new.status_code, new.json()["detail"]) == (409, told)
    assert (fix.status_code, fix.json()["detail"]) == (409, told)


async def test_no_action_of_a_build_runs_on_an_archived_project(db_session):
    owner = _user(db_session)
    project = _project(db_session, owner)
    version = _version(db_session, project, "awaiting_manazer")
    project.status = "archived"
    db_session.flush()

    with pytest.raises(OrchestratorConflict, match="je archivovaný"):
        await orchestrator.apply_action(db_session, version_id=version.id, action="pokracovat", acting_user=owner)


async def test_a_turn_scheduled_before_the_archive_does_not_run(db_session, monkeypatch):
    owner = _user(db_session)
    project = _project(db_session, owner)
    version = _version(db_session, project, "agent_working")
    project.status = "archived"
    db_session.flush()

    async def _never(*_a, **_kw):
        raise AssertionError("an agent ran on an archived project")

    monkeypatch.setattr(orchestrator, "invoke_agent_with_parse_retry", _never)

    state = await orchestrator.run_dispatch(db_session, version.id)

    assert state.status == "paused" and "je archivovaný" in state.next_action


def test_the_installations_of_an_archived_project_stay_on_the_page_marked(db_session, monkeypatch):
    owner = _user(db_session)
    project = _project(db_session, owner)
    customer = Customer(project_id=project.id, name="MÁGERSTAV s.r.o.", slug="mager")
    db_session.add(customer)
    project.status = "archived"
    db_session.flush()
    monkeypatch.setattr(installations, "_environment", lambda db, c, p, env, managers: {"version": "0.1.1"})
    monkeypatch.setattr(installations.deploy, "manager_urls", lambda db, environment: {})

    groups = installations.list_installations(db_session, owner)

    [app_row] = [a for g in groups for a in g["apps"] if a["project_slug"] == project.slug]
    assert app_row["project_archived"] is True
