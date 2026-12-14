"""DEV-748 — the verification notes (never fails) an app that pins an older Claude Code than the cockpit runs.

14.12.2026 NEX Inbox 2.2.0 in UAT MÁGERSTAV: its sample check read invoices with claude-opus-4-8 — the app had pinned
Claude Code 2.1.197 on 22.11., which knows no Opus 5.5, while the cockpit's agents used claude-opus-5-5 since 08.10.;
for three weeks no check said so. The Director: „Tieto verzie nesedia - prečo?“ — „Súhlasím, založ tikety.“
"""

from __future__ import annotations

import pytest

from backend.services import orchestrator

NOTE = (
    "Upozornenie: aplikácia zamyká Claude Code 2.1.197, NEX Studio Visual beží na 2.1.346 — jej AI tak používa staršie "
    "modely. Povýšenie zámku je samostatná verzia aplikácie podľa jej postupu."
)


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(orchestrator.claude_agent, "PROJECTS_ROOT", tmp_path)
    monkeypatch.setattr(orchestrator, "_cockpit_claude_code_version", lambda: "2.1.346")
    root = tmp_path / "nex-inbox"
    (root / "backend").mkdir(parents=True)
    return root


def test_the_pin_file_of_nex_inbox_older_than_the_cockpit_is_noted(app):
    (app / "backend" / "claude_code_pin.toml").write_text('# pin\ntool_version = "2.1.197"\nmodel = "opus"\n')

    assert orchestrator._claude_code_pin_notes("nex-inbox") == [NOTE]


def test_an_install_line_in_the_dockerfile_is_read_too(app):
    (app / "backend" / "Dockerfile").write_text("RUN npm install -g @anthropic-ai/claude-code@2.1.197\n")

    assert orchestrator._claude_code_pin_notes("nex-inbox") == [NOTE]


@pytest.mark.parametrize("pinned", ["2.1.346", "2.1.400"])
def test_a_pin_as_new_as_the_cockpit_or_newer_is_not_noted(app, pinned):
    (app / "backend" / "claude_code_pin.toml").write_text(f'tool_version = "{pinned}"\n')

    assert orchestrator._claude_code_pin_notes("nex-inbox") == []


def test_an_app_that_pins_nothing_or_a_cockpit_that_cannot_tell_its_version_is_not_noted(app, monkeypatch):
    assert orchestrator._claude_code_pin_notes("nex-inbox") == []
    (app / "backend" / "claude_code_pin.toml").write_text('tool_version = "2.1.197"\n')
    monkeypatch.setattr(orchestrator, "_cockpit_claude_code_version", lambda: None)

    assert orchestrator._claude_code_pin_notes("nex-inbox") == []


async def test_the_note_is_in_the_verdict_and_the_version_still_passes(db_session, monkeypatch, tmp_path):
    from backend.services import uat_guide
    from tests.test_uat_shows_what_to_try import GUIDE, _msgs, _verify

    version = _verify(
        db_session,
        monkeypatch,
        tmp_path,
        lambda v: {
            uat_guide.relative_path(v.version_number): GUIDE,
            "backend/claude_code_pin.toml": 'tool_version = "2.1.197"\n',
        },
    )
    monkeypatch.setattr(orchestrator, "_cockpit_claude_code_version", lambda: "2.1.346")

    await orchestrator.run_dispatch(db_session, version.id)

    verdict = [m for m in _msgs(db_session, version.id) if m.kind == "verdict"][-1]
    assert NOTE in verdict.content
    assert orchestrator._verifikacia_passed(db_session, version.id) is True
