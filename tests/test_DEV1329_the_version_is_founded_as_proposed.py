"""DEV-1329 — „Nová verzia“ proposes the version from what the person marked and founds it with one click.

Director 01.01.2027: „Musíme otočiť pohľad. Používateľ označí čo chce urobiť a kokpit sám navrhne či to bude riadna
alebo rýchla oprava.“ The proposal is read from the project (the tickets in Plane, the tests in UAT, the offered
upgrades, the numbers); the founding computes it again, refuses a change without its reason and founds nothing when an
upgrade fails. The two projects are the real cases of that day.
"""

from __future__ import annotations

import subprocess
import uuid
from pathlib import Path

import pytest
from sqlalchemy import select

from backend.db.models.customers import Customer
from backend.db.models.idea import OUTCOME_FOUNDED, Idea
from backend.db.models.uat_check import TICKET_BROKEN, TICKET_PREPARATION, UatTicket
from backend.db.models.version_proposal import VersionProposal
from backend.db.models.versions import Version
from backend.services import app_kit, library_offers, library_upgrades, nexshared, plane_tickets
from backend.services import version_proposal as rule
from backend.tests.fake_plane import FakePlane, gateway_for
from tests.test_a_ticket_goes_into_a_version_or_starts_a_fast_fix import _issue
from tests.test_dedo_proposal_before_the_work_starts import _bearer, _make_project, _make_user

DATA = Path(__file__).parent / "data"
BUG_FIX, TASK_CHANGE = ("l-bug", "l-fix"), ("l-task", "l-change")


@pytest.fixture
def plane(monkeypatch):
    fake = FakePlane()
    monkeypatch.setattr(plane_tickets, "gateway", lambda: gateway_for(fake))
    return fake


def _project(db, user, name: str, numbers: list[str], *, source: Path | None = None, template: str | None = None):
    project = _make_project(db, user, so_semverom=False)
    project.name, project.plane_module_id = name, "m1"
    project.source_path, project.template = (str(source) if source else None), template
    for number in numbers:
        db.add(Version(project_id=project.id, version_number=number, name=f"v{number}", status="released"))
    db.flush()
    return project


def _uat_ticket(db, project, issue_id: str, kind: str) -> None:
    customer = Customer(project_id=project.id, name="ZÁKAZNÍK", slug=f"c-{issue_id}")
    db.add(customer)
    db.flush()
    tried = db.execute(select(Version).where(Version.project_id == project.id)).scalars().first()
    db.add(
        UatTicket(
            customer_id=customer.id,
            version_id=tried.id,
            item="Karta",
            plane_issue_id=issue_id,
            plane_identifier=f"DEV-{issue_id[1:]}",
            kind=kind,
        )
    )
    db.flush()


