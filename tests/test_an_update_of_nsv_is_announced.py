"""DEV-579, DEV-1333 — an update of NEX Studio Visual pauses the work in flight: nothing new starts, every window knows.

Director 01.12.2026: „…a čo ak zmena sa týka ja frontendu?“ — to the proposal: „Súhlasím“. Director 01.01.2027: „…ak
potrebuješ nasadiť novú verziu kokpitu, aby si vedel pozastaviť prácu a po nasadení znovu pustiť.“

``scripts/deploy-prod.sh`` begins the pause right before the restart (``python -m backend.cli.update_pause begin``);
until 1.1.2027 it announced the update by a file in the old backend's ``/tmp``, which the new backend never saw. The
pause is a row in the database now (:mod:`cockpit_update`): no deploy to a customer starts, every window says it,
``/health/busy`` says what is still short of its boundary, and the backend the update starts ends the pause and sends
the paused work on.
"""

from __future__ import annotations

import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import main
from backend.api.routes import health
from backend.cli import update_pause as cli
from backend.config.settings import settings
from backend.db.models.skusac import PAUSED, RUNNING, SkusacRun
from backend.db.models.update_pause import ONE, UpdatePause
from backend.services import cockpit_update
from backend.services import deploy as deploy_service
from backend.services.skusac import runner as skusac_runner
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


class _Ctx:
    """``with SessionLocal() as db`` over the test's own session, which stays open."""

    def __init__(self, session):
        self._s = session

    def __enter__(self):
        return self._s

    def __exit__(self, *exc):
        return False


@pytest.fixture
def pause(db_session, monkeypatch):
    """The pause as the cockpit reads it — in the test's session; ``pause.begin()`` begins it, as the update does."""
    monkeypatch.setattr(cockpit_update, "SessionLocal", lambda: _Ctx(db_session))
    monkeypatch.setattr(cli, "SessionLocal", lambda: _Ctx(db_session))
    return type("Pause", (), {"begin": staticmethod(lambda: cockpit_update.begin(db_session, 1200))})


# --- the pause itself -------------------------------------------------------------------------------------------------


def test_a_begun_pause_is_announced_until_it_is_withdrawn(db_session, pause):
    assert cockpit_update.announced() is False

    pause.begin()
    assert cockpit_update.announced() is True and cockpit_update.announced(db_session) is True

    assert cockpit_update.withdraw(db_session) is True
    assert cockpit_update.announced() is False
    assert cockpit_update.withdraw(db_session) is False, "nothing left to withdraw"


def test_a_pause_stands_the_updates_wait_and_the_restart_then_ends_by_itself(db_session, pause):
    """An update that died without withdrawing its pause (killed, the machine gone) does not keep the cockpit paused."""
    margin = settings.update_pause_restart_margin_seconds
    row = pause.begin()
    assert row.expires_at - row.began_at == timedelta(seconds=1200 + margin)

    row.expires_at = row.began_at - timedelta(seconds=1)
    db_session.flush()

    assert cockpit_update.announced() is False
    renewed = pause.begin()
    assert cockpit_update.announced() is True and renewed.expires_at > renewed.began_at


def test_the_backend_the_update_starts_ends_the_pause(db_session, pause):
    pause.begin()

    assert cockpit_update.end_after_restart(db_session) is True
    assert db_session.get(UpdatePause, ONE) is None
    assert cockpit_update.end_after_restart(db_session) is False


def test_the_update_runs_the_pause_through_its_command(db_session, pause, capsys):
    assert cli.main(["status"]) == 0
    assert capsys.readouterr().out == "none\n"

    assert cli.main(["begin", "--wait-seconds", "1200"]) == 0
    assert "nové sa nezačne" in capsys.readouterr().out
    assert cli.main(["status"]) == 0
    assert capsys.readouterr().out.startswith("paused ")

    assert cli.main(["withdraw"]) == 0
    assert capsys.readouterr().out == "Pozastavenie je zrušené — práca pokračuje.\n"
    assert cockpit_update.announced() is False


