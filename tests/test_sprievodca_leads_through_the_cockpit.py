"""DEV-538 — Sprievodca in the cockpit: a journey from the idea to PROD, the step it stands on read from the records.

Director 28.11.2026: „…myšlienku Sprievodca čo sme urobili do našich aplikácii by sme uplatnili aj v kokpite“ — a new
application (Nápady with the Projektant, the application founded, Riadiace centrum, UAT) and a change of one (Nápady,
Nová verzia, Riadiace centrum, UAT); on leading all the way to PROD: „Súhlasím, je to vynikajúci nápad.“
"""

from __future__ import annotations

import uuid
from dataclasses import replace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.api.routes import journeys as journey_routes
from backend.core.security import get_current_user
from backend.db.models.deploy import DeployEvent
from backend.db.models.pipeline import PipelineState
from backend.db.models.versions import Version
from backend.db.session import get_db
from backend.schemas.version import VersionCreate
from backend.services import journeys, version_tickets
from backend.services import version as version_service
from backend.services.journeys import Facts, derive
from tests.test_ideas_end_in_a_project import PAID_BRIEF, _idea_with, _new_project, world  # noqa: F401
from tests.test_ideas_talk_without_a_project import ADDITION, _client, _user, answers  # noqa: F401

# ── the pure derivation ──────────────────────────────────────────────────────────────────────────────────────────────

NEW = Facts(kind="new_app")
VERSION_ID = uuid.UUID("11111111-2222-4333-8444-555555555555")
FOUNDED = replace(
    NEW,
    idea_id=None,
    idea_title="Orthodox Register",
    idea_state="founded",
    project_slug="orthodox-register",
    project_name="Orthodox Register",
    version_id=VERSION_ID,
    version_number="0.1.0",
    version_status="active",
)


def _at(facts: Facts) -> tuple:
    view = derive(facts)
    current = [step.key for step in view.steps if step.state == "current"]
    done = [step.key for step in view.steps if step.state == "done"]
    return view.current, current, len(done), view.waits, view.target.path if view.target else None


@pytest.mark.parametrize(
    ("facts", "expected"),
    [
        (NEW, ("napad", ["napad"], 0, "manazer", "/projektant")),
        (replace(NEW, idea_state="brief_ready"), ("aplikacia", ["aplikacia"], 1, "manazer", "/projektant")),
        (
            replace(FOUNDED, version_status="planned"),
            ("priprava", ["priprava"], 2, "manazer", f"/projects/orthodox-register/versions/{VERSION_ID}"),
        ),
        (
            replace(FOUNDED, stage="priprava", build_status="agent_working"),
            ("priprava", ["priprava"], 2, "agent", "/riadiace-centrum"),
        ),
        (
            replace(FOUNDED, stage="vizual", build_status="awaiting_manazer"),
            ("vizual", ["vizual"], 4, "manazer", "/riadiace-centrum"),
        ),
        (
            replace(FOUNDED, stage="programovanie", build_status="blocked"),
            ("programovanie", ["programovanie"], 5, "manazer", "/riadiace-centrum"),
        ),
        (
            replace(FOUNDED, stage="done", build_status="done", version_status="done"),
            ("uat", ["uat"], 7, "manazer", "/uat"),
        ),
        (replace(FOUNDED, version_status="done", uat_deployed=True), ("uat", ["uat"], 7, "manazer", "/uat")),
        (
            # DEV-1331: „Poradie nasadení“ stands before PROD — done when nothing must go to PROD first.
            replace(FOUNDED, version_status="done", uat_deployed=True, accepted=True),
            ("prod", ["prod"], 9, "manazer", "/prod"),
        ),
    ],
    ids=[
        "no idea",
        "brief ready",
        "version planned",
        "priprava working",
        "vizual waits",
        "blocked",
        "done",
        "on uat",
        "accepted",
    ],
)
def test_a_new_application_stands_where_its_records_say(facts, expected):
    assert _at(facts) == expected


