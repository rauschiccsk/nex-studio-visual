"""DEV-873 — a customer setting may have its own value for PROD.

A customer's settings (``@customer`` / ``@customer-secret`` in the app's ``.env.example``) were kept once per customer
and the same value went to UAT and to PROD. NEX DualBook for MÁGERSTAV has twelve addresses of NEX Genesis servers that
exist only next to UAT; a PROD deploy would have got the same addresses, which do not exist on the PROD machine. Now the
Manažér may give any setting a value of its own for PROD — or an empty one, which switches the setting off in PROD.
Without a PROD value one value holds for both environments, as before.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.config.settings import settings
from backend.schemas.customer import CustomerCreate, CustomerUpdate
from backend.services import claude_agent, deploy_readiness, env_contract
from backend.services import customer as customer_service
from backend.services import deploy as deploy_service
from backend.services import uat_provisioner as P
from tests.test_deploy_service import _deploy, _FakeRunner, _make_project, _make_user, _make_version
from tests.test_poradca_tools_db import _Ctx

#: NEX DualBook's ``.env.example``, the part this ticket is about (two of the twelve addresses and the key).
DUALBOOK = """\
# @group: „Servery NEX Genesis“
# @customer required: „Adresa hlavného servera NEX Genesis“
GENESIS_URL_MAIN=
# @customer: „Adresa servera skladu NEX Genesis“
GENESIS_URL_STORE=
# @customer-secret: „Kľúč k rozhraniu NEX Genesis“
GENESIS_API_KEY=
"""
MAIN_LABEL = "Adresa hlavného servera NEX Genesis"
UAT_MAIN = "http://genesis-test.example:8080"
PROD_MAIN = "http://genesis.example:8080"
UAT_STORE = "http://store-test.example:8080"
PROD_STORE = "http://store.example:8080"
#: Stand in for the keys — never real ones.
UAT_KEY = "uat-key-FAKE-873"
PROD_KEY = "prod-key-FAKE-873"


class _Runner(_FakeRunner):
    """A runner that keeps what the deploy hands it of the customer's settings."""

    def __init__(self):
        super().__init__()
        self.handed: list[dict] = []

    async def __call__(self, *, customer_values=None, settings_switched_off=None, **kwargs):
        self.handed.append({"values": customer_values, "switched_off": settings_switched_off})
        return await super().__call__(**kwargs)


def _world(db_session, monkeypatch, tmp_path, **customer):
    monkeypatch.setattr(claude_agent, "PROJECTS_ROOT", tmp_path)
    monkeypatch.setattr(settings, "credentials_storage_path", str(tmp_path / "creds"))
    (tmp_path / "nex-dualbook").mkdir()
    (tmp_path / "nex-dualbook" / ".env.example").write_text(DUALBOOK, encoding="utf-8")
    user = _make_user(db_session)
    project = _make_project(db_session, user=user, slug="nex-dualbook", name="NEX DualBook", auth_mode="password")
    _make_version(db_session, project, "0.1.0")
    mager = customer_service.create(
        db_session,
        project.id,
        CustomerCreate(name="MÁGERSTAV s.r.o.", slug="mager", subdomain="mager", **customer),
    )
    return user, project, mager


async def _deploy_both(db_session, user, customer) -> _Runner:
    runner = _Runner()
    await _deploy(db_session, customer, version_number="0.1.0", environment="uat", actor=user, runner=runner)
    deploy_service.accept(db_session, customer.id, "0.1.0", user.id)
    await _deploy(db_session, customer, version_number="0.1.0", environment="prod", actor=user, runner=runner)
    return runner


# --- the deploy -------------------------------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_deploy_to_uat_and_to_prod_each_gets_its_own_value(db_session, monkeypatch, tmp_path):
    user, _project, mager = _world(
        db_session,
        monkeypatch,
        tmp_path,
        settings={"GENESIS_URL_MAIN": UAT_MAIN, "GENESIS_URL_STORE": UAT_STORE},
        secret_settings={"GENESIS_API_KEY": UAT_KEY},
        settings_prod={"GENESIS_URL_MAIN": PROD_MAIN},
        secret_settings_prod={"GENESIS_API_KEY": PROD_KEY},
    )

    uat, prod = (await _deploy_both(db_session, user, mager)).handed

    assert uat["values"] == {"GENESIS_URL_MAIN": UAT_MAIN, "GENESIS_URL_STORE": UAT_STORE, "GENESIS_API_KEY": UAT_KEY}
    assert prod["values"] == {
        "GENESIS_URL_MAIN": PROD_MAIN,
        "GENESIS_URL_STORE": UAT_STORE,  # no PROD value of its own: the same as in UAT
        "GENESIS_API_KEY": PROD_KEY,
    }
    assert not uat["switched_off"] and not prod["switched_off"]


