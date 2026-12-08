"""DEV-673 — Dedo proposes values of a customer's settings; the Manažér takes them with one click or turns them down.

08.12.2026 Dedo handed twelve addresses of the NEX Genesis servers for NEX DualBook at MÁGERSTAV as a table and the
Manažér copied them one by one into Zákazníci → Upraviť zákazníka. Director: „Navrhni niečo aby som to nemusel takto po
jednom copy-paste prenášať.“ — on the proposal (Dedo proposes, the Manažér takes it with one click, secrets never this
way): „Súhlasím, založ tikety.“ — „Súhlasím, implementuj DEV-672 a DEV-673.“
"""

from __future__ import annotations

import uuid

import pytest

from backend.config.settings import settings
from backend.core import dedo_auth
from backend.db.models.customers import Customer
from backend.db.models.dedo_proposal import APPLIED, REJECTED, SUPERSEDED, DedoSettingsProposal
from backend.db.models.foundation import User, UserSession
from backend.db.models.projects import Project
from backend.services import auth as auth_service
from backend.services import claude_agent

_TOKEN = "e" * 64

EXAMPLE = (
    "# @group: „Servery NEX Genesis“\n"
    "# @customer: „Adresa servera odberateľských faktúr“\n"
    "GENESIS_URL_OFA=\n"
    "# @customer: „Adresa servera dodacích listov“\n"
    "GENESIS_URL_DDL=\n"
    "# @customer-secret: „Heslo k WebDAV banky“\n"
    "BANK_WEBDAV_PASSWORD=\n"
)


@pytest.fixture()
def dedo_token(monkeypatch) -> str:
    monkeypatch.setattr(settings, "dedo_api_token", _TOKEN)
    return _TOKEN


@pytest.fixture()
def world(db_session, monkeypatch, tmp_path):
    user = User(
        username=f"u_{uuid.uuid4().hex[:8]}", email=f"{uuid.uuid4().hex[:8]}@example.com", password_hash="x", role="ri"
    )
    db_session.add(user)
    db_session.flush()
    db_session.add(UserSession(user_id=user.id, token_version=0))
    project = Project(
        name="NEX DualBook",
        slug=f"dualbook-{uuid.uuid4().hex[:8]}",
        type="standard",
        auth_mode="token",
        description="d",
        created_by=user.id,
    )
    db_session.add(project)
    db_session.flush()
    (tmp_path / project.slug).mkdir()
    (tmp_path / project.slug / ".env.example").write_text(EXAMPLE, encoding="utf-8")
    monkeypatch.setattr(claude_agent, "PROJECTS_ROOT", tmp_path)
    customer = Customer(
        project_id=project.id,
        name="MÁGERSTAV s.r.o.",
        slug=f"mager-{uuid.uuid4().hex[:6]}",
        settings={"GENESIS_URL_DDL": "http://stara:9106"},
    )
    db_session.add(customer)
    db_session.commit()
    return user, customer


def _propose(client, customer_id, values):
    return client.post(
        f"/api/v1/dedo/customers/{customer_id}/settings-proposals",
        headers={dedo_auth.DEDO_TOKEN_HEADER: _TOKEN},
        json={"settings": values},
    )


def _bearer(user: User) -> dict[str, str]:
    token, _ = auth_service.create_access_token(user, 0, 60)
    return {"Authorization": f"Bearer {token}"}


def _open(client, user, customer_id):
    return client.get(f"/api/v1/customers/{customer_id}/dedo-settings-proposal", headers=_bearer(user))


def _decide(client, user, customer_id, proposal_id, verb):
    return client.post(
        f"/api/v1/customers/{customer_id}/dedo-settings-proposal/{verb}",
        headers=_bearer(user),
        json={"proposal_id": str(proposal_id)},
    )


# --- Dedo proposes --------------------------------------------------------------------------------------------------


def test_dedo_proposes_plain_settings_and_the_manazer_sees_name_today_and_proposed(client, world, dedo_token):
    user, customer = world

    answer = _propose(
        client, customer.id, {"GENESIS_URL_OFA": "http://mock:9105", "GENESIS_URL_DDL": "http://mock:9106"}
    )

    assert answer.status_code == 201, answer.text
    assert answer.json()["status"] == "proposed"
    seen = _open(client, user, customer.id).json()
    assert seen["items"] == [
        {
            "key": "GENESIS_URL_OFA",
            "label": "Adresa servera odberateľských faktúr",
            "current": "",
            "proposed": "http://mock:9105",
        },
        {
            "key": "GENESIS_URL_DDL",
            "label": "Adresa servera dodacích listov",
            "current": "http://stara:9106",
            "proposed": "http://mock:9106",
        },
    ]


