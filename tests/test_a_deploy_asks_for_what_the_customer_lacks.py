"""DEV-584, DEV-585 — what a customer lacks before a deploy is known before the click: the matrix row asks for it, the
deploy stops on it before anything changes, and Sprievodca says it in its step UAT or PROD.

01.12.2026 the Director met NEX Finance's missing settings only after „Nasadiť“, in a sentence sending him out of
Sprievodca to Zákazníci; two of them were the address and the key of NEX DualBook, which ran nowhere yet. Director:
„Ak nejaké nastavenia chýbajú Sprievodca musí ich vypítať, aby nebolo potrebné opustiť Sprievodcu“ — „Súhlasím“.
"""

from __future__ import annotations

import uuid

import pytest

from backend.config.settings import settings
from backend.db.models.deploy import DeployEvent
from backend.db.models.journeys import Journey
from backend.schemas.customer import CustomerUpdate
from backend.services import claude_agent, deploy_readiness, env_contract, journeys
from backend.services import customer as customer_service
from backend.services import deploy as deploy_service
from tests.test_an_app_gets_its_admin_and_the_customers_settings import _RecordingRunner
from tests.test_deploy_service import _deploy, _make_customer, _make_project, _make_user, _make_version

#: NEX Finance's ``.env.example`` with the links DEV-585 gives it and the one secret the Manažér enters.
FINANCE = (
    "# @app-url required: nex-dualbook\n"
    "NEX_DUALBOOK_BASE_URL=\n"
    "# @app-secret required: nex-dualbook NEX_FINANCE_API_KEY\n"
    "NEX_DUALBOOK_API_KEY=\n"
    "# @customer-secret required: „Ročný kód predplatného Claude (claude setup-token)“\n"
    "CLAUDE_CODE_OAUTH_TOKEN=\n"
)
CLAUDE = "Ročný kód predplatného Claude (claude setup-token)"


def _world(db_session, monkeypatch, tmp_path, example: str = FINANCE):
    monkeypatch.setattr(claude_agent, "PROJECTS_ROOT", tmp_path)
    monkeypatch.setattr(settings, "credentials_storage_path", str(tmp_path / "creds"))
    (tmp_path / "nex-finance").mkdir()
    (tmp_path / "nex-finance" / ".env.example").write_text(example, encoding="utf-8")
    user = _make_user(db_session)
    finance = _make_project(db_session, user=user, slug="nex-finance", name="NEX Finance", auth_mode="password")
    version = _make_version(db_session, finance, "0.1.0")
    mager = _make_customer(db_session, finance, slug="mager", subdomain="mager")
    mager.name = "MÁGERSTAV s.r.o."
    dualbook = _make_project(db_session, user=user, slug="nex-dualbook", name="NEX DualBook", auth_mode="password")
    db_session.flush()
    return {"user": user, "finance": finance, "version": version, "mager": mager, "dualbook": dualbook}


def _dualbook_runs(db_session, w, environment: str, customer: str = "mager") -> None:
    theirs = _make_customer(db_session, w["dualbook"], slug=customer, subdomain=customer)
    db_session.add(
        DeployEvent(
            customer_id=theirs.id,
            project_id=w["dualbook"].id,
            version_number="0.2.1",
            environment=environment,
            event_type="deploy",
            status="ok",
            actor_id=w["user"].id,
            detail="",
        )
    )
    db_session.flush()


def _row(db_session, w) -> dict:
    (row,) = deploy_service.build_matrix(db_session, w["finance"], w["user"])["rows"]
    return row


def _enter_claude(db_session, w) -> None:
    customer_service.update(db_session, w["mager"].id, CustomerUpdate(secret_settings={"CLAUDE_CODE_OAUTH_TOKEN": "k"}))


# --- the matrix row ---------------------------------------------------------------------------------------------------


def test_the_row_says_what_is_missing_before_the_click(db_session, monkeypatch, tmp_path):
    w = _world(db_session, monkeypatch, tmp_path)

    missing = _row(db_session, w)["uat_missing"]

    assert missing["settings"] == [
        # DEV-873: ``switched_off`` — not missing because the setting is switched off in PROD
        {
            "key": "CLAUDE_CODE_OAUTH_TOKEN",
            "kind": "customer_secret",
            "label": CLAUDE,
            "group": "",
            "hint": "",
            "switched_off": False,
        }
    ]
    assert missing["admin_password"] is False
    assert missing["apps"] == [{"slug": "nex-dualbook", "name": "NEX DualBook"}]
    assert missing["said"] == [
        # DEV-590: the sentence names the app the setting is for — MÁGERSTAV is a customer of four apps.
        f"Aplikácii NEX Finance u zákazníka MÁGERSTAV s.r.o. chýba {CLAUDE} — doplň to priamo v jeho riadku.",
        "NEX Finance potrebuje u zákazníka MÁGERSTAV s.r.o. najprv NEX DualBook v UAT — nasaď ich tam; prepojenie "
        "potom NEX Studio Visual doplní samo.",
    ]


