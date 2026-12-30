"""DEV-1128 — an app marks the settings of its mail servers ``# @uat-mail: <part>``; in UAT the cockpit points them at
its test servers (IMAP: the mail server of UAT, SMTP: the test mailbox), in PROD the example's values stay, and the
Manažér is never asked for them.

30.12.2026 17 cards of Tester UAT stayed „Pre človeka“: NEX Inbox downloads its mailbox over IMAP from the server its
settings name — in UAT the real one — and Tester had nowhere to send it a file. Director on the proposal of a test mail
server for UAT that the cockpit points the installations of UAT at: „súhlasím“.
"""

from __future__ import annotations

import uuid
from pathlib import Path

from backend.config.settings import settings
from backend.db.models.foundation import User
from backend.db.models.projects import Project
from backend.services import claude_agent, env_contract, uat_mail_server
from backend.services import uat_provisioner as P

COMPOSE = """
services:
  db:
    image: postgres:16-alpine
    environment:
      POSTGRES_USER: app
      POSTGRES_PASSWORD: x
      POSTGRES_DB: app
  backend:
    build:
      context: .
  frontend:
    build:
      context: ./frontend
"""
#: NEX Inbox's mail settings and their defaults (its ``backend/config/settings.py``, 30.12.2026), unmarked.
UNMARKED = (
    "SECRET_KEY=change-me\n"
    "IMAP_HOST=mail.isnex.eu\n"
    "IMAP_PORT=993\n"
    "IMAP_USE_SSL=True\n"
    "SMTP_HOST=mail.isnex.eu\n"
    "SMTP_PORT=587\n"
    "SMTP_USE_TLS=True\n"
    "MAIL_FOLDER=INBOX\n"
)
#: The same with the markers NEX Inbox gets by its fast fix.
MARKED = (
    "SECRET_KEY=change-me\n"
    "# @uat-mail: imap-host\n"
    "IMAP_HOST=mail.isnex.eu\n"
    "# @uat-mail: imap-port\n"
    "IMAP_PORT=993\n"
    "# @uat-mail: imap-ssl\n"
    "IMAP_USE_SSL=True\n"
    "# @uat-mail: smtp-host\n"
    "SMTP_HOST=mail.isnex.eu\n"
    "# @uat-mail: smtp-port\n"
    "SMTP_PORT=587\n"
    "# @uat-mail: smtp-tls\n"
    "SMTP_USE_TLS=True\n"
    "MAIL_FOLDER=INBOX\n"
)
MAIL_KEYS = ("IMAP_HOST", "IMAP_PORT", "IMAP_USE_SSL", "SMTP_HOST", "SMTP_PORT", "SMTP_USE_TLS")
#: What the example says — the customer's real server, which PROD keeps.
EXAMPLE = {
    "IMAP_HOST": "mail.isnex.eu",
    "IMAP_PORT": "993",
    "IMAP_USE_SSL": "True",
    "SMTP_HOST": "mail.isnex.eu",
    "SMTP_PORT": "587",
    "SMTP_USE_TLS": "True",
}


def _in_uat() -> dict[str, str]:
    """What UAT gets — read from the settings, never a second copy of their values."""
    return {
        "IMAP_HOST": settings.uat_mail_server_name,
        "IMAP_PORT": str(settings.uat_mail_server_imap_port),
        "IMAP_USE_SSL": "false",
        "SMTP_HOST": settings.uat_mailbox_name,
        "SMTP_PORT": str(settings.uat_mailbox_smtp_port),
        "SMTP_USE_TLS": "true",
    }


# --- the marker -------------------------------------------------------------------------------------------------------


def test_the_marker_names_each_part_and_asks_the_manazer_nothing() -> None:
    contract = env_contract.parse(MARKED)

    assert dict(contract.uat_mail) == {
        "IMAP_HOST": "imap-host",
        "IMAP_PORT": "imap-port",
        "IMAP_USE_SSL": "imap-ssl",
        "SMTP_HOST": "smtp-host",
        "SMTP_PORT": "smtp-port",
        "SMTP_USE_TLS": "smtp-tls",
    }
    assert contract.settings == (), "not a setting of the customer form"
    assert contract.problems == ()
    assert env_contract.undeclared(contract, ["IMAP_HOST"], ["SMTP_PORT"]) == ["IMAP_HOST", "SMTP_PORT"]
    assert env_contract.customer_values(contract, {"IMAP_HOST": "mail.firma.sk"}, {}) == {}


def test_an_unknown_or_missing_part_is_said() -> None:
    contract = env_contract.parse("# @uat-mail: pop3-host\nPOP3_HOST=x\n\n# @uat-mail\nIMAP_HOST=x\n")

    parts = ", ".join(env_contract.UAT_MAIL_PARTS)
    assert contract.uat_mail == ()
    assert contract.problems == (
        f"značka @uat-mail na riadku 1 potrebuje jednu z častí {parts}, nie „pop3-host“",
        f"značka @uat-mail na riadku 4 potrebuje jednu z častí {parts}",
    )


def test_a_marker_above_no_variable_or_with_another_marker_is_said() -> None:
    contract = env_contract.parse(
        "# @uat-mail: imap-host\n\n# @uat-mail: smtp-host\n# @customer: „Server“\nSMTP_HOST=\n"
    )

    assert contract.problems == (
        "značka na riadku 1 nestojí nad žiadnou premennou",
        "premenná SMTP_HOST má viac značiek naraz",
    )


