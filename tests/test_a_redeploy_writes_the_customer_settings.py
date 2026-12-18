"""DEV-817 — a setting the Manager enters for a customer reaches an installation that already runs.

18.12.2026, ICCINT-345: the Manager entered a new yearly Claude code in Zákazníci for NEX Knowledge ICC and NEX DualBook
MÁGERSTAV and deployed both again („Nasadiť znova“). NEX DualBook got it and its Sprievodca answered; NEX Knowledge kept
the old, revoked code three times in a row — its installation had the variable already, and a deploy into an existing
installation (ICCINT-133) never overwrote a value it has (``env_version_bump``), the administrator's password being the
only exception. Yet the form says the settings „platia v UAT aj PROD“ and the app itself tells the Manager to enter a
new code at the customer in the cockpit and deploy again. Now what the Manager entered is written into the installation
on every deploy and the deploy names, in the form's words and never with a value, the settings it changed; everything
else of the installation stays as it has it. Director 18.12.2026: „súhlasím“.
"""

from __future__ import annotations

from pathlib import Path

from backend.services import uat_provisioner as P

EXAMPLE = """SECRET_KEY=change-me
# @group: „Claude“
# @customer-secret: „Prihlasovací kód predplatného Claude“
CLAUDE_CODE_OAUTH_TOKEN=
# @customer: „Názov firmy na dokladoch“
COMPANY_NAME=
# @customer: „Jazyk výkazov“
REPORT_LANGUAGE=sk
"""
SOURCE = """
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
OLD_CODE = "old-revoked-code-FAKE"
NEW_CODE = "new-yearly-code-FAKE"
CODE_LABEL = "Prihlasovací kód predplatného Claude"
#: The sentence as the Manager reads it, written out here — not the module's constant, which this test checks.
RENEWED = "Nastavenia zákazníka zadané v NEX Studio Visual sa zapísali do inštalácie namiesto hodnôt, ktoré mala: "


def _project(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(P, "_docker_image_exists", lambda image: True)
    project = tmp_path / "projects" / "nex-knowledge"
    project.mkdir(parents=True)
    (project / ".env.example").write_text(EXAMPLE, encoding="utf-8")
    (project / "docker-compose.yml").write_text(SOURCE, encoding="utf-8")


def _deploy(tmp_path: Path, version: str, values: dict[str, str]) -> P.ProvisionResult:
    return P.provision_uat(
        "nex-knowledge",
        "icc-uat",
        version=version,
        projects_root=tmp_path / "projects",
        uat_root=tmp_path / "uat",
        environment="uat",
        customer_slug="icc",
        app="nex-knowledge",
        full_project_slug="nex-knowledge",
        customer_values=values,
    )


def _env(result: P.ProvisionResult) -> dict[str, str]:
    return P._parse_env_file(result.env_path)


def _about_customer_settings(result: P.ProvisionResult) -> list[str]:
    return [w for w in result.warnings if w.startswith("Nastavenia zákazníka")]


def test_a_code_the_manager_changed_replaces_the_one_the_installation_runs_with(tmp_path, monkeypatch):
    _project(tmp_path, monkeypatch)
    first = _deploy(tmp_path, "1.4.0", {"CLAUDE_CODE_OAUTH_TOKEN": OLD_CODE, "COMPANY_NAME": "ICC s.r.o."})
    assert _env(first)["CLAUDE_CODE_OAUTH_TOKEN"] == OLD_CODE, "the first install carries what was entered"

    again = _deploy(tmp_path, "1.4.0", {"CLAUDE_CODE_OAUTH_TOKEN": NEW_CODE, "COMPANY_NAME": "ICC s.r.o."})

    env = _env(again)
    assert env["CLAUDE_CODE_OAUTH_TOKEN"] == NEW_CODE, "the installation kept the code the Manager replaced"
    assert env["COMPANY_NAME"] == "ICC s.r.o."
    assert _about_customer_settings(again) == [f"{RENEWED}{CODE_LABEL}."], (
        "the deploy names the setting it changed, in the form's words"
    )
    assert not any(OLD_CODE in w or NEW_CODE in w for w in again.warnings), "a value is never said"


def test_the_same_holds_for_a_new_version_and_names_every_changed_setting_once(tmp_path, monkeypatch):
    _project(tmp_path, monkeypatch)
    _deploy(tmp_path, "1.4.0", {"CLAUDE_CODE_OAUTH_TOKEN": OLD_CODE, "COMPANY_NAME": "ICC s.r.o."})

    # the cockpit hands the plain settings before the secrets (``env_contract.customer_values``) — said in the form's
    # order
    again = _deploy(tmp_path, "1.5.0", {"COMPANY_NAME": "ICC, s.r.o.", "CLAUDE_CODE_OAUTH_TOKEN": NEW_CODE})

    env = _env(again)
    assert (env["CLAUDE_CODE_OAUTH_TOKEN"], env["COMPANY_NAME"], env["PROJECT_VERSION"]) == (
        NEW_CODE,
        "ICC, s.r.o.",
        "1.5.0",
    )
    assert _about_customer_settings(again) == [f"{RENEWED}{CODE_LABEL}, Názov firmy na dokladoch."]


def test_what_the_manager_did_not_enter_stays_as_the_installation_has_it(tmp_path, monkeypatch):
    """Only what was entered: a setting left empty, one never entered, and every other value of the installation (its
    own secret, a value written there by hand) stay — the installation's identity is not the cockpit's (ICCINT-133)."""
    _project(tmp_path, monkeypatch)
    first = _deploy(tmp_path, "1.4.0", {"CLAUDE_CODE_OAUTH_TOKEN": OLD_CODE})
    unset = {"REPORT_LANGUAGE", "COMPANY_NAME"}
    assert not unset & set(_env(first)), "a first install leaves them unset"
    with first.env_path.open("a", encoding="utf-8") as env_file:
        env_file.write("REPORT_LANGUAGE=hu\nCOMPANY_NAME=Ručne zapísaná s.r.o.\n")
    before = _env(first)

    again = _deploy(tmp_path, "1.4.0", {"CLAUDE_CODE_OAUTH_TOKEN": "", "UNDECLARED_KEY": "x"})

    env = _env(again)
    assert env["CLAUDE_CODE_OAUTH_TOKEN"] == OLD_CODE, "an empty value never blanks what the installation has"
    assert env["REPORT_LANGUAGE"] == "hu" and env["COMPANY_NAME"] == "Ručne zapísaná s.r.o."
    assert env["SECRET_KEY"] == before["SECRET_KEY"], "the installation's own secret stays"
    assert "UNDECLARED_KEY" not in env, "only what the app declares for the customer"
    assert _about_customer_settings(again) == [], "nothing changed, nothing said"


def test_a_value_entered_again_unchanged_is_not_reported(tmp_path, monkeypatch):
    _project(tmp_path, monkeypatch)
    _deploy(tmp_path, "1.4.0", {"CLAUDE_CODE_OAUTH_TOKEN": NEW_CODE})

    again = _deploy(tmp_path, "1.4.0", {"CLAUDE_CODE_OAUTH_TOKEN": NEW_CODE})

    assert _env(again)["CLAUDE_CODE_OAUTH_TOKEN"] == NEW_CODE
    assert _about_customer_settings(again) == []
