"""DEV-580 — a talk with Projektant about a change of an existing project carries that project from its start.

Director 01.12.2026, on a screenshot of the talk „NEX Inbox - VERTECO“ with NEX Finance pinned in the menu: „Pozri
snímok, na tejto obrazovke nie je na prvý pohľad (intuitívne) vidno, že ktorou aplikáciou pracujem.“ The talk had no
project until its outcome, and the Sprievodca journey „Úprava existujúceho projektu“ he had started with NEX Inbox
chosen did not hand it over. To the proposal that the talk carries its project from the start and the screen names it
everywhere: „Súhlasím“.
"""

from __future__ import annotations

from dataclasses import replace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.api.routes import journeys as journey_routes
from backend.core.security import get_current_user
from backend.db.models.idea import Idea
from backend.db.models.projects import Project
from backend.db.session import get_db
from backend.services import journeys
from backend.services.journeys import Facts, derive
from backend.services.poradca import ideas
from tests.test_ideas_end_in_a_project import PAID_BRIEF, _new_project, world  # noqa: F401
from tests.test_ideas_talk_without_a_project import ADDITION, _client, _user, answers  # noqa: F401

#: Project names are unique — each existing project of these tests has its own.
NAMES = {"nex-inbox": "NEX Inbox", "nex-manager": "NEX Manager", "cudzi-projekt": "Cudzí projekt"}


def _project(db, owner, slug: str) -> Project:
    """An existing project of ``owner``, named as the screen will name it."""
    project = _new_project(db, owner, slug=slug)
    project.name = NAMES[slug]
    db.flush()
    return project


def _journeys(db, user) -> TestClient:
    app = FastAPI()
    app.include_router(journey_routes.router, prefix="/api/v1")

    def _db():
        yield db

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_current_user] = lambda: user
    return TestClient(app)


def _change(world, project, *answers_text: str) -> tuple[dict, list[str]]:  # noqa: F811
    """A talk started as „Zmena projektu“ of ``project`` — and the ids of its answers."""
    world["answers"].extend(answers_text)
    c = _client(world["db"], world["me"])
    r = c.post("/api/v1/poradca/ideas", json={"question": "Ideme vytvárať novú verziu.", "project_id": str(project.id)})
    assert r.status_code == 201, r.text
    idea = r.json()
    messages = c.get(f"/api/v1/poradca/conversations/{idea['conversation_id']}").json()["messages"]
    return idea, [m["id"] for m in messages if m["author"] == "poradca"]


# ── the talk names its project ───────────────────────────────────────────────────────────────────────────────────────


def test_a_talk_started_as_a_change_names_its_project_from_its_first_answer(world):  # noqa: F811
    project = _project(world["db"], world["me"], "nex-inbox")

    idea, _ = _change(world, project)

    assert (idea["project_slug"], idea["project_name"]) == ("nex-inbox", project.name)
    (listed,) = _client(world["db"], world["me"]).get("/api/v1/poradca/ideas").json()
    assert (listed["project_slug"], listed["project_name"]) == ("nex-inbox", project.name)


def test_a_talk_about_a_new_project_names_none(world):  # noqa: F811
    idea = _client(world["db"], world["me"]).post("/api/v1/poradca/ideas", json={"question": "Nový nápad."}).json()

    assert (idea["project_slug"], idea["project_name"]) == (None, None)


def test_a_change_of_a_project_the_person_may_not_open_is_not_started(world, db_session):  # noqa: F811
    someone_elses = _new_project(db_session, _user(db_session), slug="cudzi-projekt")

    r = _client(db_session, world["me"]).post(
        "/api/v1/poradca/ideas", json={"question": "Zmena.", "project_id": str(someone_elses.id)}
    )

    assert r.status_code == 403
    assert db_session.query(Idea).filter(Idea.author_id == world["me"].id).count() == 0


