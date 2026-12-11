"""DEV-728 — a token app's UAT row carries its customer's NEX Manager in UAT, where one signs in as another person.

11.12.2026 the Director at NEX Inbox's change 7 („Správu Inboxu vidí len správca“): „Ak kliknem na URL automaticky
otvorí znova NEX Inbox s prihlásením Administrátora. V Aplikácii nie je možné zmeniť prihlásenie na iného užívateľa,
toto sa robí v NEX Managere ale tu nie je odkaz na túto aplikáciu.“ — on the proposal: „Súhlasím“.
"""

from __future__ import annotations

from backend.config.settings import settings
from backend.db.models.deploy import DeployEvent
from backend.services import claude_agent
from backend.services import deploy as deploy_service
from tests.test_deploy_service import _make_customer, _make_project, _make_user


def _deployed(db_session, user, project, customer, environment: str) -> None:
    db_session.add(
        DeployEvent(
            customer_id=customer.id,
            project_id=project.id,
            version_number="1.0.0",
            environment=environment,
            event_type="deploy",
            status="ok",
            actor_id=user.id,
            detail="",
        )
    )
    db_session.flush()


def _world(db_session, monkeypatch, tmp_path, *, manager_uat: bool = True):
    monkeypatch.setattr(claude_agent, "PROJECTS_ROOT", tmp_path)
    monkeypatch.setattr(settings, "credentials_storage_path", str(tmp_path / "creds"))
    user = _make_user(db_session)
    inbox = _make_project(db_session, user=user, slug="nex-inbox", name="NEX Inbox", auth_mode="token")
    finance = _make_project(db_session, user=user, slug="nex-finance", name="NEX Finance", auth_mode="password")
    manager = _make_project(db_session, user=user, slug="nex-manager", name="NEX Manager", auth_mode="password")
    for project in (inbox, finance, manager):
        (tmp_path / project.slug).mkdir()
        customer = _make_customer(db_session, project, slug="mager", subdomain="mager")
        if project is not manager or manager_uat:
            _deployed(db_session, user, project, customer, "uat")
    return {"user": user, "inbox": inbox, "finance": finance, "manager": manager}


def _row(db_session, w, project: str) -> dict:
    (row,) = deploy_service.build_matrix(db_session, w[project], w["user"])["rows"]
    return row


def test_a_token_app_offers_its_customers_nex_manager_in_uat(db_session, monkeypatch, tmp_path):
    w = _world(db_session, monkeypatch, tmp_path)

    row = _row(db_session, w, "inbox")

    assert row["manager_uat_url"] == "https://uat-mager-manager.icc.sk"
    assert row["uat_url"] == "https://uat-mager-inbox.icc.sk"


def test_an_app_with_its_own_sign_in_and_nex_manager_itself_offer_none(db_session, monkeypatch, tmp_path):
    w = _world(db_session, monkeypatch, tmp_path)

    assert _row(db_session, w, "finance")["manager_uat_url"] is None
    assert _row(db_session, w, "manager")["manager_uat_url"] is None


def test_a_customer_without_nex_manager_in_uat_gets_none(db_session, monkeypatch, tmp_path):
    w = _world(db_session, monkeypatch, tmp_path, manager_uat=False)

    assert _row(db_session, w, "inbox")["manager_uat_url"] is None
