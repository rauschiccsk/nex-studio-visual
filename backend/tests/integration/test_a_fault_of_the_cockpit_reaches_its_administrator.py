"""DEV-616 — a fault of NEX Studio Visual the Staviteľ reports reaches the cockpit's administrator on Telegram.

02.12.2026 Orthodox Typikon 1.2.0 stood from 14:54 on a reported fault of NEX Studio Visual. The Manažér read
„Automaticky sme ho na ňu upozornili“ and pressed „Nahlásiť znova“ eight times — but the report went to a folder of
the retired nex-studio project nobody reads, and on Telegram to the project's notification target: the Manažér
himself, who has no Telegram. Director, on the fix: „Súhlasím“.

Now every report — the first and each „Nahlásiť znova“ — goes on Telegram to the cockpit's administrator account too;
the project's target keeps getting it, and one chat never gets it twice.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from backend.core import authz
from backend.db.models.foundation import User
from backend.db.models.versions import Version
from backend.services import dedo_escalation, orchestrator
from backend.tests.integration.test_framework_issue_escalation import (
    DEDO_MSG,
    _framework_issue_block,
    _seed_conversation_state,
    _seed_project,
    _seed_user,
)

ADMIN_CHAT = "424242"


def _administrator(db, chat_id: str | None = ADMIN_CHAT) -> User:
    admin = db.execute(select(User).where(User.username == authz.ADMIN_USERNAME)).scalar_one_or_none()
    if admin is None:
        admin = User(username=authz.ADMIN_USERNAME, email="admin@test.local", password_hash="x", role="ri")
        db.add(admin)
    admin.telegram_chat_id = chat_id
    db.flush()
    return admin


@pytest.fixture
def sent(monkeypatch, tmp_path) -> list[tuple[str, str]]:
    """Every Telegram the escalation sends — ``(chat, text)``; the audit file goes to a temporary folder."""
    monkeypatch.setattr(dedo_escalation, "_channel_dir", lambda: tmp_path)
    out: list[tuple[str, str]] = []

    async def _send(text, chat_id, *a, **kw):
        out.append((chat_id, text))
        return True

    monkeypatch.setattr(dedo_escalation.notify, "send_telegram", _send)
    return out


async def _a_reported_fault(db, monkeypatch, *, target_chat: str | None) -> tuple[Version, str]:
    target = _seed_user(db, chat_id=target_chat)
    project = _seed_project(db, owner=target)
    version = Version(project_id=project.id, version_number="1.2.0", status="active")
    db.add(version)
    db.flush()
    _seed_conversation_state(db, version)

    async def _invoke(db_, **kw):
        return _framework_issue_block()

    monkeypatch.setattr(orchestrator, "invoke_agent_with_parse_retry", _invoke)
    await orchestrator.run_conversation_turn(db, version.id)
    return version, project.slug


async def test_the_report_reaches_the_administrator_when_the_project_target_has_no_telegram(
    db_session, monkeypatch, sent
):
    _administrator(db_session)

    _version, slug = await _a_reported_fault(db_session, monkeypatch, target_chat=None)

    assert [chat for chat, _text in sent] == [ADMIN_CHAT]
    assert f"projekt {slug} v1.2.0" in sent[0][1] and DEDO_MSG[:40] in sent[0][1]


async def test_each_report_again_reaches_the_administrator_and_the_project_target(db_session, monkeypatch, sent):
    _administrator(db_session)
    version, _slug = await _a_reported_fault(db_session, monkeypatch, target_chat="909090")

    await orchestrator.apply_action(db_session, version_id=version.id, action="nahlasit_znova")

    assert sorted(chat for chat, _text in sent) == sorted([ADMIN_CHAT, "909090", ADMIN_CHAT, "909090"])


async def test_one_chat_gets_one_report(db_session, monkeypatch, sent):
    _administrator(db_session, chat_id="909090")

    await _a_reported_fault(db_session, monkeypatch, target_chat="909090")

    assert [chat for chat, _text in sent] == ["909090"]