def test_the_script_runs_the_command_the_backend_has():
    """The script begins, reads and withdraws the pause by the backend's own command — never by a file in /tmp."""
    script = (Path(__file__).resolve().parents[1] / "scripts" / "deploy-prod.sh").read_text("utf-8")
    module = cli.__name__

    assert f'PAUSE=(docker exec "$BACKEND_CONTAINER" python -m {module})' in script
    for command in ("begin --wait-seconds", "status", "withdraw"):
        assert f'"${{PAUSE[@]}}" {command}' in script
    assert not hasattr(cockpit_update, "FLAG"), "one source of truth — the database"


# --- nothing new starts -----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("announced", [True, False])
async def test_a_deploy_does_not_start_while_an_update_is_announced(
    db_session,
    monkeypatch,
    installation,  # noqa: F811 — the imported fixture
    pause,
    announced,
):
    if announced:
        pause.begin()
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


def test_every_window_can_read_that_the_update_is_coming(client, pause):
    assert client.get("/api/v1/version").json()["updating"] is False

    pause.begin()

    assert client.get("/api/v1/version").json()["updating"] is True


def test_a_window_still_reads_the_version_when_the_database_does_not_answer(client, monkeypatch):
    def down():
        raise main.SQLAlchemyError("the database does not answer")

    monkeypatch.setattr(cockpit_update, "announced", down)

    assert client.get("/api/v1/version").json() == {"version": settings.app_version, "updating": False}


# --- what the update waits for ----------------------------------------------------------------------------------------


def _run(db, customer, version, status) -> SkusacRun:
    run = SkusacRun(customer_id=customer.id, version_id=version.id, status=status, cards=["A"], steps=[])
    db.add(run)
    db.flush()
    return run


def test_busy_says_what_is_short_of_its_boundary_and_what_stands_paused(db_session, pause, monkeypatch):
    user = _make_user(db_session)
    project = _make_project(db_session, user=user)
    version = _make_version(db_session, project, "0.1.0")
    customer = _make_customer(db_session, project)
    _run(db_session, customer, version, RUNNING)
    _run(db_session, customer, version, PAUSED)
    _run(db_session, customer, version, PAUSED)
    verifying, held = uuid.uuid4(), uuid.uuid4()
    monkeypatch.setattr(cockpit_update, "rounds", cockpit_update._Rounds({verifying, held}, {held}))
    pause.begin()

    found = health.busy(db_session)

    assert {k: found[k] for k in ("skusac_running", "skusac_paused", "verifikacia_running", "verifikacia_paused")} == {
        "skusac_running": 1,
        "skusac_paused": 2,
        "verifikacia_running": 1,
        "verifikacia_paused": 1,
    }
    assert found["update_paused"] is True


def test_a_verifikacia_counts_as_working_and_as_paused_only_while_it_waits_at_a_boundary():
    version_id = uuid.uuid4()
    with cockpit_update.verifying(version_id):
        assert (cockpit_update.rounds.short(), len(cockpit_update.rounds.held)) == (1, 0)
        cockpit_update.rounds.held.add(version_id)
        assert (cockpit_update.rounds.short(), len(cockpit_update.rounds.held)) == (0, 1)
    assert (cockpit_update.rounds.short(), len(cockpit_update.rounds.held)) == (0, 0)


# --- the backend the update starts ------------------------------------------------------------------------------------


def test_at_its_start_the_backend_ends_the_pause_and_sends_the_paused_runs_on_first(monkeypatch):
    paused, waiting = [uuid.uuid4()], [uuid.uuid4(), uuid.uuid4()]
    ended: list[bool] = []
    monkeypatch.setattr(cockpit_update, "end_after_restart", lambda db: ended.append(True) or True)
    monkeypatch.setattr(skusac_runner, "interrupted", lambda db: 0)
    monkeypatch.setattr(skusac_runner, "paused", lambda db: paused)
    monkeypatch.setattr(skusac_runner, "waiting", lambda db: waiting)
    sent: list[list] = []
    monkeypatch.setattr(main, "_send_skusac_on", lambda runs: sent.append(list(runs)))

    with TestClient(main.app):
        pass

    assert ended == [True], "the pause ended with the restart"
    assert sent == [paused + waiting], "the paused run goes on in the place it held, the queue waits on"
