"""DEV-1131 — Tester UAT signs in to a project with a public web at its administration, where its accounts are.

30.12.2026 16:18 and 16:24 UTC two runs of Orthodox Register 0.3.0 at the eparchy ended „Tester sa do aplikácie
nedostane — prihlásenie do aplikácie ako skusac neprešlo; stránka hovorí: „Orthodox Register — Prihlásenie E-mail Heslo
… Požiadať o registráciu““ (DEV-1122). Tester took the app's main address — on a Web project the public web, signed in
to by e-mail by the people it registers; its accounts are the administration's, signed in to by name and password. The
Director: „Našou úlohou odladiť kokpit a projekty tak, aby si vedel úplne všetko pretestovať.“
"""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.db.models.customers import Customer
from backend.db.models.projects import Project
from backend.db.models.skusac import DONE as RUN_DONE
from backend.services import deploy, uat_provisioner
from backend.services.skusac import accounts, runner
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_DEV980_skusac_tries_the_cards import (  # noqa: F401 — the fixture is used by name
    APP,
    MANAGER,
    FakeBrowser,
    _drive,
    passwords_of,
    wired,
)

COMPOSE = "services:\n  backend:\n    container_name: uat-mpe-app-backend\n"


def _web_project(slug: str = "orthodox-register") -> Project:
    return Project(slug=slug, type="web", auth_mode="password", frontend_port=None, web_port=None)


def _customer() -> Customer:
    return Customer(slug="mpe", subdomain=None, name="Eparchia")


@pytest.fixture
def made(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The customer's UAT with NEX Manager and Orthodox Register; the accounts are made without Docker."""
    root = tmp_path / "uat"
    monkeypatch.setattr(uat_provisioner, "UAT_ROOT", root)
    for app in ("nex-manager", "orthodox-register"):
        (root / "mpe" / app).mkdir(parents=True)
        (root / "mpe" / app / "docker-compose.yml").write_text(COMPOSE, encoding="utf-8")
    calls: list[str] = []

    def fake_ensure(folder: Path, run_accounts: accounts.Accounts, **kwargs) -> accounts.Made:
        calls.append(folder.name)
        return accounts.Made(dict(zip(run_accounts.usernames, ("x" * 32, "y" * 32))), {})

    monkeypatch.setattr(accounts, "ensure", fake_ensure)
    monkeypatch.setattr(deploy, "manager_urls", lambda db, env: {"mpe": "https://uat-mpe-manager.icc.sk"})
    return calls


def test_the_app_door_of_a_project_with_a_public_web_is_its_administration(made) -> None:
    customer, register = _customer(), _web_project()
    addresses = deploy.uat_addresses(customer, register)

    found = accounts.doors(None, customer, register)  # type: ignore[arg-type]

    assert [d.address for d in found] == ["https://uat-mpe-manager.icc.sk", addresses["admin"]]
    assert addresses["admin"] != addresses[""] == addresses["web"], "the web keeps the main address"
    assert accounts.app_address(customer, register) == addresses["admin"]


def test_an_app_signed_in_to_by_name_keeps_its_own_address(made) -> None:
    """The rule, not a list: the frontend signed in to by name — a Štandardný app's only one, at its main address."""
    customer = _customer()
    standard = Project(slug="orthodox-register", type="standard", auth_mode="password", frontend_port=None)

    main = deploy.uat_addresses(customer, standard)[""]

    assert [d.address for d in accounts.doors(None, customer, standard)] == [  # type: ignore[arg-type]
        "https://uat-mpe-manager.icc.sk",
        main,
    ]


WEB = "https://uat-magerstav-supis-web.icc.sk"


def test_the_run_gets_in_at_the_administration_and_the_web_stays_an_address_of_the_cards(wired, monkeypatch) -> None:  # noqa: F811
    """The way into the app (DEV-1067) asks at the administration — the door Tester's accounts have —, not at the web,
    where it found no door and ended before its first card."""
    tried = wired.db.get(Project, wired.customer.project_id)
    tried.type, tried.auth_mode, tried.web_port = "web", "password", 19105
    wired.db.flush()
    monkeypatch.setattr(deploy, "uat_addresses", lambda c, p: {"": WEB, "admin": APP, "web": WEB})
    monkeypatch.setattr(
        accounts,
        "doors",
        lambda db, c, p, emails=None: [
            accounts.Door(MANAGER, passwords_of(p.slug)),
            accounts.Door(APP, passwords_of(p.slug)),
        ],
    )
    wired.seen.mode = "works"
    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)

    _drive(run.id)

    wired.db.refresh(run)
    assert (run.status, run.error) == (RUN_DONE, None)
    entry_browser = FakeBrowser.made[0]
    opened = [params["url"] for op, params in entry_browser.steps if op == "open"]
    assert opened and set(opened) == {APP}, "both accounts signed in at the administration"
    assert all(f"- {WEB}" in call.prompt for call in wired.seen.prompts), "the web is still an address of the cards"
