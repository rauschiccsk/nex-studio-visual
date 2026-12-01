"""DEV-589 — a key another app of the customer takes through ``@app-secret`` is nobody's to supply.

01.12.2026 NEX DualBook 0.2.2 at ICC s.r.o. on UAT: „Tieto tajomstvá nikto nedodal, tak dostali náhodné hodnoty:
NEX_FINANCE_API_KEY … projekt ho má v .env.example označiť „# @customer-secret“; potom ho zadáš pri zákazníkovi“. The
key is random on purpose (DEV-587): NEX Finance takes it from that installation with
``# @app-secret: nex-dualbook NEX_FINANCE_API_KEY`` (DEV-585). The warning knew only the keys the cockpit reads itself
(DEV-268) and told the Manažér the opposite of what the link between the apps does. Who takes a key is read from the
projects' contracts, never a list kept by hand. Director on the fix: „Súhlasím“.
"""

from __future__ import annotations

import textwrap
from pathlib import Path

from backend.services import env_contract
from backend.services import uat_provisioner as P
from tests.test_provisioner_prod import _make_project

COMPOSE = textwrap.dedent(
    """
    services:
      db:
        image: postgres:16-alpine
      backend:
        build: .
        environment:
          NEX_FINANCE_API_KEY: ${NEX_FINANCE_API_KEY:-}
          NEX_INBOX_API_KEY: ${NEX_INBOX_API_KEY:-}
          SECRET_KEY: ${SECRET_KEY:-}
      frontend:
        build: ./frontend
    """
)

DUALBOOK_EXAMPLE = "NEX_FINANCE_API_KEY=\nNEX_INBOX_API_KEY=\nSECRET_KEY=\n"

INVENTED = "Tieto tajomstvá nikto nedodal, tak dostali náhodné hodnoty: "


def _finance(tmp_path: Path, link: str) -> None:
    """NEX Finance in the projects' folder, its contract taking *link* (``<project> <VARIABLE>``)."""
    project = _make_project(tmp_path, "nex-finance", COMPOSE)
    (project / ".env.example").write_text(
        "# @app-url required: nex-dualbook\nNEX_DUALBOOK_BASE_URL=\n"
        f"# @app-secret required: {link}\nNEX_DUALBOOK_API_KEY=\n",
        encoding="utf-8",
    )


def _invented(tmp_path: Path) -> list[str]:
    """The keys NEX DualBook's deploy says nobody supplied."""
    project = _make_project(tmp_path, "nex-dualbook", COMPOSE)
    (project / ".env.example").write_text(DUALBOOK_EXAMPLE, encoding="utf-8")
    result = P.provision_uat("nex-dualbook", "icc-uat", projects_root=tmp_path / "projects", uat_root=tmp_path / "uat")
    [said] = [w for w in result.warnings if w.startswith(INVENTED)]
    return said[len(INVENTED) :].split(". ", 1)[0].split(", ")


def test_the_key_another_app_takes_is_not_named(tmp_path):
    _finance(tmp_path, "nex-dualbook NEX_FINANCE_API_KEY")

    assert _invented(tmp_path) == ["NEX_INBOX_API_KEY", "SECRET_KEY"]


def test_without_an_app_that_takes_it_the_key_is_still_named(tmp_path):
    assert _invented(tmp_path) == ["NEX_FINANCE_API_KEY", "NEX_INBOX_API_KEY", "SECRET_KEY"]


def test_a_key_of_that_name_taken_from_another_app_is_still_named(tmp_path):
    """NEX Finance takes NEX_FINANCE_API_KEY from NEX Inbox here — NEX DualBook's own key of that name is its own."""
    _finance(tmp_path, "nex-inbox NEX_FINANCE_API_KEY")

    assert _invented(tmp_path) == ["NEX_FINANCE_API_KEY", "NEX_INBOX_API_KEY", "SECRET_KEY"]


def test_who_takes_a_key_is_read_from_every_projects_contract(tmp_path):
    _finance(tmp_path, "nex-dualbook NEX_FINANCE_API_KEY")
    inbox = _make_project(tmp_path, "nex-inbox", COMPOSE)
    (inbox / ".env.example").write_text(
        "# @app-secret: nex-dualbook NEX_INBOX_API_KEY\nNEX_DUALBOOK_API_KEY=\n"
        "# @app-url: nex-dualbook\nNEX_DUALBOOK_BASE_URL=\n",
        encoding="utf-8",
    )
    _make_project(tmp_path, "nex-manager", COMPOSE)  # a project without a contract

    assert env_contract.taken_by_other_apps(tmp_path / "projects", "nex-dualbook") == {
        "NEX_FINANCE_API_KEY",
        "NEX_INBOX_API_KEY",
    }
    assert env_contract.taken_by_other_apps(tmp_path / "projects", "nex-finance") == set()
    assert env_contract.taken_by_other_apps(tmp_path / "nowhere", "nex-dualbook") == set()