def _git_repo(path: Path) -> Path:
    path.mkdir()
    for args in (["init", "-q"], ["config", "user.email", "t@example.com"], ["config", "user.name", "t"]):
        subprocess.run(["git", *args], cwd=path, check=True)
    (path / "README.md").write_text("app\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=path, check=True)
    return path


def _propose(client, user, project, ticket_ids, **extra):
    return client.post(
        f"/api/v1/projects/{project.id}/version-proposal",
        headers=_bearer(user),
        json={"ticket_ids": ticket_ids, **extra},
    )


def _found(client, user, project, ticket_ids, chosen, **extra):
    return client.post(
        f"/api/v1/projects/{project.id}/versions/found-proposed",
        headers=_bearer(user),
        json={"ticket_ids": ticket_ids, "chosen": chosen, **extra},
    )


def _work_kind(db, version_id: str) -> str:
    return db.execute(select(Version.work_kind).where(Version.id == uuid.UUID(version_id))).scalar_one()


def _numbers(db, project) -> set[str]:
    return set(db.execute(select(Version.version_number).where(Version.project_id == project.id)).scalars())


# ── NEX DualBook 0.9.3 ────────────────────────────────────────────────────────────────────────────────────────────


@pytest.fixture
def dualbook(db_session, plane):
    """NEX DualBook: 0.9.2 finished, one Bug Tester UAT filed as „Nefunguje v UAT“, no upgrade offered."""
    user = _make_user(db_session)
    project = _project(db_session, user, "NEX DualBook", ["0.9.0", "0.9.1", "0.9.2"])
    plane.modules.append({"id": "m1", "name": project.name})
    _issue(plane, "x1326", labels=BUG_FIX)
    _uat_ticket(db_session, project, "x1326", TICKET_BROKEN)
    db_session.commit()
    return user, project


FAST_FIX_093 = {"kind": "fast_fix", "version_number": "0.9.3", "work_kind": "fix"}


def test_nex_dualbook_is_proposed_and_founded_as_the_fast_fix_0_9_3(client, dualbook, plane, db_session):
    user, project = dualbook

    proposal = _propose(client, user, project, ["x1326"])

    assert proposal.status_code == 200, proposal.text
    body = proposal.json()
    assert (body["kind"]["value"], body["version_number"]["value"], body["work_kind"]["value"]) == (
        "fast_fix",
        "0.9.3",
        "fix",
    )
    assert body["kind"]["reason"] == "Všetky tikety opravujú dodaný kód."
    assert (body["upgrades"], body["notes"], body["regular_number"]["value"]) == ([], [], "0.10.0")

    founded = _found(client, user, project, ["x1326"], FAST_FIX_093)

    assert founded.status_code == 201, founded.text
    version = founded.json()
    assert (version["version_number"], version["fast_fix"]) == ("0.9.3", True)
    assert _work_kind(db_session, version["id"]) == "fix"
    assert [t["identifier"] for t in version["tickets"]] == ["DEV-1326"]
    assert plane.issues["x1326"]["state"] == "s-ip"
    record = client.get(f"/api/v1/versions/{version['id']}/proposal", headers=_bearer(user)).json()
    assert record["chosen"] == {**FAST_FIX_093, "upgrades": []}
    assert record["overrides"] == []


def test_a_change_without_its_reason_founds_nothing(client, dualbook, plane, db_session):
    user, project = dualbook
    regular = {**FAST_FIX_093, "kind": "version", "version_number": "0.10.0"}

    refused = _found(client, user, project, ["x1326"], regular)

    assert refused.status_code == 400, refused.text
    assert refused.json()["detail"] == "Zmenil si návrh bez dôvodu — napíš pri každej zmene, prečo: Druh."
    assert _numbers(db_session, project) == {"0.9.0", "0.9.1", "0.9.2"}
    assert (plane.issues["x1326"]["state"], plane.comments) == ("s-todo", {})
    assert db_session.execute(select(VersionProposal)).first() is None

    founded = _found(client, user, project, ["x1326"], regular, reasons={"kind": "Zákazník chce aj nový prehľad."})

    assert founded.status_code == 201, founded.text
    record = client.get(f"/api/v1/versions/{founded.json()['id']}/proposal", headers=_bearer(user)).json()
    assert record["overrides"] == [
        {"field": "kind", "proposed": "fast_fix", "chosen": "version", "reason": "Zákazník chce aj nový prehľad."}
    ]


def test_the_number_of_a_fast_fix_is_not_the_persons_to_choose(client, dualbook, db_session):
    user, project = dualbook

    refused = _found(client, user, project, ["x1326"], {**FAST_FIX_093, "version_number": "0.9.7"}, reasons={"x": "y"})

    assert refused.status_code == 400, refused.text
    assert "dostane číslo 0.9.3" in refused.json()["detail"]
    assert _numbers(db_session, project) == {"0.9.0", "0.9.1", "0.9.2"}


def test_a_ticket_that_waits_for_an_unfinished_one_is_said_so(client, dualbook, plane):
    user, project = dualbook
    _issue(plane, "x1400", labels=BUG_FIX)
    _issue(plane, "x1401", labels=BUG_FIX, state="s-done")
    plane.issues["x1402"] = {"id": "x1402", "sequence_id": 1402, "name": "Iný", "state": "s-ip", "labels": []}
    plane.blocked_by["x1326"] = ["x1400", "x1401", "x1402"]

    notes = _propose(client, user, project, ["x1326"]).json()["notes"]

    assert notes == [{"identifier": "DEV-1326", "text": "Závisí od DEV-1400, DEV-1402, ktorý ešte nie je hotový."}]
    assert _propose(client, user, project, ["x1326", "x1400"]).json()["notes"] == [
        {"identifier": "DEV-1326", "text": "Závisí od DEV-1402, ktorý ešte nie je hotový."}
    ], "a ticket picked with it is no wait"


def test_a_ticket_filed_from_uat_fixes_delivered_code_whatever_its_labels_say(client, dualbook, plane):
    """The cockpit's own record of the test in UAT decides — a person may have changed the labels in Plane."""
    user, project = dualbook
    plane.issues["x1326"]["labels"] = ["l-task"]

    body = _propose(client, user, project, ["x1326"]).json()

    assert (body["kind"]["value"], body["work_kind"]["value"]) == ("fast_fix", "fix")


def test_plane_names_a_dependency_by_the_id_or_by_an_object_carrying_it(plane):
    plane.blocked_by["x1"] = ["x2", {"id": "x3"}, {"issue_id": "x4"}, {"related_issue": "x5"}, {}, 7]

    assert gateway_for(plane).blocked_by("x1") == ["x2", "x3", "x4", "x5"]
    assert gateway_for(plane).blocked_by("x9") == []


# ── NEX Legal Watch 0.3.0 ─────────────────────────────────────────────────────────────────────────────────────────


@pytest.fixture
def legal_watch(db_session, plane, tmp_path, monkeypatch):
    """NEX Legal Watch: 0.2.4 the highest, a Bug on delivered text, the „Chýba príprava v UAT“ ticket, the brief of
    0.1.0 among the tickets, and nex-app-kit 0.42.3 → 0.43.0 offered, whose notes say the app adds its own terms for
    Sprievodca (DEV-1367)."""
    user = _make_user(db_session)
    source = _git_repo(tmp_path / "nex-legal-watch")
    project = _project(
        db_session,
        user,
        "NEX Legal Watch",
        ["0.1.0", "0.2.0", "0.2.1", "0.2.2", "0.2.3", "0.2.4"],
        source=source,
        template="nex-app-kit",
    )
    plane.modules.append({"id": "m1", "name": project.name})
    _issue(plane, "x1306", labels=BUG_FIX)
    _issue(plane, "x1328", labels=BUG_FIX)
    _issue(plane, "x348", labels=TASK_CHANGE)
    _uat_ticket(db_session, project, "x1328", TICKET_PREPARATION)
    db_session.add(
        Idea(author_id=user.id, outcome=OUTCOME_FOUNDED, outcome_project_id=project.id, plane_issue_id="x348")
    )
    db_session.commit()
    text = (DATA / "nex_app_kit_changelog_v0_43_0_head.md").read_text(encoding="utf-8")
    changelog = nexshared.parse_changelog_sections(text, "0.42.3", "0.43.0")
    kit = {
        "current": "0.42.3",
        "latest": "0.43.0",
        "behind": 1,
        "changelog": changelog,
        "summary": nexshared.upgrade_summary(changelog, "0.43.0"),
    }
    monkeypatch.setattr(app_kit, "status_for_source", lambda source_path: kit)
    monkeypatch.setattr(library_offers, "nexshared_status", lambda p: {"current": "0.58.0", "latest": "0.58.0"})
    moved: list[str] = []
    monkeypatch.setattr(app_kit, "upgrade_problem", lambda source, target, template: None)
    monkeypatch.setattr(app_kit, "commit_upgrade", lambda source, target, slug: moved.append(target) or True)
    return user, project, moved


REGULAR_030 = {"kind": "version", "version_number": "0.3.0", "work_kind": "fix"}
#: DEV-1367: the person marks the upgrade himself.
KIT = {"accepted_upgrades": ["nex-app-kit"]}


def test_nex_legal_watch_is_proposed_as_the_regular_version_0_3_0_with_the_upgrade(client, legal_watch):
    user, project, _moved = legal_watch

    body = _propose(client, user, project, ["x1306", "x1328", "x348"], **KIT).json()

    assert (body["kind"]["value"], body["version_number"]["value"], body["work_kind"]["value"]) == (
        "version",
        "0.3.0",
        "fix",
    )
    assert body["kind"]["reason"] == (
        "Povýšenie nex-app-kit na 0.43.0 žiada od aplikácie doplniť: vlastné pojmy pre Sprievodcu (0.43.0)."
    )
    assert body["version_number"]["reason"] == "Riadna verzia zvýši stredné číslo po najvyššej verzii projektu 0.2.4."
    [kit] = body["upgrades"]
    assert (kit["package"], kit["current"], kit["target"], kit["accepted"], kit["demands_app_work"]) == (
        "nex-app-kit",
        "0.42.3",
        "0.43.0",
        True,
        True,
    )
    assert kit["reason"].startswith("Ponúknuté povýšenie na 0.43.0: Sprievodca")
    assert [e["version"] for e in kit["changelog"]] == ["0.43.0"]
    assert body["notes"] == [
        {"identifier": "DEV-348", "text": "Zadanie verzie 0.1.0 — nie je to práca pre novú verziu."}
    ]
    assert body["meanings"] == rule.KIND_MEANINGS


def test_the_same_tickets_without_the_upgrade_are_the_fast_fix_0_2_5_and_the_upgrade_is_not_marked(client, legal_watch):
    """DEV-1367 — nothing is marked for the person: the tickets alone fix delivered code."""
    user, project, _moved = legal_watch

    body = _propose(client, user, project, ["x1306", "x1328", "x348"]).json()

    assert (body["kind"]["value"], body["version_number"]["value"]) == ("fast_fix", "0.2.5")
    assert body["kind"]["reason"] == "Všetky tikety opravujú dodaný kód."
    assert [(u["package"], u["accepted"]) for u in body["upgrades"]] == [("nex-app-kit", False)]


def test_nex_legal_watch_is_founded_with_the_upgrade_taken(client, legal_watch, plane, db_session):
    user, project, moved = legal_watch

    founded = _found(client, user, project, ["x1306", "x1328"], REGULAR_030, **KIT)

    assert founded.status_code == 201, founded.text
    version = founded.json()
    assert (version["version_number"], version["fast_fix"]) == ("0.3.0", False)
    assert _work_kind(db_session, version["id"]) == "fix"
    assert moved == ["0.43.0"]
    assert [t["identifier"] for t in version["tickets"]] == ["DEV-1306", "DEV-1328"]
    record = client.get(f"/api/v1/versions/{version['id']}/proposal", headers=_bearer(user)).json()
    assert (record["chosen"], record["overrides"]) == ({**REGULAR_030, "upgrades": ["nex-app-kit"]}, [])


def test_an_upgrade_that_fails_founds_nothing_and_plane_hears_of_no_ticket(
    client, legal_watch, plane, db_session, monkeypatch
):
    user, project, moved = legal_watch
    monkeypatch.setattr(app_kit, "upgrade_problem", lambda source, target, template: "npm install skončil chybou")

    refused = _found(client, user, project, ["x1306", "x1328"], REGULAR_030, **KIT)

    assert refused.status_code == 400, refused.text
    assert refused.json()["detail"].startswith(
        "Verzia sa nezaložila — povýšenie šablóna aplikácie nex-app-kit na 0.43.0 sa nepodarilo:"
    )
    assert "npm install skončil chybou" in refused.json()["detail"]
    assert "0.3.0" not in _numbers(db_session, project)
    assert moved == []
    assert (plane.issues["x1306"]["state"], plane.issues["x1328"]["state"], plane.comments) == ("s-todo", "s-todo", {})
    assert db_session.execute(select(VersionProposal)).first() is None


def test_an_upgrade_written_but_not_saved_in_git_founds_nothing(client, legal_watch, plane, db_session, monkeypatch):
    user, project, _moved = legal_watch
    monkeypatch.setattr(app_kit, "commit_upgrade", lambda source, target, slug: False)

    refused = _found(client, user, project, ["x1306"], REGULAR_030, **KIT)

    assert refused.status_code == 409, refused.text
    assert "do gitu sa nepodarilo uložiť" in refused.json()["detail"]
    assert "0.3.0" not in _numbers(db_session, project)
    assert plane.comments == {}


def test_an_upgrade_left_unmarked_is_not_taken_and_needs_no_reason(client, legal_watch, db_session):
    """DEV-1367 — the upgrades are the person's marking, not a field of the proposal he changes with a reason."""
    user, project, moved = legal_watch
    fast_fix = {"kind": "fast_fix", "version_number": "0.2.5", "work_kind": "fix"}

    founded = _found(client, user, project, ["x1306"], fast_fix)

    assert founded.status_code == 201, founded.text
    assert moved == []
    record = client.get(f"/api/v1/versions/{founded.json()['id']}/proposal", headers=_bearer(user)).json()
    assert (record["chosen"], record["overrides"]) == ({**fast_fix, "upgrades": []}, [])


def test_an_upgrade_the_project_is_not_offered_founds_nothing(client, legal_watch, db_session):
    user, project, moved = legal_watch

    refused = _found(client, user, project, ["x1306"], REGULAR_030, accepted_upgrades=["nex-shared"])

    assert refused.status_code == 409, refused.text
    assert refused.json()["detail"] == (
        "Povýšenie nex-shared projekt nemá ponúknuté — návrh sa medzitým zmenil, pozri ho znova."
    )
    assert (moved, "0.3.0" in _numbers(db_session, project)) == ([], False)


def test_a_fast_fix_takes_a_marked_upgrade_that_asks_nothing_of_the_app(client, legal_watch, plane, monkeypatch):
    """DEV-1367 — the fast fixes of 31.12.2026 took nex-app-kit 0.42.3: it changes behaviour, the app adds nothing."""
    user, project, moved = legal_watch
    text = (DATA / "nex_app_kit_changelog_v0_43_0_head.md").read_text(encoding="utf-8")
    changelog = nexshared.parse_changelog_sections(text, "0.42.2", "0.42.3")
    kit = {
        "current": "0.42.2",
        "latest": "0.42.3",
        "behind": 1,
        "changelog": changelog,
        "summary": nexshared.upgrade_summary(changelog, "0.42.3"),
    }
    monkeypatch.setattr(app_kit, "status_for_source", lambda source_path: kit)

    body = _propose(client, user, project, ["x1306"], **KIT).json()

    assert (body["kind"]["value"], body["version_number"]["value"]) == ("fast_fix", "0.2.5")
    assert body["kind"]["reason"] == (
        "Všetky tikety opravujú dodaný kód a označené povýšenia (nex-app-kit) aplikácia prevezme bez doplnkov."
    )
    [offered] = body["upgrades"]
    assert (offered["changes_behavior"], offered["demands_app_work"], offered["accepted"]) == (True, False, True)
    fast_fix = {"kind": "fast_fix", "version_number": "0.2.5", "work_kind": "fix"}
    founded = _found(client, user, project, ["x1306"], fast_fix, **KIT)
    assert founded.status_code == 201, founded.text
    assert (founded.json()["fast_fix"], moved) == (True, ["0.42.3"])


def test_without_the_persons_words_the_zadanie_is_written_from_the_upgrade(client, legal_watch, monkeypatch):
    """DEV-440 — the version that takes the upgrade gets the Zadanie of the libraries that rose (the page wrote it
    before DEV-1329)."""
    user, project, _moved = legal_watch
    rose = [library_upgrades.Upgrade("nex-app-kit", "nex-app-kit", "0.42.3", "0.43.0", [])]
    monkeypatch.setattr(library_upgrades, "upgrades", lambda repo, steps: rose)

    founded = _found(client, user, project, ["x1306"], REGULAR_030, **KIT)

    assert founded.status_code == 201, founded.text
    zadanie = client.get(f"/api/v1/versions/{founded.json()['id']}/zadanie", headers=_bearer(user)).json()
    assert zadanie["content"] == library_upgrades.founding_brief(rose)


def test_the_intent_is_the_zadanie_of_the_regular_version(client, legal_watch, db_session):
    user, project, _moved = legal_watch

    founded = _found(client, user, project, ["x1306"], REGULAR_030, intent="Doplniť export do CSV.", **KIT)

    assert founded.status_code == 201, founded.text
    zadanie = client.get(f"/api/v1/versions/{founded.json()['id']}/zadanie", headers=_bearer(user)).json()
    assert zadanie["content"] == "Doplniť export do CSV."
