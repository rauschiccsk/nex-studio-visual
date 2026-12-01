"""DEV-579 — an update of NEX Studio Visual is announced: no deploy to a customer starts, every open window knows.

Director 01.12.2026: „…a čo ak zmena sa týka ja frontendu?“ — to the proposal: „Súhlasím“. ``scripts/deploy-prod.sh``
waits only for the deploys to customers that run (a restart would cut them in half) and announces the update right
before the restart by a file in the backend's own ``/tmp`` (:mod:`cockpit_update`).
"""

from __future__ import annotations

import pytest

from backend.services import cockpit_update
from backend.services import deploy as deploy_service
from tests.test_the_cockpit_keeps_the_disk_of_the_machine import (  # noqa: F401, F811 — the fixture is used by name
    GB,
    _FakeRunner,
    _Machine,
    _make_customer,
    _make_project,
    _make_user,
    _make_version,
    installation,
)


@pytest.fixture
def flag(tmp_path, monkeypatch):
    path = tmp_path / "nex-studio-visual-update"
    monkeypatch.setattr(cockpit_update, "FLAG", path)
    return path


def test_the_script_and_the_backend_name_the_same_file():
    script = (cockpit_update.Path(__file__).resolve().parents[1] / "scripts" / "deploy-prod.sh").read_text("utf-8")

    assert f'UPDATE_FLAG="{cockpit_update.FLAG}"' in script


@pytest.mark.parametrize("announced", [True, False])
async def test_a_deploy_does_not_start_while_an_update_is_announced(
    db_session,
    monkeypatch,
    installation,  # noqa: F811 — the imported fixture
    flag,
    announced,
):
    if announced:
        flag.touch()
    _Machine(monkeypatch, free=40 * GB)
    user = _make_user(db_session)
    project = _make_project(db_session, user=user)
    _make_version(db_session, project, "0.1.0")
    customer = _make_customer(db_session, project)
    runner = _FakeRunner()

    if announced:
        with pytest.raises(ValueError, match=f"^{cockpit_update.UPDATING}$"):
            await deploy_service.deploy(
                db_session,
                customer.id,
                version_number="0.1.0",
                environment="uat",
                actor_id=user.id,
                deploy_runner=runner,
            )
        assert runner.calls == [], "nothing was written or built"
    else:
        await deploy_service.deploy(
            db_session, customer.id, version_number="0.1.0", environment="uat", actor_id=user.id, deploy_runner=runner
        )
        assert runner.calls, "without an announcement the deploy runs"


def test_every_window_can_read_that_the_update_is_coming(client, flag):
    assert client.get("/api/v1/version").json()["updating"] is False

    flag.touch()

    assert client.get("/api/v1/version").json()["updating"] is True