def test_the_sentence_says_what_to_do_in_the_persons_words():
    assert derive(replace(NEW, idea_state="brief_ready")).sentence == (
        "Zadanie je hotové — klikni „Založiť projekt“ a aplikáciu vo formulári založ."
    )
    assert derive(replace(FOUNDED, stage="vizual", build_status="awaiting_manazer")).sentence == (
        "Pozri Vizuál v náhľade — schváľ ho alebo napíš, čo upraviť."
    )
    assert derive(replace(FOUNDED, stage="verifikacia", build_status="agent_working")).sentence == (
        "Audítor overuje verziu. Nemusíš nič robiť — ozvem sa, keď budeš na rade."
    )
    assert derive(replace(FOUNDED, version_status="done", uat_deployed=True)).sentence == (
        "Na záložke UAT spusti Testera UAT — vyskúša karty verzie sám; karty „Pre človeka“ vyskúšaj podľa ich "
        "popisu a keď všetko funguje, verziu akceptuj."
    )


def test_a_journey_in_prod_is_finished():
    view = derive(replace(FOUNDED, version_status="released", uat_deployed=True, accepted=True, prod_deployed=True))
    assert (view.finished, view.current, view.waits, view.target) == (True, None, None, None)
    assert view.sentence == "Hotovo — verzia 0.1.0 je v PROD."
    assert {step.state for step in view.steps} == {"done"}


def test_a_change_goes_through_a_new_version():
    change = Facts(kind="change_app", project_slug="nex-manager", project_name="NEX Manager")
    assert _at(change)[:2] == ("napad", ["napad"])
    assert derive(change).sentence == "Opíš Projektantovi, čo chceš v aplikácii NEX Manager zmeniť."
    assert _at(replace(change, idea_state="brief_ready"))[0] == "napad"
    added = replace(change, idea_state="added")
    assert _at(added) == ("nova_verzia", ["nova_verzia"], 1, "manazer", "/projects/nex-manager/versions/new")
    assert [step.label for step in derive(added).steps][:3] == ["Projektant", "Nová verzia", "Príprava"]


# ── the journey on the records ───────────────────────────────────────────────────────────────────────────────────────


def _api(db, user) -> TestClient:
    app = FastAPI()
    app.include_router(journey_routes.router, prefix="/api/v1")

    def _db():
        yield db

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_current_user] = lambda: user
    return TestClient(app)


def _deploy(db, project, number, environment, event_type="deploy"):
    from backend.db.models.customers import Customer

    customer = db.query(Customer).filter_by(project_id=project.id).first()
    if customer is None:
        customer = Customer(project_id=project.id, name="ICC", slug="icc", subdomain="icc")
        db.add(customer)
        db.flush()
    db.add(
        DeployEvent(
            customer_id=customer.id,
            project_id=project.id,
            version_number=number,
            environment=environment,
            event_type=event_type,
            status="ok",
        )
    )
    db.flush()


def test_a_new_application_from_the_idea_to_prod(world):  # noqa: F811
    db, me = world["db"], world["me"]
    api = _api(db, me)
    journey = api.post("/api/v1/journeys", json={"kind": "new_app"}).json()
    assert (journey["current"], journey["target"]["path"]) == ("napad", "/projektant")

    idea, (answer,) = _idea_with(world, PAID_BRIEF)
    linked = api.post(f"/api/v1/journeys/{journey['id']}/idea", json={"idea_id": idea["id"]}).json()
    assert (linked["current"], linked["title"]) == ("aplikacia", idea["title"])

    project = _new_project(db, me)
    _client(db, me).post(
        f"/api/v1/poradca/ideas/{idea['id']}/founded", json={"message_id": answer, "project_id": str(project.id)}
    )
    founded = api.get(f"/api/v1/journeys/{journey['id']}").json()
    version = db.query(Version).filter_by(project_id=project.id).one()
    assert (founded["current"], founded["project_id"], founded["version_id"]) == (
        "priprava",
        str(project.id),
        str(version.id),
    )
    assert founded["target"] == {
        "path": f"/projects/{project.slug}/versions/{version.id}",
        "label": "Otvoriť verziu 0.1.0",  # DEV-596
        "project_slug": project.slug,
        "project_name": project.name,
        "version_id": str(version.id),
        "version_number": "0.1.0",
    }

    version.status = "active"
    db.add(
        PipelineState(
            version_id=version.id,
            flow_type="new_version",
            current_stage="navrh",
            current_actor="ai_agent",
            status="awaiting_manazer",
        )
    )
    db.flush()
    assert api.get(f"/api/v1/journeys/{journey['id']}").json()["current"] == "navrh"

    state = db.query(PipelineState).filter_by(version_id=version.id).one()
    state.current_stage, state.status, version.status = "done", "done", "done"
    db.flush()
    assert api.get(f"/api/v1/journeys/{journey['id']}").json()["current"] == "uat"
    _deploy(db, project, "0.1.0", "uat")
    _deploy(db, project, "0.1.0", "uat", "accept")
    assert api.get(f"/api/v1/journeys/{journey['id']}").json()["current"] == "prod"
    _deploy(db, project, "0.1.0", "prod")

    # The list is asked first: the journey reaches PROD in that very call and drops out of it.
    assert api.get("/api/v1/journeys").json() == []
    done = api.get(f"/api/v1/journeys/{journey['id']}").json()
    assert done["finished"] is True


