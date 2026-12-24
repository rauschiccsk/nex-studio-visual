"""DEV-929 — a „UAT tester“ account works in UAT: it deploys there and changes the values the customer's UAT
installation gets of the plain settings; PROD keeps exactly what it had.

25.12.2026 two cards of NEX Team Calendar needed the Plane address of the UAT changed and the installation deployed
again — steps the Director did by hand from a note, because the tester was refused both. Director: „Súhlasím, chcem aby
v UAT si mal právo všetko robiť. UAT je len testovcie prostredie.“

What these tests hold:

1. **UAT values change, PROD does not** — a setting without a PROD value of its own gets the base value in PROD, so the
   value so far becomes its PROD value before the base one changes (an empty one where it had none); a setting with a
   PROD value of its own keeps it. The secrets are untouched.
2. **Nothing else on the card** — a secret, a PROD value, the name or any other field is refused with what the tester
   may do, and the card stays as it was; a secret is never taken as a plain setting.
3. **A deploy to UAT only** — PROD is refused before the deploy is asked for.
4. **The window reads** — the customers and what the app asks of them, never a secret value.
5. **The Manažér's edit is unchanged** — no PROD value appears when the owner changes a value.
"""

from __future__ import annotations

import uuid

import pytest

from backend.api.routes.customers import TESTER_SETTINGS_ONLY
from backend.api.routes.deploy import TESTER_UAT_ONLY
from backend.config.settings import settings as app_settings
from backend.db.models.customers import Customer
from backend.db.models.deploy import DeployEvent
from backend.db.models.projects import Project
from backend.schemas.customer import CustomerCreate
from backend.services import claude_agent, env_contract
from backend.services import customer as customer_service
from backend.services import deploy as deploy_service
from tests.test_dedo_proposal_before_the_work_starts import _bearer, _make_user
from tests.test_DEV769_a_uat_tester_only_tries_uat import _signed_in_for_real, _tester

EXAMPLE = """\
# @customer required: „Adresa Plane“
PLANE_URL=
# @customer: „Adresa servera“
SERVER_URL=
# @customer: „Adresa kalendára“
CALENDAR_URL=
# @customer-secret: „Kľúč Plane“
PLANE_API_KEY=
"""
#: Stands in for a secret — never a real one.
KEY = "plane-key-FAKE-929"


@pytest.fixture
def world(db_session, monkeypatch, tmp_path):
    """A project whose app asks three plain settings and one secret, and its customer with a PROD value of its own."""
    monkeypatch.setattr(claude_agent, "PROJECTS_ROOT", tmp_path)
    monkeypatch.setattr(app_settings, "credentials_storage_path", str(tmp_path / "creds"))
    owner = _make_user(db_session)
    slug = f"nex-team-calendar-{uuid.uuid4().hex[:6]}"
    (tmp_path / slug).mkdir()
    (tmp_path / slug / ".env.example").write_text(EXAMPLE, encoding="utf-8")
    project = Project(
        name="NEX Team Calendar",
        slug=slug,
        type="standard",
        auth_mode="token",
        description="DEV-929",
        created_by=owner.id,
    )
    db_session.add(project)
    db_session.flush()
    customer = customer_service.create(
        db_session,
        project.id,
        CustomerCreate(
            name="ICC s.r.o.",
            slug="icc",
            settings={"PLANE_URL": "https://plane.test", "SERVER_URL": "https://server.test"},
            secret_settings={"PLANE_API_KEY": KEY},
            settings_prod={"SERVER_URL": "https://server.prod"},
        ),
    )
    # Committed (to the test's savepoint), so a route's rollback of a refused request does not take the customer away.
    db_session.commit()
    _signed_in_for_real()
    return owner, project, customer, _tester(db_session)


def _patch(client, customer, user, body):
    return client.patch(f"/api/v1/customers/{customer.id}", headers=_bearer(user), json=body)


def _in(db, project, customer, environment):
    contract = customer_service.project_contract(db, project.id)
    return customer_service.environment_values(db, contract, customer, environment)


# ── 1. UAT values change, PROD does not ──────────────────────────────────────────────────────────────────────────────


