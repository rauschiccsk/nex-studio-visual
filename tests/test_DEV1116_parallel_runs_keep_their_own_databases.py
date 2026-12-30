"""DEV-1116 — two runs of the backend tests on one machine never share, nor drop, each other's xdist worker databases.

30.12.2026 three runs of the whole suite (``scripts/backend_tests.py --all``, pytest-xdist) in three worktrees of the
cockpit on one machine: the first reported 81 failed and 511 errors, all „database "nexstudiovisual_test_gw0" does not
exist … It seems to have just been dropped“; on a database of its own the same code passed 8 402 tests. The name of a
worker's database carried only the worker id (``gw0``), the same in every run — and each run drops its database at its
start and end. CI was not hit (its own Postgres per job); the parallel work on one machine was, the very case the rule
„one database per run“ (audit 2026-08-23, finding 6) exists for.
"""

from __future__ import annotations

import os
import subprocess
import sys

from sqlalchemy import create_engine, text

from tests import conftest
from tests._db_guard import database_name, run_scoped_url

BASE = "postgresql+pg8000://u:p@h:5432/nexstudiovisual_test"


def _worker_token(monkeypatch, controller: int, worker: str = "gw0") -> str:
    """The token of the xdist worker *worker* of the run whose controller has the PID *controller*."""
    monkeypatch.setenv("PYTEST_XDIST_WORKER", worker)
    monkeypatch.setattr(os, "getppid", lambda: controller)
    return conftest._run_token()


def test_the_same_worker_of_two_runs_gets_two_databases(monkeypatch):
    first = run_scoped_url(BASE, _worker_token(monkeypatch, 111))
    second = run_scoped_url(BASE, _worker_token(monkeypatch, 222))
    assert first != second
    assert database_name(first) == "nexstudiovisual_test_p111_gw0"


def test_two_workers_of_one_run_get_two_databases(monkeypatch):
    assert run_scoped_url(BASE, _worker_token(monkeypatch, 111, "gw0")) != run_scoped_url(
        BASE, _worker_token(monkeypatch, 111, "gw1")
    )


def test_a_run_without_xdist_is_named_by_its_own_pid(monkeypatch):
    monkeypatch.delenv("PYTEST_XDIST_WORKER", raising=False)
    assert conftest._run_token() == f"p{os.getpid()}"


def test_the_sweep_drops_only_the_databases_of_a_run_that_is_gone():
    """The run with the controller 111 is alive, 222 is gone. A database without a PID — a worker's ``…_gw0`` of a run
    on the code before DEV-1116, alive in another checkout maybe — and another base's database stay."""
    names = [
        "nexstudiovisual_test_p111_gw0",
        "nexstudiovisual_test_p111_gw7",
        "nexstudiovisual_test_p111",
        "nexstudiovisual_test_p222_gw0",
        "nexstudiovisual_test_p222",
        "nexstudiovisual_test_gw0",
        "nexstudiovisual_test_guide_p222_gw0",
        "nexstudiovisual_testXp222",
        "nexstudiovisual_test_p222_gw0_copy",
    ]
    assert conftest._orphaned_run_databases(names, "nexstudiovisual_test", lambda pid: pid == 111) == [
        "nexstudiovisual_test_p222_gw0",
        "nexstudiovisual_test_p222",
    ]


def test_a_live_process_is_alive_and_a_finished_one_is_not():
    finished = subprocess.run([sys.executable, "-c", "import os; print(os.getpid())"], capture_output=True, text=True)
    assert conftest._process_alive(os.getpid())
    assert conftest._process_alive(1), "PID 1 lives — owned by root, a test run may not signal it, still alive"
    assert not conftest._process_alive(int(finished.stdout))


def test_the_sweep_in_the_middle_of_this_run_leaves_its_database():
    """The live proof: sweeping now, while this run (and, under xdist, every worker of it) is alive, keeps the
    database this test runs on."""
    url = conftest._get_test_database_url()
    conftest._sweep_orphaned_run_databases(conftest._base_test_database_url())
    admin = create_engine(url.rsplit("/", 1)[0] + "/postgres", isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as conn:
            kept = conn.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": database_name(url)}
            ).scalar()
    finally:
        admin.dispose()
    assert kept == 1
