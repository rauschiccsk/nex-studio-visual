"""DEV-763 — every container of an installation runs an init, which reaps the processes an app's programs leave behind.

14.12.2026 (Máger Dedo, MSG-353; measured on MAGER): 2 890 zombie processes, every one a child of uvicorn in the
backend of Orthodox Typikon at SKIT. The app prints with pdftoppm; poppler is built with gpgme, which starts gpgconf,
gpg and gpgsm on every run. They outlive their parent, the kernel hands them to process 1 of the container — uvicorn,
which never waits for them. No container on MAGER had an init: the cockpit carried ``init`` only from a project's own
compose, and neither the app template's skeleton nor any project has one. Director 15.12.2026: „Súhlasím, založ tiket
a oprav kokpit.“

The cockpit now gives every service it writes into an installation ``init: true``; a project's explicit ``init: false``
stays as written.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.services.uat_provisioner import build_uat_compose

SOURCE = {
    "services": {
        "frontend": {"image": "app-frontend:latest"},
        "backend": {"build": "./backend", "command": ["uvicorn", "app.main:app"]},
        "worker": {"build": "./backend", "command": ["python", "-m", "app.worker"]},
        "migrate": {"build": "./backend", "command": ["alembic", "upgrade", "head"], "restart": "no"},
        "db": {"image": "postgres:16-alpine", "environment": {"POSTGRES_PASSWORD": "x"}},
    }
}


def _installation(source: dict, environment: str = "prod") -> dict:
    return build_uat_compose(
        slug="skit-prod" if environment == "prod" else "skit-uat",
        project="orthodox-typikon",
        project_path=Path("/opt/projects/orthodox-typikon"),
        source=source,
        roles={"frontend": "frontend", "backend": "backend", "db": "db"},
        db_user="app",
        db_name="app",
        environment=environment,
        customer_slug="skit",
        app="typikon",
        version="1.2.0",
    )


@pytest.mark.parametrize("environment", ["uat", "prod"])
def test_every_service_of_an_installation_runs_an_init(environment):
    services = _installation(SOURCE, environment)["services"]

    assert {name: svc.get("init") for name, svc in services.items()} == {
        "frontend": True,
        "backend": True,
        "worker": True,
        "migrate": True,
        "db": True,
    }


def test_a_project_that_says_no_init_keeps_its_word():
    source = {"services": {**SOURCE["services"], "worker": {**SOURCE["services"]["worker"], "init": False}}}

    services = _installation(source)["services"]

    assert services["worker"]["init"] is False
    assert services["backend"]["init"] is True