class TestUatValuesChangeProdDoesNot:
    def test_a_changed_value_keeps_the_old_one_in_prod(self, client, db_session, world):
        _owner, project, customer, tester = world
        before_prod = _in(db_session, project, customer, "prod").values

        answer = _patch(client, customer, tester, {"settings": {"PLANE_URL": "https://127.0.0.1:9"}})

        assert answer.status_code == 200, answer.text
        db_session.refresh(customer)
        assert customer.settings == {"PLANE_URL": "https://127.0.0.1:9", "SERVER_URL": "https://server.test"}
        assert customer.settings_prod == {"SERVER_URL": "https://server.prod", "PLANE_URL": "https://plane.test"}
        assert _in(db_session, project, customer, "uat").values["PLANE_URL"] == "https://127.0.0.1:9"
        assert _in(db_session, project, customer, "prod").values == before_prod
        assert customer_service.read_secret_settings(db_session, customer) == {"PLANE_API_KEY": KEY}
        assert KEY not in answer.text

    def test_a_value_the_setting_did_not_have_stays_off_in_prod(self, client, db_session, world):
        _owner, project, customer, tester = world

        answer = _patch(client, customer, tester, {"settings": {"CALENDAR_URL": "https://calendar.test"}})

        assert answer.status_code == 200, answer.text
        db_session.refresh(customer)
        assert customer.settings_prod["CALENDAR_URL"] == ""
        assert _in(db_session, project, customer, "uat").values["CALENDAR_URL"] == "https://calendar.test"
        prod = _in(db_session, project, customer, "prod")
        assert "CALENDAR_URL" not in prod.values
        assert "CALENDAR_URL" in prod.switched_off

    def test_a_setting_with_its_own_prod_value_keeps_it(self, client, db_session, world):
        _owner, project, customer, tester = world

        answer = _patch(client, customer, tester, {"settings": {"SERVER_URL": "https://other.test"}})

        assert answer.status_code == 200, answer.text
        db_session.refresh(customer)
        assert customer.settings["SERVER_URL"] == "https://other.test"
        assert customer.settings_prod == {"SERVER_URL": "https://server.prod"}

    def test_a_value_taken_away_in_uat_stays_in_prod(self, client, db_session, world):
        _owner, project, customer, tester = world

        answer = _patch(client, customer, tester, {"settings": {"PLANE_URL": ""}})

        assert answer.status_code == 200, answer.text
        db_session.refresh(customer)
        assert "PLANE_URL" not in customer.settings
        assert "PLANE_URL" not in _in(db_session, project, customer, "uat").values
        assert _in(db_session, project, customer, "prod").values["PLANE_URL"] == "https://plane.test"

    def test_an_unchanged_value_writes_no_prod_value(self, client, db_session, world):
        _owner, _project, customer, tester = world

        answer = _patch(client, customer, tester, {"settings": {"PLANE_URL": "https://plane.test"}})

        assert answer.status_code == 200, answer.text
        db_session.refresh(customer)
        assert customer.settings_prod == {"SERVER_URL": "https://server.prod"}


# ── 2. nothing else on the card ─────────────────────────────────────────────────────────────────────────────────────


class TestNothingElseOnTheCard:
    @pytest.mark.parametrize(
        "body",
        [
            {"secret_settings": {"PLANE_API_KEY": "another-FAKE"}},
            {"settings_prod": {"PLANE_URL": "https://prod.test"}},
            {"secret_settings_prod": {"PLANE_API_KEY": "prod-FAKE"}},
            {"name": "Iný zákazník"},
            {"secret": "card-secret-FAKE"},
            {"settings": {"PLANE_URL": "https://x.test"}, "notes": "poznámka"},
            {"settings": {"PLANE_URL": "https://x.test"}, "language": "en"},
            {},
        ],
    )
    def test_anything_but_the_uat_values_is_refused_and_the_card_stays(self, client, db_session, world, body):
        _owner, _project, customer, tester = world
        before = (customer.name, dict(customer.settings), dict(customer.settings_prod), customer.notes)

        answer = _patch(client, customer, tester, body)

        assert (answer.status_code, answer.json()["detail"]) == (403, TESTER_SETTINGS_ONLY)
        db_session.refresh(customer)
        assert (customer.name, customer.settings, customer.settings_prod, customer.notes) == before
        assert customer_service.read_secret_settings(db_session, customer) == {"PLANE_API_KEY": KEY}

    def test_a_secret_is_never_taken_as_a_plain_setting(self, client, db_session, world):
        _owner, _project, customer, tester = world

        answer = _patch(client, customer, tester, {"settings": {"PLANE_API_KEY": "readable-FAKE"}})

        assert answer.status_code == 422, answer.text
        assert "PLANE_API_KEY" in answer.json()["detail"]
        db_session.refresh(customer)
        assert "PLANE_API_KEY" not in customer.settings