def test_an_unknown_part_stops_the_deploy_like_any_marker_that_means_nothing() -> None:
    contract = env_contract.parse("# @uat-mail: imap-hots\nIMAP_HOST=x\n")

    assert env_contract.deploy_blockers(contract, template_keys=["IMAP_HOST"], values={}) == [
        "Nastavenia aplikácie (.env.example) sa nedajú prečítať: značka @uat-mail na riadku 1 potrebuje jednu z častí "
        + ", ".join(env_contract.UAT_MAIL_PARTS)
        + ", nie „imap-hots“."
    ]


def test_every_part_has_its_value_in_uat() -> None:
    """A part added to the marker without a value would stop every UAT deploy of an app that uses it."""
    every = "".join(f"# @uat-mail: {part}\nV_{n}=x\n" for n, part in enumerate(env_contract.UAT_MAIL_PARTS))

    values = uat_mail_server.env_values(env_contract.parse(every))

    assert set(values) == {f"V_{n}" for n in range(len(env_contract.UAT_MAIL_PARTS))}
    assert all(values.values())


def test_the_form_of_the_uat_settings_does_not_show_a_marked_variable(client, db_session, monkeypatch, tmp_path):
    owner = User(
        username=f"mail_{uuid.uuid4().hex[:8]}",
        email=f"{uuid.uuid4().hex[:8]}@test.local",
        password_hash="x",
        role="ri",
    )
    db_session.add(owner)
    db_session.flush()
    project = Project(
        name="NEX Inbox",
        slug=f"nex-inbox-{uuid.uuid4().hex[:8]}",
        type="standard",
        auth_mode="token",
        description="downloads its mailbox",
        created_by=owner.id,
    )
    db_session.add(project)
    db_session.flush()
    (tmp_path / project.slug).mkdir()
    (tmp_path / project.slug / ".env.example").write_text(
        MARKED + "# @customer: „Adresa obsluhy“\nOPERATOR_EMAIL=\n", encoding="utf-8"
    )
    monkeypatch.setattr(claude_agent, "PROJECTS_ROOT", tmp_path)

    answer = client.get(f"/api/v1/projects/{project.slug}/customer-settings")

    assert answer.status_code == 200, answer.text
    assert [s["key"] for s in answer.json()["settings"]] == ["OPERATOR_EMAIL"]
    assert answer.json()["problems"] == []


# --- the deploy -------------------------------------------------------------------------------------------------------


def _project(tmp_path: Path, monkeypatch, example: str) -> None:
    monkeypatch.setattr(P, "_docker_image_exists", lambda image: True)
    project = tmp_path / "projects" / "nex-inbox"
    project.mkdir(parents=True, exist_ok=True)
    (project / "docker-compose.yml").write_text(COMPOSE, encoding="utf-8")
    (project / ".env.example").write_text(example, encoding="utf-8")


def _deploy(tmp_path: Path, environment: str = "uat"):
    return P.provision_uat(
        "nex-inbox",
        "magerstav" if environment == "uat" else "magerstav-prod",
        projects_root=tmp_path / "projects",
        uat_root=tmp_path / "uat",
        prod_root=tmp_path / "customers",
        environment=environment,
        customer_slug="magerstav",
        app="inbox",
        full_project_slug="nex-inbox",
        version="2.5.2",
    )


def _mail(result) -> dict[str, str]:
    env = P._parse_env_file(result.env_path)
    return {key: env.get(key, "") for key in MAIL_KEYS}


def test_a_new_uat_installation_takes_its_mail_from_the_test_servers(tmp_path, monkeypatch) -> None:
    _project(tmp_path, monkeypatch, MARKED)

    result = _deploy(tmp_path)

    assert _mail(result) == _in_uat()
    assert P._parse_env_file(result.env_path)["MAIL_FOLDER"] == "INBOX", "a line without a marker as before"
    assert not [w for w in result.warnings if "Pošta aplikácie" in w], "nothing changed in a new installation"


def test_prod_keeps_the_customers_own_server(tmp_path, monkeypatch) -> None:
    _project(tmp_path, monkeypatch, MARKED)

    assert _mail(_deploy(tmp_path, "prod")) == EXAMPLE
    assert _mail(_deploy(tmp_path, "prod")) == EXAMPLE, "a redeploy of PROD too"


def test_a_redeploy_points_an_installation_with_the_real_server_at_the_test_servers_and_says_so(
    tmp_path, monkeypatch
) -> None:
    _project(tmp_path, monkeypatch, UNMARKED)
    assert _mail(_deploy(tmp_path)) == EXAMPLE, "before the fast fix UAT downloads from the real server"

    _project(tmp_path, monkeypatch, MARKED)
    again = _deploy(tmp_path)

    assert _mail(again) == _in_uat()
    assert P.UAT_MAIL_POINTED.format(keys=", ".join(sorted(MAIL_KEYS))) in again.warnings
    once_more = _deploy(tmp_path)
    assert _mail(once_more) == _in_uat()
    assert not [w for w in once_more.warnings if "Pošta aplikácie" in w], "said once, on the deploy that changed it"
