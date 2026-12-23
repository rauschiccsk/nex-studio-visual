"""DEV-873 — the customer's own PROD values over the API: what the form sends, what it reads back, and that a secret
PROD value never comes back in any answer.
"""

from __future__ import annotations

import json
import uuid

import pytest

from backend.config.settings import settings
from backend.db.models.foundation import User
from backend.db.models.projects import Project
from backend.services import claude_agent

EXAMPLE = """\
# @customer required: „Adresa hlavného servera NEX Genesis“
GENESIS_URL_MAIN=
# @customer: „Adresa servera skladu NEX Genesis“
GENESIS_URL_STORE=
# @customer-secret: „Kľúč k rozhraniu NEX Genesis“
GENESIS_API_KEY=
# @customer-secret: „Heslo k pošte“
SMTP_PASSWORD=
"""
#: Stand in for the secrets — never real ones.
UAT_KEY = "uat-key-FAKE-873-api"
PROD_KEY = "prod-key-FAKE-873-api"
PROD_MAIL = "prod-mail-FAKE-873-api"


@pytest.fixture
def dualbook(db_session, monkeypatch, tmp_path) -> Project:
    monkeypatch.setattr(claude_agent, "PROJECTS_ROOT", tmp_path)
    monkeypatch.setattr(settings, "credentials_storage_path", str(tmp_path / "creds"))
    slug = f"nex-dualbook-{uuid.uuid4().hex[:6]}"
    (tmp_path / slug).mkdir()
    (tmp_path / slug / ".env.example").write_text(EXAMPLE, encoding="utf-8")
    owner = db_session.query(User).order_by(User.created_at.desc()).first()
    project = Project(
        name="NEX DualBook",
        slug=slug,
        type="standard",
        auth_mode="password",
        description="DEV-873",
        created_by=owner.id,
    )
    db_session.add(project)
    db_session.flush()
    return project


def _no_secret(answer) -> None:
    for secret in (UAT_KEY, PROD_KEY, PROD_MAIL):
        assert secret not in answer.text, "a secret came back over the API"


def test_the_prod_values_go_there_and_back(client, dualbook):
    made = client.post(
        f"/api/v1/projects/{dualbook.slug}/customers",
        json={
            "name": "MÁGERSTAV s.r.o.",
            "slug": "mager",
            "settings": {"GENESIS_URL_MAIN": "http://test", "GENESIS_URL_STORE": "http://store-test"},
            "secret_settings": {"GENESIS_API_KEY": UAT_KEY},
            "settings_prod": {"GENESIS_URL_MAIN": "http://prod", "GENESIS_URL_STORE": ""},
            "secret_settings_prod": {"GENESIS_API_KEY": PROD_KEY, "SMTP_PASSWORD": ""},
        },
    )

    assert made.status_code == 201, made.text
    _no_secret(made)
    body = made.json()
    assert body.get("settings_prod") == {"GENESIS_URL_MAIN": "http://prod", "GENESIS_URL_STORE": ""}
    assert body.get("secret_settings_prod_set") == ["GENESIS_API_KEY"]
    assert body.get("secret_settings_prod_off") == ["SMTP_PASSWORD"]
    assert body["settings"] == {"GENESIS_URL_MAIN": "http://test", "GENESIS_URL_STORE": "http://store-test"}
    assert body["secret_settings_set"] == ["GENESIS_API_KEY"]

    changed = client.patch(
        f"/api/v1/customers/{body['id']}",
        json={"settings_prod": {"GENESIS_URL_STORE": None}, "secret_settings_prod": {"SMTP_PASSWORD": PROD_MAIL}},
    )

    assert changed.status_code == 200, changed.text
    _no_secret(changed)
    assert changed.json()["settings_prod"] == {"GENESIS_URL_MAIN": "http://prod"}, "null = the same as UAT again"
    assert changed.json()["secret_settings_prod_set"] == ["GENESIS_API_KEY", "SMTP_PASSWORD"]
    assert changed.json()["secret_settings_prod_off"] == []

    listed = client.get(f"/api/v1/projects/{dualbook.slug}/customers")

    _no_secret(listed)
    (row,) = listed.json()
    assert (row["settings_prod"], row["secret_settings_prod_set"]) == (
        {"GENESIS_URL_MAIN": "http://prod"},
        ["GENESIS_API_KEY", "SMTP_PASSWORD"],
    )


def test_an_edit_that_does_not_name_the_prod_values_keeps_them(client, dualbook):
    made = client.post(
        f"/api/v1/projects/{dualbook.slug}/customers",
        json={
            "name": "MÁGERSTAV s.r.o.",
            "slug": "mager",
            "settings_prod": {"GENESIS_URL_MAIN": "http://prod"},
            "secret_settings_prod": {"GENESIS_API_KEY": PROD_KEY},
        },
    ).json()

    renamed = client.patch(f"/api/v1/customers/{made['id']}", json={"notes": "PROD na MAGERi", "settings": {}})

    assert renamed.json()["settings_prod"] == {"GENESIS_URL_MAIN": "http://prod"}
    assert renamed.json()["secret_settings_prod_set"] == ["GENESIS_API_KEY"]


def test_a_prod_value_the_app_does_not_declare_is_refused(client, dualbook):
    refused = client.post(
        f"/api/v1/projects/{dualbook.slug}/customers",
        json={"name": "X", "slug": "x", "secret_settings_prod": {"GENESIS_URL_MAIN": PROD_KEY}},
    )

    assert refused.status_code == 422, refused.text
    assert json.dumps(refused.json(), ensure_ascii=False).count("GENESIS_URL_MAIN") == 1
    _no_secret(refused)
