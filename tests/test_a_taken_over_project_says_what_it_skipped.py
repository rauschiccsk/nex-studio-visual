"""DEV-493 — a project the cockpit took over says what the takeover skipped on purpose as information: the project's
own checks are named and the Manažér acknowledges the record. 23.11.2026 the Director asked what the yellow „Čo sa pri
zakladaní nedokončilo“ on NEX Inbox meant — nothing was unfinished, and the box could not be dismissed. On a project
the cockpit founded the record of unfinished steps stays until someone finishes them (ICCINT-88)."""

from __future__ import annotations

from backend.services import project_adoption
from tests.test_web_project_surfaces import _as, _project, _user

SKIPPED = "Projekt bol prevzatý, takže sa doň nezasahovalo: nenastavovalo sa CI, ochrana vetvy ani skúšobné spustenie."


def _workflows(root, files: dict[str, str]) -> None:
    folder = root / ".github" / "workflows"
    folder.mkdir(parents=True)
    for name, text in files.items():
        (folder / name).write_text(text, encoding="utf-8")


def test_the_projects_own_checks_are_named_by_their_name_else_their_file(tmp_path):
    _workflows(
        tmp_path,
        {
            "ci.yml": "name: CI\non: push\n",
            "release-smoke.yaml": "name: Release smoke gate\non: push\n",
            "nightly.yml": "on: schedule\n",
            "broken.yml": "name: [unclosed\n",
        },
    )

    assert project_adoption.own_workflows(str(tmp_path)) == ["broken", "CI", "nightly", "Release smoke gate"]
    assert project_adoption.own_workflows(str(tmp_path / "none")) == []
    assert project_adoption.own_workflows(None) == []


def test_a_taken_over_project_shows_its_checks_and_the_record_is_acknowledged(client, db_session, tmp_path):
    owner = _user(db_session)
    project = _project(db_session, owner)
    project.adopted = True
    project.source_path = str(tmp_path)
    project.setup_warnings = [SKIPPED]
    db_session.flush()
    _workflows(tmp_path, {"ci.yml": "name: CI\n"})
    _as(db_session, owner)

    assert client.get(f"/api/v1/projects/{project.id}").json()["adopted"] is True
    assert client.get(f"/api/v1/projects/{project.id}/own-checks").json() == {"workflows": ["CI"]}
    answer = client.post(f"/api/v1/projects/{project.id}/setup-warnings/acknowledge")

    assert (answer.status_code, answer.json()) == (200, {"setup_warnings": []})
    db_session.refresh(project)
    assert project.setup_warnings == []


def test_a_founded_projects_unfinished_steps_are_not_acknowledged_away(client, db_session):
    owner = _user(db_session)
    project = _project(db_session, owner)
    project.setup_warnings = ["Kontrola (CI) sa nenastavila — GitHub neodpovedal."]
    db_session.flush()
    _as(db_session, owner)

    refused = client.post(f"/api/v1/projects/{project.id}/setup-warnings/acknowledge")

    assert (refused.status_code, refused.json()["detail"]) == (409, project_adoption.NOT_ADOPTED)
    db_session.refresh(project)
    assert project.setup_warnings == ["Kontrola (CI) sa nenastavila — GitHub neodpovedal."]


def test_someone_elses_project_is_neither_read_nor_acknowledged(client, db_session):
    project = _project(db_session, _user(db_session))
    project.adopted = True
    project.setup_warnings = [SKIPPED]
    db_session.flush()
    _as(db_session, _user(db_session, role="ha"))

    assert client.get(f"/api/v1/projects/{project.id}/own-checks").status_code in (403, 404)
    assert client.post(f"/api/v1/projects/{project.id}/setup-warnings/acknowledge").status_code in (403, 404)
    db_session.refresh(project)
    assert project.setup_warnings == [SKIPPED]