@pytest.mark.asyncio
async def test_without_a_prod_value_both_environments_get_the_same(db_session, monkeypatch, tmp_path):
    user, _project, mager = _world(
        db_session,
        monkeypatch,
        tmp_path,
        settings={"GENESIS_URL_MAIN": UAT_MAIN},
        secret_settings={"GENESIS_API_KEY": UAT_KEY},
    )

    uat, prod = (await _deploy_both(db_session, user, mager)).handed

    assert uat["values"] == prod["values"] == {"GENESIS_URL_MAIN": UAT_MAIN, "GENESIS_API_KEY": UAT_KEY}
    assert mager.settings_prod is None and mager.settings_prod_credential_id is None, "nothing new is stored"


@pytest.mark.asyncio
async def test_an_empty_prod_value_switches_the_setting_off_in_prod(db_session, monkeypatch, tmp_path):
    user, _project, mager = _world(
        db_session,
        monkeypatch,
        tmp_path,
        settings={"GENESIS_URL_MAIN": UAT_MAIN, "GENESIS_URL_STORE": UAT_STORE},
        secret_settings={"GENESIS_API_KEY": UAT_KEY},
        settings_prod={"GENESIS_URL_STORE": ""},
        secret_settings_prod={"GENESIS_API_KEY": ""},
    )

    uat, prod = (await _deploy_both(db_session, user, mager)).handed

    assert uat["values"] == {"GENESIS_URL_MAIN": UAT_MAIN, "GENESIS_URL_STORE": UAT_STORE, "GENESIS_API_KEY": UAT_KEY}
    assert prod["values"] == {"GENESIS_URL_MAIN": UAT_MAIN}, "a setting switched off is not handed to PROD"
    assert prod["switched_off"] == frozenset({"GENESIS_URL_STORE", "GENESIS_API_KEY"}), (
        "the installation is told to drop what it may still have"
    )
    assert not uat["switched_off"]


@pytest.mark.asyncio
async def test_a_required_setting_switched_off_in_prod_stops_only_the_prod_deploy(db_session, monkeypatch, tmp_path):
    user, _project, mager = _world(
        db_session,
        monkeypatch,
        tmp_path,
        settings={"GENESIS_URL_MAIN": UAT_MAIN},
        settings_prod={"GENESIS_URL_MAIN": ""},
    )
    runner = _Runner()
    await _deploy(db_session, mager, version_number="0.1.0", environment="uat", actor=user, runner=runner)
    deploy_service.accept(db_session, mager.id, "0.1.0", user.id)

    with pytest.raises(ValueError) as stopped:
        await _deploy(db_session, mager, version_number="0.1.0", environment="prod", actor=user, runner=runner)

    assert str(stopped.value) == (
        f"Nasadenie sa nedá spustiť: Zákazníkovi chýbajú povinné nastavenia: {MAIN_LABEL} (v PROD vypnuté). Doplň ich "
        "v riadku zákazníka na stránke UAT či PROD."
    )
    assert len(runner.handed) == 1, "only the UAT deploy reached the installation"


# --- what is missing before the click: the matrix, Sprievodca, Poradca -----------------------------------------------


def test_a_required_setting_switched_off_in_prod_is_missing_for_prod_only(db_session, monkeypatch, tmp_path):
    user, project, mager = _world(
        db_session,
        monkeypatch,
        tmp_path,
        settings={"GENESIS_URL_MAIN": UAT_MAIN},
        settings_prod={"GENESIS_URL_MAIN": ""},
    )

    (row,) = deploy_service.build_matrix(db_session, project, user)["rows"]

    assert row["uat_missing"]["settings"] == [] and row["uat_missing"]["said"] == []
    assert row["prod_missing"]["settings"] == [
        {
            "key": "GENESIS_URL_MAIN",
            "kind": "customer",
            "label": MAIN_LABEL,
            "group": "Servery NEX Genesis",
            "hint": "",
            "switched_off": True,
        }
    ]
    assert row["prod_missing"]["said"] == [
        f"Aplikácii NEX DualBook u zákazníka MÁGERSTAV s.r.o. chýba {MAIN_LABEL} (v PROD vypnuté) — doplň to priamo "
        "v jeho riadku."
    ]
    contract = env_contract.for_project(tmp_path / "nex-dualbook")
    assert deploy_readiness.of_customer(db_session, contract, mager, "uat", legacy_admin=False).ready