@pytest.mark.parametrize(
    ("values", "said"),
    [
        (
            {"BANK_WEBDAV_PASSWORD": "tajne"},
            "Návrh sa nezapísal: BANK_WEBDAV_PASSWORD je tajomstvo — tajomstvá zadáva Manažér sám, "
            "Dedo ich nenavrhuje.",
        ),
        ({"NOT_ASKED": "x"}, "Návrh sa nezapísal: NOT_ASKED aplikácia od zákazníka nepýta."),
        ({"GENESIS_URL_OFA": "  "}, "Návrh sa nezapísal: GENESIS_URL_OFA nemá hodnotu."),
    ],
    ids=["secret", "unknown", "empty"],
)
def test_a_secret_a_setting_not_asked_for_and_an_empty_value_are_refused_with_the_reason(
    client, db_session, world, dedo_token, values, said
):
    _user, customer = world

    answer = _propose(client, customer.id, values)

    assert answer.status_code == 409
    assert answer.json()["detail"] == said
    assert db_session.query(DedoSettingsProposal).filter_by(customer_id=customer.id).count() == 0


def test_an_empty_proposal_and_an_unknown_customer_are_refused(client, world, dedo_token):
    _user, customer = world

    assert _propose(client, customer.id, {}).status_code == 422
    assert _propose(client, uuid.uuid4(), {"GENESIS_URL_OFA": "x"}).status_code == 404


def test_the_door_needs_dedos_token(client, world, dedo_token):
    _user, customer = world

    answer = client.post(
        f"/api/v1/dedo/customers/{customer.id}/settings-proposals", json={"settings": {"GENESIS_URL_OFA": "x"}}
    )

    assert answer.status_code in (401, 403)


# --- the Manažér takes it or not ------------------------------------------------------------------------------------


def test_pouzit_joins_the_values_to_the_customers_settings_under_the_manazer(client, db_session, world, dedo_token):
    user, customer = world
    proposal_id = _propose(client, customer.id, {"GENESIS_URL_OFA": "http://mock:9105"}).json()["id"]

    answer = _decide(client, user, customer.id, proposal_id, "apply")

    assert answer.status_code == 200, answer.text
    db_session.expire_all()
    assert db_session.get(Customer, customer.id).settings == {
        "GENESIS_URL_DDL": "http://stara:9106",
        "GENESIS_URL_OFA": "http://mock:9105",
    }
    row = db_session.get(DedoSettingsProposal, uuid.UUID(proposal_id))
    assert (row.status, row.resolved_by) == (APPLIED, user.id)
    assert _open(client, user, customer.id).json() is None


def test_zamietnut_changes_nothing_of_the_customer(client, db_session, world, dedo_token):
    user, customer = world
    proposal_id = _propose(client, customer.id, {"GENESIS_URL_DDL": "http://mock:9106"}).json()["id"]

    assert _decide(client, user, customer.id, proposal_id, "reject").status_code == 204

    db_session.expire_all()
    assert db_session.get(Customer, customer.id).settings == {"GENESIS_URL_DDL": "http://stara:9106"}
    assert db_session.get(DedoSettingsProposal, uuid.UUID(proposal_id)).status == REJECTED
    again = _decide(client, user, customer.id, proposal_id, "apply")
    assert (again.status_code, again.json()["detail"]) == (409, "Tento návrh bol medzitým zamietnutý.")


def test_a_newer_proposal_is_not_taken_in_place_of_the_one_on_the_screen(client, db_session, world, dedo_token):
    user, customer = world
    older = _propose(client, customer.id, {"GENESIS_URL_OFA": "http://a:9105"}).json()["id"]
    newer = _propose(client, customer.id, {"GENESIS_URL_OFA": "http://b:9105"}).json()["id"]

    answer = _decide(client, user, customer.id, older, "apply")

    assert (answer.status_code, answer.json()["detail"]) == (
        409,
        "Dedo medzitým navrhol novšie hodnoty; tento návrh už neplatí.",
    )
    assert db_session.get(DedoSettingsProposal, uuid.UUID(older)).status == SUPERSEDED
    assert _open(client, user, customer.id).json()["id"] == newer


def test_a_proposal_of_another_customer_is_not_found_here(client, db_session, world, dedo_token):
    user, customer = world
    proposal_id = _propose(client, customer.id, {"GENESIS_URL_OFA": "http://mock:9105"}).json()["id"]
    other = Customer(project_id=customer.project_id, name="ICC s.r.o.", slug=f"icc-{uuid.uuid4().hex[:6]}", settings={})
    db_session.add(other)
    db_session.commit()

    answer = _decide(client, user, other.id, proposal_id, "apply")

    assert (answer.status_code, answer.json()["detail"]) == (404, "Taký návrh pri tomto zákazníkovi nie je.")


def test_the_manazers_routes_need_a_signed_in_person(client, world, dedo_token):
    _user, customer = world

    assert client.get(f"/api/v1/customers/{customer.id}/dedo-settings-proposal").status_code == 401