def test_a_change_puts_the_ideas_ticket_into_the_new_version(world, monkeypatch):  # noqa: F811
    db, me = world["db"], world["me"]
    project = _new_project(db, me, slug="nex-manager")
    api = _api(db, me)
    journey = api.post("/api/v1/journeys", json={"kind": "change_app", "project_id": str(project.id)}).json()
    idea, (answer,) = _idea_with(world, ADDITION)
    api.post(f"/api/v1/journeys/{journey['id']}/idea", json={"idea_id": idea["id"]})
    _client(db, me).post(f"/api/v1/poradca/ideas/{idea['id']}/added", json={"message_id": answer})
    assert api.get(f"/api/v1/journeys/{journey['id']}").json()["current"] == "nova_verzia"

    assigned = []
    monkeypatch.setattr(
        version_tickets,
        "assign",
        lambda db_, plane, project_, version, issue_id, user: assigned.append(issue_id) or (None, None),
    )
    version = version_service.create(db, project.id, VersionCreate(version_number="0.2.0"), me.id)
    db.flush()
    linked = api.post(f"/api/v1/journeys/{journey['id']}/version", json={"version_id": str(version.id)}).json()

    assert (linked["current"], linked["version_id"], linked["warnings"]) == ("priprava", str(version.id), [])
    assert len(assigned) == 1 and assigned[0]


def test_a_ticket_that_cannot_go_into_the_version_is_said_and_the_journey_goes_on(world, monkeypatch):  # noqa: F811
    db, me = world["db"], world["me"]
    project = _new_project(db, me, slug="nex-manager")
    api = _api(db, me)
    journey = api.post("/api/v1/journeys", json={"kind": "change_app", "project_id": str(project.id)}).json()
    idea, (answer,) = _idea_with(world, ADDITION)
    api.post(f"/api/v1/journeys/{journey['id']}/idea", json={"idea_id": idea["id"]})
    _client(db, me).post(f"/api/v1/poradca/ideas/{idea['id']}/added", json={"message_id": answer})

    def refuse(*_a, **_k):
        raise version_tickets.TicketRefused("Verzia 0.2.0 má schválenú Špecifikáciu.")

    monkeypatch.setattr(version_tickets, "assign", refuse)
    version = version_service.create(db, project.id, VersionCreate(version_number="0.2.0"), me.id)
    db.flush()
    linked = api.post(f"/api/v1/journeys/{journey['id']}/version", json={"version_id": str(version.id)}).json()

    assert linked["current"] == "priprava"
    (warning,) = linked["warnings"]
    assert warning.endswith("Verzia 0.2.0 má schválenú Špecifikáciu. Zaraď ho na záložke Plane tikety.")


def test_a_change_needs_its_application_and_a_journey_is_its_persons(world):  # noqa: F811
    db, me = world["db"], world["me"]
    api = _api(db, me)

    refused = api.post("/api/v1/journeys", json={"kind": "change_app"})
    assert (refused.status_code, refused.json()["detail"]) == (409, journeys.CHANGE_NEEDS_APP)
    assert api.post("/api/v1/journeys", json={"kind": "repair"}).status_code == 409

    journey = api.post("/api/v1/journeys", json={"kind": "new_app"}).json()
    stranger = _api(db, _user(db))
    assert stranger.get(f"/api/v1/journeys/{journey['id']}").status_code == 404
    assert stranger.get("/api/v1/journeys").json() == []
    assert api.post(f"/api/v1/journeys/{journey['id']}/cancel").status_code == 204
    assert api.get("/api/v1/journeys").json() == []