def test_a_prod_value_of_a_required_setting_is_enough_for_prod(db_session, monkeypatch, tmp_path):
    """The PROD value counts on its own — UAT still asks for the base value it lacks."""
    user, project, _mager = _world(db_session, monkeypatch, tmp_path, settings_prod={"GENESIS_URL_MAIN": PROD_MAIN})

    (row,) = deploy_service.build_matrix(db_session, project, user)["rows"]

    assert [s["key"] for s in row["uat_missing"]["settings"]] == ["GENESIS_URL_MAIN"]
    assert row["prod_missing"]["settings"] == []


@pytest.mark.asyncio
async def test_poradca_reads_which_value_holds_where_never_a_secret(db_session, monkeypatch, tmp_path):
    from backend.services.poradca import tools as poradca_tools

    user, project, _mager = _world(
        db_session,
        monkeypatch,
        tmp_path,
        settings={"GENESIS_URL_MAIN": UAT_MAIN, "GENESIS_URL_STORE": UAT_STORE},
        secret_settings={"GENESIS_API_KEY": UAT_KEY},
        settings_prod={"GENESIS_URL_MAIN": "", "GENESIS_URL_STORE": PROD_STORE},
        secret_settings_prod={"GENESIS_API_KEY": PROD_KEY},
    )
    db_session.flush()
    monkeypatch.setattr(poradca_tools, "SessionLocal", lambda: _Ctx(db_session))

    out = await poradca_tools.PoradcaTools(project_id=project.id, version_id=None, user_id=user.id).zakaznici({})

    assert f"  {MAIN_LABEL} (GENESIS_URL_MAIN, povinné): {UAT_MAIN}; v PROD: vypnuté" in out
    assert f"  Adresa servera skladu NEX Genesis (GENESIS_URL_STORE): {UAT_STORE}; v PROD: {PROD_STORE}" in out
    assert "  Kľúč k rozhraniu NEX Genesis (GENESIS_API_KEY): uložené; v PROD: vlastné, uložené" in out
    assert "  Nastavenia nasadenie do UAT nezastavia." in out
    assert (
        f"  Nasadenie do PROD sa nedá spustiť: Zákazníkovi chýbajú povinné nastavenia: {MAIN_LABEL} (v PROD vypnuté)."
        in out
    )
    assert UAT_KEY not in out and PROD_KEY not in out


# --- the customer -----------------------------------------------------------------------------------------------------


def test_a_prod_value_is_changed_switched_off_and_removed_again(db_session, monkeypatch, tmp_path):
    _user, _project, mager = _world(
        db_session,
        monkeypatch,
        tmp_path,
        settings={"GENESIS_URL_MAIN": UAT_MAIN, "GENESIS_URL_STORE": UAT_STORE},
        settings_prod={"GENESIS_URL_MAIN": PROD_MAIN},
        secret_settings_prod={"GENESIS_API_KEY": PROD_KEY},
    )

    customer_service.update(db_session, mager.id, CustomerUpdate(settings_prod={"GENESIS_URL_STORE": ""}))
    assert mager.settings_prod == {"GENESIS_URL_MAIN": PROD_MAIN, "GENESIS_URL_STORE": ""}, (
        "a PROD value not named stays; an empty one is kept as switched off"
    )

    customer_service.update(
        db_session,
        mager.id,
        CustomerUpdate(settings_prod={"GENESIS_URL_MAIN": None}, secret_settings_prod={"GENESIS_API_KEY": None}),
    )
    assert mager.settings_prod == {"GENESIS_URL_STORE": ""}, "null takes the PROD value away: the same as UAT again"
    assert customer_service.prod_secret_setting_keys(db_session, mager) == ([], [])

    customer_service.update(db_session, mager.id, CustomerUpdate(settings_prod={"GENESIS_URL_STORE": None}))
    assert mager.settings_prod is None, "no PROD value left is no PROD values at all"
    assert mager.settings == {"GENESIS_URL_MAIN": UAT_MAIN, "GENESIS_URL_STORE": UAT_STORE}, "the base stays"


def test_the_prod_secrets_live_in_the_credentials_store_apart_from_the_base_ones(db_session, monkeypatch, tmp_path):
    _user, _project, mager = _world(
        db_session,
        monkeypatch,
        tmp_path,
        secret_settings={"GENESIS_API_KEY": UAT_KEY},
        secret_settings_prod={"GENESIS_API_KEY": PROD_KEY},
    )

    assert PROD_KEY not in json.dumps(mager.settings_prod)
    assert mager.settings_prod_credential_id not in (None, mager.settings_credential_id)
    stored = list(Path(settings.credentials_storage_path).glob("*-settings-prod.md"))
    assert len(stored) == 1 and json.loads(stored[0].read_text(encoding="utf-8")) == {"GENESIS_API_KEY": PROD_KEY}
    assert customer_service.read_secret_settings(db_session, mager) == {"GENESIS_API_KEY": UAT_KEY}

    customer_service.update(db_session, mager.id, CustomerUpdate(secret_settings_prod={"GENESIS_API_KEY": ""}))
    assert customer_service.prod_secret_setting_keys(db_session, mager) == ([], ["GENESIS_API_KEY"])