# ── 3. a deploy to UAT only ──────────────────────────────────────────────────────────────────────────────────────────


class TestADeployToUatOnly:
    @pytest.fixture
    def asked(self, monkeypatch):
        calls: list[dict] = []

        async def _deploy(db, customer_id, **kwargs):
            calls.append(kwargs)
            customer = db.get(Customer, customer_id)
            event = DeployEvent(
                customer_id=customer_id,
                project_id=customer.project_id,
                version_number=kwargs["version_number"],
                environment=kwargs["environment"],
                event_type="deploy",
                status="ok",
                detail="OK",
            )
            db.add(event)
            db.flush()
            return deploy_service.DeployOutcome(event, "https://uat.test", None)

        monkeypatch.setattr(deploy_service, "deploy", _deploy)
        return calls

    def test_a_tester_deploys_to_uat_under_its_own_name(self, client, world, asked):
        _owner, _project, customer, tester = world

        answer = client.post(
            f"/api/v1/customers/{customer.id}/deploy",
            headers=_bearer(tester),
            json={"version_number": "0.3.0", "environment": "uat"},
        )

        assert answer.status_code == 200, answer.text
        assert [(c["environment"], c["actor_id"], c["force_fresh"]) for c in asked] == [("uat", tester.id, False)]

    def test_a_tester_builds_uat_anew(self, client, world, asked):
        _owner, _project, customer, tester = world

        answer = client.post(
            f"/api/v1/customers/{customer.id}/deploy",
            headers=_bearer(tester),
            json={"version_number": "0.3.0", "environment": "uat", "force_fresh": True},
        )

        assert answer.status_code == 200, answer.text
        assert [(c["environment"], c["force_fresh"]) for c in asked] == [("uat", True)]

    def test_prod_is_refused_before_the_deploy_is_asked_for(self, client, world, asked):
        _owner, _project, customer, tester = world

        answer = client.post(
            f"/api/v1/customers/{customer.id}/deploy",
            headers=_bearer(tester),
            json={"version_number": "0.3.0", "environment": "prod"},
        )

        assert (answer.status_code, answer.json()["detail"]) == (403, TESTER_UAT_ONLY)
        assert asked == []


# ── 4. the window reads ──────────────────────────────────────────────────────────────────────────────────────────────


class TestTheWindowReads:
    def test_the_customers_with_the_names_of_the_secrets_only(self, client, world):
        _owner, project, _customer, tester = world

        answer = client.get(f"/api/v1/projects/{project.slug}/customers", headers=_bearer(tester))

        assert answer.status_code == 200, answer.text
        assert KEY not in answer.text
        (row,) = answer.json()
        assert row["settings"] == {"PLANE_URL": "https://plane.test", "SERVER_URL": "https://server.test"}
        assert row["secret_settings_set"] == ["PLANE_API_KEY"]

    def test_what_the_app_asks_of_the_customer(self, client, world):
        _owner, project, _customer, tester = world

        answer = client.get(f"/api/v1/projects/{project.slug}/customer-settings", headers=_bearer(tester))

        assert answer.status_code == 200, answer.text
        kinds = {s["key"]: s["kind"] for s in answer.json()["settings"]}
        assert kinds == {
            "PLANE_URL": env_contract.CUSTOMER,
            "SERVER_URL": env_contract.CUSTOMER,
            "CALENDAR_URL": env_contract.CUSTOMER,
            "PLANE_API_KEY": env_contract.CUSTOMER_SECRET,
        }

    def test_a_secret_is_never_shown_to_a_tester(self, client, world):
        _owner, _project, customer, tester = world

        answer = client.get(f"/api/v1/customers/{customer.id}/secrets/PLANE_API_KEY", headers=_bearer(tester))

        assert answer.status_code == 403
        assert KEY not in answer.text


# ── 5. the Manažér's edit is unchanged ───────────────────────────────────────────────────────────────────────────────


def test_the_owner_changes_the_value_for_uat_and_prod_alike(client, db_session, world):
    owner, project, customer, _tester_account = world

    answer = _patch(
        client, customer, owner, {"settings": {"PLANE_URL": "https://plane.new", "SERVER_URL": "https://server.test"}}
    )

    assert answer.status_code == 200, answer.text
    db_session.refresh(customer)
    assert customer.settings_prod == {"SERVER_URL": "https://server.prod"}
    assert _in(db_session, project, customer, "prod").values["PLANE_URL"] == "https://plane.new"