def test_the_other_app_counts_per_environment_and_an_entered_setting_is_no_longer_asked(
    db_session, monkeypatch, tmp_path
):
    w = _world(db_session, monkeypatch, tmp_path)
    _enter_claude(db_session, w)
    _dualbook_runs(db_session, w, "uat")

    row = _row(db_session, w)

    assert (row["uat_missing"]["settings"], row["uat_missing"]["apps"], row["uat_missing"]["said"]) == ([], [], [])
    assert row["prod_missing"]["apps"] == [{"slug": "nex-dualbook", "name": "NEX DualBook"}]


def test_another_customer_of_the_other_app_is_not_this_one(db_session, monkeypatch, tmp_path):
    w = _world(db_session, monkeypatch, tmp_path)
    _dualbook_runs(db_session, w, "uat", customer="skit")

    assert _row(db_session, w)["uat_missing"]["apps"] == [{"slug": "nex-dualbook", "name": "NEX DualBook"}]


def test_an_app_founding_its_admin_from_the_customers_password_asks_for_it(db_session, monkeypatch, tmp_path):
    w = _world(db_session, monkeypatch, tmp_path, example="ADMIN_INITIAL_PASSWORD=\n")

    missing = _row(db_session, w)["uat_missing"]

    assert missing["admin_password"] is True
    assert missing["said"] == [
        "Aplikácii NEX Finance u zákazníka MÁGERSTAV s.r.o. chýba Inicializačné heslo administrátora — doplň to "
        "priamo v jeho riadku."
    ]


# --- the deploy -------------------------------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_the_deploy_stops_before_anything_changes_while_the_other_app_does_not_run(
    db_session, monkeypatch, tmp_path
):
    w = _world(db_session, monkeypatch, tmp_path)
    _enter_claude(db_session, w)
    _dualbook_runs(db_session, w, "prod")  # not UAT
    runner = _RecordingRunner()

    with pytest.raises(ValueError) as stopped:
        await _deploy(db_session, w["mager"], version_number="0.1.0", environment="uat", actor=w["user"], runner=runner)

    assert str(stopped.value) == (
        "Nasadenie sa nedá spustiť: NEX Finance potrebuje u zákazníka MÁGERSTAV s.r.o. najprv NEX DualBook v UAT — "
        "nasaď ich tam; prepojenie potom NEX Studio Visual doplní samo."
    )
    assert runner.calls == []


@pytest.mark.asyncio
async def test_with_the_other_app_running_the_deploy_goes_on(db_session, monkeypatch, tmp_path):
    w = _world(db_session, monkeypatch, tmp_path)
    _enter_claude(db_session, w)
    _dualbook_runs(db_session, w, "uat")
    runner = _RecordingRunner()

    event, _url, _bumped = await _deploy(
        db_session, w["mager"], version_number="0.1.0", environment="uat", actor=w["user"], runner=runner
    )

    assert event.status == "ok"
    assert runner.customer_values == {"CLAUDE_CODE_OAUTH_TOKEN": "k"}  # the links are the provisioner's to write


# --- Sprievodca -------------------------------------------------------------------------------------------------------


def test_sprievodca_says_it_in_its_step_uat_and_prod():
    built = journeys.Facts(
        kind="new_app",
        idea_state="founded",
        project_slug="nex-finance",
        project_name="NEX Finance",
        version_id=uuid.uuid4(),
        version_number="0.1.0",
        version_status="done",
        stage="done",
        uat_missing=("Zákazníkovi MÁGERSTAV s.r.o. chýba X — doplň to priamo v jeho riadku.",),
    )

    assert journeys.derive(built).sentence == (
        "Verzia je hotová — pred nasadením do UAT: Zákazníkovi MÁGERSTAV s.r.o. chýba X — doplň to priamo v jeho "
        "riadku."
    )
    assert journeys.derive(built).target.path == "/uat"
    accepted = journeys.Facts(**{**built.__dict__, "uat_deployed": True, "accepted": True, "prod_missing": ("Y.",)})
    assert journeys.derive(accepted).sentence == "Verzia je akceptovaná — pred nasadením do PROD: Y."


def test_sprievodca_reads_it_from_the_records(db_session, monkeypatch, tmp_path):
    w = _world(db_session, monkeypatch, tmp_path)
    w["version"].status = "done"
    journey = Journey(user_id=w["user"].id, kind="change_app", project_id=w["finance"].id, version_id=w["version"].id)
    db_session.add(journey)
    db_session.flush()

    facts = journeys.facts_of(db_session, journey)

    assert facts.uat_missing == tuple(
        deploy_readiness.sentences(
            deploy_readiness.of_customer(
                db_session,
                env_contract.for_project(tmp_path / "nex-finance"),
                w["mager"],
                "uat",
                legacy_admin=False,
            ),
            app="NEX Finance",
            customer="MÁGERSTAV s.r.o.",
            environment="uat",
        )
    )
    assert len(facts.uat_missing) == 2