@pytest.mark.parametrize(
    ("plain", "secret"),
    [({"DATABASE_URL": "x"}, {}), ({"GENESIS_API_KEY": "x"}, {}), ({}, {"GENESIS_URL_MAIN": ""})],
)
def test_a_prod_value_only_for_what_the_app_declares_and_of_its_kind(db_session, monkeypatch, tmp_path, plain, secret):
    _user, project, _mager = _world(db_session, monkeypatch, tmp_path)

    with pytest.raises(ValueError) as refused:
        customer_service.create(
            db_session,
            project.id,
            CustomerCreate(name="X", slug="x", settings_prod=plain, secret_settings_prod=secret),
        )

    assert str(refused.value).startswith("Aplikácia tieto nastavenia zákazníka nedeklaruje")


def test_a_deleted_customer_leaves_no_secret_behind(db_session, monkeypatch, tmp_path):
    _user, _project, mager = _world(
        db_session,
        monkeypatch,
        tmp_path,
        secret_settings={"GENESIS_API_KEY": UAT_KEY},
        secret_settings_prod={"GENESIS_API_KEY": PROD_KEY},
    )
    assert len(list(Path(settings.credentials_storage_path).glob("*.md"))) == 2

    customer_service.delete(db_session, mager.id)

    assert list(Path(settings.credentials_storage_path).glob("*.md")) == []


# --- the installation -------------------------------------------------------------------------------------------------

DUALBOOK_SOURCE = """
services:
  db:
    image: postgres:16-alpine
    environment:
      POSTGRES_USER: app
      POSTGRES_PASSWORD: x
      POSTGRES_DB: app
  backend:
    build:
      context: ./backend
    depends_on:
      - db
  frontend:
    build:
      context: ./frontend
"""


def _provision(tmp_path: Path, values: dict[str, str], switched_off: frozenset[str]) -> P.ProvisionResult:
    return P.provision_uat(
        "nex-dualbook",
        "mager-prod",
        version="0.1.0",
        projects_root=tmp_path / "projects",
        prod_root=tmp_path / "customers",
        environment="prod",
        customer_slug="mager",
        app="dualbook",
        full_project_slug="nex-dualbook",
        customer_values=values,
        settings_switched_off=switched_off,
    )


def test_a_setting_switched_off_leaves_the_prod_installation_that_had_it(tmp_path, monkeypatch):
    monkeypatch.setattr(P, "_docker_image_exists", lambda image: True)
    project = tmp_path / "projects" / "nex-dualbook"
    project.mkdir(parents=True)
    (project / ".env.example").write_text(DUALBOOK, encoding="utf-8")
    (project / "docker-compose.yml").write_text(DUALBOOK_SOURCE, encoding="utf-8")
    both = {"GENESIS_URL_MAIN": UAT_MAIN, "GENESIS_URL_STORE": UAT_STORE, "GENESIS_API_KEY": UAT_KEY}
    first = _provision(tmp_path, both, frozenset())
    assert {k: P._parse_env_file(first.env_path).get(k) for k in both} == both, "deployed before the PROD values"

    again = _provision(tmp_path, {"GENESIS_URL_MAIN": PROD_MAIN}, frozenset({"GENESIS_URL_STORE", "GENESIS_API_KEY"}))

    env = P._parse_env_file(again.env_path)
    assert env["GENESIS_URL_MAIN"] == PROD_MAIN
    assert "GENESIS_URL_STORE" not in env and "GENESIS_API_KEY" not in env, "switched off = the app does not get it"
    assert (
        "Nastavenia, ktoré má zákazník v PROD vypnuté, sa z inštalácie odstránili: Adresa servera skladu NEX Genesis, "
        "Kľúč k rozhraniu NEX Genesis." in again.warnings
    )
    assert not any(UAT_KEY in w or UAT_STORE in w for w in again.warnings), "a value is never said"

    third = _provision(tmp_path, {"GENESIS_URL_MAIN": PROD_MAIN}, frozenset({"GENESIS_URL_STORE", "GENESIS_API_KEY"}))
    env = P._parse_env_file(third.env_path)
    assert "GENESIS_URL_STORE" not in env and "GENESIS_API_KEY" not in env, "and it does not come back"
    assert not any(w.startswith("Nastavenia, ktoré má zákazník v PROD vypnuté") for w in third.warnings)