def test_the_manager_names_changes_and_clears_the_project_of_an_open_talk(world):  # noqa: F811
    db, me = world["db"], world["me"]
    inbox = _project(db, me, "nex-inbox")
    manager = _project(db, me, "nex-manager")
    idea = _client(db, me).post("/api/v1/poradca/ideas", json={"question": "Nápad."}).json()
    c = _client(db, me)

    named = c.put(f"/api/v1/poradca/ideas/{idea['id']}/project", json={"project_id": str(inbox.id)})
    changed = c.put(f"/api/v1/poradca/ideas/{idea['id']}/project", json={"project_id": str(manager.id)})
    cleared = c.put(f"/api/v1/poradca/ideas/{idea['id']}/project", json={"project_id": None})

    assert named.status_code == 200, named.text
    assert [r.json()["project_slug"] for r in (named, changed, cleared)] == ["nex-inbox", "nex-manager", None]
    assert db.get(Idea, idea["id"]).project_id is None


def test_an_ended_talk_keeps_where_it_ended(world):  # noqa: F811
    db, me = world["db"], world["me"]
    manager = _project(db, me, "nex-manager")
    other = _project(db, me, "nex-inbox")
    idea, (answer,) = _change(world, manager, ADDITION)
    c = _client(db, me)
    assert c.post(f"/api/v1/poradca/ideas/{idea['id']}/added", json={"message_id": answer}).status_code == 200

    r = c.put(f"/api/v1/poradca/ideas/{idea['id']}/project", json={"project_id": str(other.id)})

    assert (r.status_code, r.json()["detail"]) == (409, ideas.PROJECT_AFTER_THE_END)
    assert db.get(Idea, idea["id"]).project_id == manager.id


# ── the talk ends only in its project ────────────────────────────────────────────────────────────────────────────────


def test_a_brief_for_its_own_project_ends_the_change(world):  # noqa: F811
    db, me = world["db"], world["me"]
    manager = _project(db, me, "nex-manager")
    idea, (answer,) = _change(world, manager, ADDITION)
    c = _client(db, me)

    shown = c.get(f"/api/v1/poradca/ideas/{idea['id']}").json()
    r = c.post(f"/api/v1/poradca/ideas/{idea['id']}/added", json={"message_id": answer})

    assert shown["outcome_refused"] is None
    assert (r.status_code, r.json()["outcome_project_slug"]) == (200, "nex-manager")


def test_a_brief_for_another_project_is_said_and_does_not_end_the_change(world):  # noqa: F811
    db, me, plane = world["db"], world["me"], world["plane"]
    _project(db, me, "nex-manager")
    inbox = _project(db, me, "nex-inbox")
    idea, (answer,) = _change(world, inbox, ADDITION)  # the brief is for nex-manager
    c = _client(db, me)
    said = ideas.CHANGE_OF_ANOTHER_PROJECT.format(brief="nex-manager", project=inbox.name)

    shown = c.get(f"/api/v1/poradca/ideas/{idea['id']}").json()
    r = c.post(f"/api/v1/poradca/ideas/{idea['id']}/added", json={"message_id": answer})

    assert shown["outcome_refused"] == said
    assert (r.status_code, r.json()["detail"]) == (409, said)
    assert plane.issues == {}
    assert db.get(Idea, idea["id"]).outcome is None


def test_a_new_projects_brief_is_said_and_founds_nothing_in_a_change(world):  # noqa: F811
    db, me = world["db"], world["me"]
    inbox = _project(db, me, "nex-inbox")
    idea, (answer,) = _change(world, inbox, PAID_BRIEF)
    founded = _new_project(db, me, slug="orthodox-register")
    c = _client(db, me)
    said = ideas.CHANGE_IS_NO_NEW_PROJECT.format(project=inbox.name)

    shown = c.get(f"/api/v1/poradca/ideas/{idea['id']}").json()
    r = c.post(
        f"/api/v1/poradca/ideas/{idea['id']}/founded", json={"message_id": answer, "project_id": str(founded.id)}
    )

    assert shown["outcome_refused"] == said
    assert (r.status_code, r.json()["detail"]) == (409, said)
    assert db.get(Idea, idea["id"]).outcome is None


