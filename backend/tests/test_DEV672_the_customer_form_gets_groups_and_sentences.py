"""DEV-672 — the customer form gets each setting's group, its sentence and whether its name is the app's own.

The reading of the markers and why: ``tests/test_DEV672_the_customer_settings_read_by_name_in_groups.py``.
"""

from __future__ import annotations

from tests.test_DEV672_the_customer_settings_read_by_name_in_groups import GROUPED

# --- the form gets them ---------------------------------------------------------------------------------------------


def test_the_customer_form_gets_the_group_the_sentence_and_whether_the_name_is_its_own(
    client, db_session, monkeypatch, tmp_path
):
    import uuid

    from backend.db.models.foundation import User
    from backend.db.models.projects import Project
    from backend.services import claude_agent

    owner = User(
        username=f"g_{uuid.uuid4().hex[:8]}", email=f"{uuid.uuid4().hex[:8]}@test.local", password_hash="x", role="ri"
    )
    db_session.add(owner)
    db_session.flush()
    project = Project(
        name="NEX DualBook",
        slug=f"dualbook-{uuid.uuid4().hex[:8]}",
        type="standard",
        auth_mode="token",
        description="groups",
        created_by=owner.id,
    )
    db_session.add(project)
    db_session.flush()
    (tmp_path / project.slug).mkdir()
    (tmp_path / project.slug / ".env.example").write_text(GROUPED + "# @customer\nPLAIN=\n", encoding="utf-8")
    monkeypatch.setattr(claude_agent, "PROJECTS_ROOT", tmp_path)

    answer = client.get(f"/api/v1/projects/{project.slug}/customer-settings")

    assert answer.status_code == 200, answer.text
    assert [(s["key"], s["group"], s["hint"], s["labelled"]) for s in answer.json()["settings"]] == [
        (
            "GENESIS_URL_OFA",
            "Servery NEX Genesis",
            "Napr. http://10.0.0.5:9105 — prázdne vypne načítanie faktúr.",
            True,
        ),
        ("GENESIS_TIMEOUT_SECONDS", "Servery NEX Genesis", "", True),
        ("BANK_WEBDAV_PASSWORD", "Banka", "", True),
        ("PLAIN", "Banka", "", False),
    ]


# --- the boot check stops on it before anything is built ------------------------------------------------------------


def _compose_project(monkeypatch, tmp_path, example: str):
    from backend.services import app_template, claude_agent

    root = tmp_path / "ukazka"
    root.mkdir()
    (root / "docker-compose.yml").write_text(
        "services:\n  backend:\n    build: ./backend\n  frontend:\n    build: ./frontend\n", encoding="utf-8"
    )
    (root / ".env.example").write_text(example, encoding="utf-8")
    monkeypatch.setattr(claude_agent, "PROJECTS_ROOT", tmp_path)
    monkeypatch.setattr(claude_agent, "_project_type", lambda slug: "standard")
    monkeypatch.setattr(app_template, "template_of_slug", lambda slug: None)


def test_the_boot_check_stops_a_project_that_took_groups_up_with_a_setting_left_bare(monkeypatch, tmp_path):
    from backend.services import failure_framing, orchestrator

    _compose_project(monkeypatch, tmp_path, GROUPED + "# @customer\nPLAIN=\n")

    _compose, _roles, verdict = orchestrator._smoke_compose_target("ukazka")

    assert verdict == (False, failure_framing.CUSTOMER_SETTINGS_UNNAMED + "PLAIN nemá slovenský názov.")


def test_the_boot_check_goes_on_for_named_grouped_settings(monkeypatch, tmp_path):
    from backend.services import orchestrator

    _compose_project(monkeypatch, tmp_path, GROUPED)

    _compose, _roles, verdict = orchestrator._smoke_compose_target("ukazka")

    assert verdict is None