def test_a_talk_about_a_new_project_still_founds_one(world):  # noqa: F811
    """The guard is the talk's project — a talk without one founds as before."""
    db, me = world["db"], world["me"]
    world["answers"].append(PAID_BRIEF)
    c = _client(db, me)
    idea = c.post("/api/v1/poradca/ideas", json={"question": "Matrika."}).json()
    (answer,) = [
        m["id"]
        for m in c.get(f"/api/v1/poradca/conversations/{idea['conversation_id']}").json()["messages"]
        if m["author"] == "poradca"
    ]
    project = _new_project(db, me, slug="orthodox-register")

    assert c.get(f"/api/v1/poradca/ideas/{idea['id']}").json()["outcome_refused"] is None
    r = c.post(
        f"/api/v1/poradca/ideas/{idea['id']}/founded", json={"message_id": answer, "project_id": str(project.id)}
    )
    assert r.status_code == 200, r.text


# ── Sprievodca hands its project over and names it ──────────────────────────────────────────────────────────────────


def test_a_talk_started_on_a_change_journey_gets_the_journeys_project(world):  # noqa: F811
    db, me = world["db"], world["me"]
    inbox = _project(db, me, "nex-inbox")
    api = _journeys(db, me)
    journey = api.post("/api/v1/journeys", json={"kind": "change_app", "project_id": str(inbox.id)}).json()
    idea = _client(db, me).post("/api/v1/poradca/ideas", json={"question": "Ideme vytvárať novú verziu."}).json()

    linked = api.post(f"/api/v1/journeys/{journey['id']}/idea", json={"idea_id": idea["id"]})

    assert linked.status_code == 200, linked.text
    assert db.get(Idea, idea["id"]).project_id == inbox.id
    body = linked.json()
    assert body["title"] == f"Úprava projektu {inbox.name} · {idea['title']}"
    assert (body["target"]["project_slug"], body["target"]["project_name"]) == ("nex-inbox", inbox.name)


def test_a_talk_about_another_project_does_not_join_the_journey(world):  # noqa: F811
    db, me = world["db"], world["me"]
    inbox = _project(db, me, "nex-inbox")
    manager = _project(db, me, "nex-manager")
    api = _journeys(db, me)
    journey = api.post("/api/v1/journeys", json={"kind": "change_app", "project_id": str(inbox.id)}).json()
    idea, _ = _change(world, manager)

    r = api.post(f"/api/v1/journeys/{journey['id']}/idea", json={"idea_id": idea["id"]})

    assert (r.status_code, r.json()["detail"]) == (409, journeys.IDEA_OF_ANOTHER_APP)
    assert db.get(Idea, idea["id"]).project_id == manager.id


def test_a_new_application_journey_leaves_its_talk_without_a_project(world):  # noqa: F811
    db, me = world["db"], world["me"]
    api = _journeys(db, me)
    journey = api.post("/api/v1/journeys", json={"kind": "new_app"}).json()
    idea = _client(db, me).post("/api/v1/poradca/ideas", json={"question": "Matrika."}).json()

    linked = api.post(f"/api/v1/journeys/{journey['id']}/idea", json={"idea_id": idea["id"]}).json()

    assert db.get(Idea, idea["id"]).project_id is None
    assert linked["title"] == idea["title"]


def test_a_change_is_named_by_its_project_first_and_its_projektant_step_pins_it_by_name():
    change = Facts(kind="change_app", project_slug="nex-inbox", project_name="NEX Inbox")
    talking = replace(change, idea_title="Dobropisy z VERTECO", idea_state="open")

    assert derive(change).title == "Úprava projektu NEX Inbox"
    assert derive(talking).title == "Úprava projektu NEX Inbox · Dobropisy z VERTECO"
    target = derive(talking).target
    assert (target.project_slug, target.project_name) == ("nex-inbox", "NEX Inbox")
    assert derive(Facts(kind="new_app", idea_title="Matrika")).title == "Matrika"
