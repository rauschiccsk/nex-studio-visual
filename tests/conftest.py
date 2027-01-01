"""Pytest configuration with SAVEPOINT transaction isolation.

Uses TEST_DATABASE_URL — NEVER the production DATABASE_URL.
Each test runs in a savepoint that is rolled back after the test,
keeping the test database clean without costly create/drop cycles.

ONE DATABASE PER RUN (audit 2026-08-23, finding 6). The base name comes from ``TEST_DATABASE_URL`` /
``settings.test_database_url``; ``_get_test_database_url`` then suffixes it with the running
process (the PID of the run's controller and the xdist worker id, else the PID — DEV-1116). Before this,
two pytest runs in the same checkout — two agents working the same ticket, which is the normal case here
— shared one database whose schema each of them DROPs at startup, and the loser reported failures that
did not exist. See ``tests._db_guard.run_scoped_url`` for the measurements. The per-run database is
created at session start and DROPPED at session end.
"""

import os
import re
import shutil
import tempfile
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Optional

# Set required env vars BEFORE any backend imports trigger Settings() instantiation
os.environ.setdefault("GITHUB_TOKEN", "ghp_test_dummy_token")

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from backend.api.dependencies import get_rag_indexer
from backend.config.settings import settings

# ``backend.db.base`` imports every ORM model — importing it here populates
# ``Base.metadata`` with every table at collection time, so a model missing from
# the registry surfaces as an import error here. The test schema itself is now
# built from the migration chain (``_reset_test_schema_to_head``), not
# ``Base.metadata.create_all``; the import is kept for that registration guard.
from backend.db.base import Base  # noqa: F401

# Explicit model imports for ``Base.metadata`` awareness — required by the
# Model Generation Checklist. ``backend.db.base`` re-exports these, but each
# new model is listed explicitly here so missing registrations surface as
# import errors during test collection.
from backend.db.models.projects import Project  # noqa: F401
from backend.db.models.system_settings import SystemSetting  # noqa: F401
from backend.db.models.tasks import Epic  # noqa: F401
from backend.db.models.versions import Version  # noqa: F401
from backend.db.session import _ensure_pg8000_driver, build_engine, get_db
from backend.main import app
from tests._db_guard import assert_test_db_distinct, run_scoped_url

#: Suffix of a run-scoped database: ``…_test_p12345`` (a run without xdist, its PID) or ``…_test_p12345_gw0`` (an
#: xdist worker of the run whose controller has that PID — DEV-1116). The PID tells the sweep whether the run that owns
#: the database is still alive; a database left behind by a run killed before its teardown is harmless but they
#: accumulate.
_RUN_DB_SUFFIX = r"_p(?P<pid>\d+)(?:_gw\d+)?"


def _run_token() -> str:
    """Identify THIS pytest process: an xdist worker by the PID of its run's controller and its worker id, a run
    without xdist by its PID.

    DEV-1116 — the worker id alone (``gw0``) is the same in every run: 30.12.2026 three runs of the whole suite in three
    worktrees on one machine shared ``…_test_gw0`` and dropped it under each other (81 failed, 511 errors „database
    "nexstudiovisual_test_gw0" does not exist“). An xdist worker is started by the controller of its run (execnet, no
    shell between — measured: the worker's parent PID is the controller's), so its parent PID names the run."""
    worker = os.environ.get("PYTEST_XDIST_WORKER")
    return f"p{os.getppid()}_{worker}" if worker else f"p{os.getpid()}"


def _run_database_pid(name: str, base_name: str) -> Optional[int]:
    """DEV-1116 — the PID of the run that owns the database *name* (:data:`_RUN_DB_SUFFIX` after *base_name*), ``None``
    for any other database: one without a PID (an xdist worker's ``…_gw0`` of a run on the code before DEV-1116, which
    may be alive in another checkout) or one that is not ours."""
    found = re.fullmatch(re.escape(base_name) + _RUN_DB_SUFFIX, name)
    return int(found.group("pid")) if found else None


def _process_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True  # alive, owned by another user
    except OSError:
        return False
    return True


def _orphaned_run_databases(names: Iterable[str], base_name: str, alive: Callable[[int], bool]) -> list[str]:
    """DEV-1116 — the run databases among *names* whose run is gone; a database of a live run — any of its workers'
    — and any database that carries no PID stay."""
    return [name for name in names if (pid := _run_database_pid(name, base_name)) is not None and not alive(pid)]


def _base_test_database_url() -> str:
    """The configured test database URL (shared name, no run suffix), ensuring pg8000 driver."""

    url = os.environ.get("TEST_DATABASE_URL", settings.test_database_url)
    return _ensure_pg8000_driver(url)


def _get_test_database_url() -> str:
    """The database THIS run owns: the configured URL, suffixed per process.

    Computed once and cached in the environment, so every caller in the run (the ``test_engine``
    fixture, the ``_guard_prod_db_isolation`` re-assertion, ``backend/tests`` which re-imports the
    fixture) agrees on one name — a second call must never mint a second database.
    """
    cached = os.environ.get("_NEXSTUDIO_RUN_TEST_DATABASE_URL")
    if cached:
        return cached
    url = run_scoped_url(_base_test_database_url(), _run_token())
    os.environ["_NEXSTUDIO_RUN_TEST_DATABASE_URL"] = url
    return url


def _drop_database(url: str) -> None:
    """Drop the database named by ``url`` (best effort — a leftover is junk, not a failure)."""
    head, _, tail = url.rpartition("/")
    db_name = tail.split("?")[0]
    admin_engine = create_engine(head + "/postgres", isolation_level="AUTOCOMMIT")
    try:
        with admin_engine.connect() as conn:
            # FORCE (PG 13+) evicts a connection some test left open; without it the DROP would block.
            conn.execute(text(f'DROP DATABASE IF EXISTS "{db_name}" WITH (FORCE)'))
    except Exception as exc:  # pragma: no cover - cleanup must never fail a green run
        print(f"[conftest] could not drop the run database {db_name!r}: {exc}")
    finally:
        admin_engine.dispose()


def _sweep_orphaned_run_databases(base_url: str) -> None:
    """Drop run databases whose pytest run is gone (a run killed before teardown).

    Only ``<base>_p<pid>`` and ``<base>_p<pid>_gw<n>`` names are considered (DEV-1116 — an xdist worker's database
    carries its run's controller PID), and only when no process with that PID is alive — a database without a PID is
    left alone, as is any database that does not look like ours (:func:`_orphaned_run_databases`). Best effort: this is
    housekeeping, never a gate.
    """
    head, _, tail = base_url.rpartition("/")
    base_name = tail.split("?")[0]
    admin_engine = create_engine(head + "/postgres", isolation_level="AUTOCOMMIT")
    try:
        with admin_engine.connect() as conn:
            names = [
                row
                for row in conn.execute(
                    text("SELECT datname FROM pg_database WHERE datname LIKE :pat"),
                    {"pat": f"{base_name}_p%"},
                ).scalars()
            ]
        for name in _orphaned_run_databases(names, base_name, _process_alive):
            _drop_database(f"{head}/{name}")
    except Exception as exc:  # pragma: no cover - housekeeping must never fail a run
        print(f"[conftest] run-database sweep skipped: {exc}")
    finally:
        admin_engine.dispose()


def _ensure_test_database_exists(test_url: str) -> None:
    """Create the test database if it does not exist.

    Connects to the default 'postgres' database to issue CREATE DATABASE.
    """
    # Derive admin URL by replacing the DB name with 'postgres'
    parts = test_url.rsplit("/", 1)
    admin_url = parts[0] + "/postgres"

    admin_engine = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    db_name = parts[1].split("?")[0]  # strip query params if any

    with admin_engine.connect() as conn:
        result = conn.execute(text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": db_name})
        if not result.scalar():
            conn.execute(text(f'CREATE DATABASE "{db_name}"'))  # noqa: S608
    admin_engine.dispose()


def _reset_test_schema_to_head(url: str) -> None:
    """Reset the test DB to the v2 migration head (drop public schema + upgrade).

    The test database is a PERSISTENT/shared Postgres. ``Base.metadata.create_all``
    is a NO-OP for any table that already exists and never ALTERs a stale
    constraint, so a pre-existing v1 schema (e.g. the 2026-05-03
    ``ck_projects_category`` constraint) would survive untouched — tests would
    then run against a v1 schema while the models + migrations describe v2.

    Instead we make the schema authoritative against the migration chain:

    1. DROP + CREATE the ``public`` schema — wipes ANY stale tables/constraints
       (including ``alembic_version``) so there is no leftover v1 state.
    2. ``alembic upgrade head`` — replays migrations 001..074 (v2 head) against
       the SEPARATE test DB via the ``-x url=...`` override honoured by
       ``migrations/env.py``. The schema therefore matches exactly what a
       production migration produces, not merely the current ORM metadata.
    """
    admin_engine = create_engine(url, isolation_level="AUTOCOMMIT")
    with admin_engine.connect() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    admin_engine.dispose()

    repo_root = Path(__file__).resolve().parent.parent
    alembic_cfg = Config(str(repo_root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(repo_root / "migrations"))
    # Routed to the test DB (NOT settings.database_url) via env.py's -x override.
    alembic_cfg.cmd_opts = type("opts", (), {"x": [f"url={url}"]})()
    command.upgrade(alembic_cfg, "head")

    # Purge the migration-seeded baseline data (migration 024 seeds the default
    # ``admin`` user + its ``user_sessions`` row). The migration chain gives us
    # the authoritative v2 SCHEMA; the seeded ADMIN ROW is production
    # environment data, not a test baseline. The whole suite is built on a
    # SAVEPOINT-per-test model where each test seeds the users/projects it
    # needs (``seed_user``, ``_seed_admin``, ``make_user``) into an otherwise
    # EMPTY DB — leaving the seeded ``admin`` in place would collide with every
    # ``seed_user(username="admin")``. Truncate it once here so each test starts
    # from "v2 schema + empty data", exactly as the fixtures expect.
    admin_engine = create_engine(url, isolation_level="AUTOCOMMIT")
    with admin_engine.connect() as conn:
        conn.execute(text("DELETE FROM user_sessions"))
        conn.execute(text("DELETE FROM users"))
    admin_engine.dispose()


@pytest.fixture(scope="session")
def test_engine():
    """Create a SQLAlchemy engine for the test database (session-scoped).

    The schema is brought to the v2 migration head (see
    ``_reset_test_schema_to_head``) rather than via ``Base.metadata.create_all``,
    so the persistent test DB always reflects migrations 001..074 and never a
    stale v1 schema.

    The database is PRIVATE TO THIS RUN (see the module docstring): created here, dropped on teardown.
    Two concurrent runs in the same checkout therefore cannot drop each other's schema mid-test, which
    is what made this gate report failures that did not exist (audit 2026-08-23, finding 6).
    """

    url = _get_test_database_url()

    # CR-NS-076: refuse to even connect if the test DB is not a DISTINCT
    # database from production. This MUST run before
    # ``_ensure_test_database_exists`` / the schema reset below — otherwise a
    # mis-set ``TEST_DATABASE_URL`` pointing at the cockpit DB would have its
    # schema DROPPED and re-migrated. Guarding here (rather than only in the
    # autouse fixture, which depends on this fixture and therefore runs after
    # setup) closes that window and also covers ``backend/tests``, which
    # re-imports this fixture but not the autouse one below.
    assert_test_db_distinct(settings.database_url, url)

    # Only AFTER the distinctness guard: the sweep issues DROP DATABASE, so it must never run against a
    # configuration the guard would have rejected.
    _sweep_orphaned_run_databases(_base_test_database_url())

    _ensure_test_database_exists(url)

    # Reset the persistent test DB to the v2 migration head before any test
    # touches it. ``Base`` is imported above purely so every ORM model is
    # registered on import (collection-time guard); the schema itself comes
    # from the migration chain, not ``create_all``.
    _reset_test_schema_to_head(url)

    # DEV-660: built like the cockpit's own engine — the suite runs on the same pool (it never makes a checkout wait).
    engine = build_engine(url)

    yield engine

    engine.dispose()
    # The run owns this database and nothing outlives the run — drop it, so repeated runs do not leave a
    # trail of ``…_test_p<pid>`` / ``…_test_p<pid>_gw<n>`` databases behind. A failure here is logged, never
    # raised: cleanup must not turn a green suite red.
    _drop_database(url)


@pytest.fixture(scope="session", autouse=True)
def _guard_prod_db_isolation(test_engine):
    """Guarantee no test can EVER write to the cockpit/PROD database (CR-NS-076).

    1. Hard-abort the run if ``TEST_DATABASE_URL`` is not a distinct database
       from the production ``settings.database_url``. ``test_engine`` already
       enforces this before touching any DB; re-asserting here keeps the
       documented isolation gate co-located with the rebind.
    2. Rebind the shared ``SessionLocal`` sessionmaker (and the module-level
       ``engine``) to the test engine for the whole session. ``SessionLocal``
       is imported BY REFERENCE everywhere, so reconfiguring the single shared
       object redirects even an un-monkeypatched ``SessionLocal()`` to the test
       DB — never the cockpit DB — closing the leak that put a full pipeline
       tree into ``nexstudio`` on 2026-06-08.

    Per-test ``monkeypatch.setattr(<module>, "SessionLocal", ...)`` overrides
    still work; they just replace an already-test-bound factory. Production
    ``backend/db/session.py`` behaviour is untouched — only the live, shared
    object is reconfigured for the duration of the test session and restored
    on teardown.

    3. Neutralise the FastAPI lifespan's ``_run_alembic_upgrade``. Every
       ``TestClient(app)`` enters the app lifespan, which calls
       ``backend.main._run_alembic_upgrade`` — and that builds its OWN Alembic
       ``Config("alembic.ini")`` that resolves to the PRODUCTION
       ``settings.database_url`` (it does NOT go through the rebind above).
       During tests that both (a) runs migrations against the cockpit/PROD DB
       and (b) explodes on the legacy ``ck_projects_category`` row, which is
       exactly the v1 schema the v2 migrations remove. The test DB is already
       brought to head by ``test_engine`` (``_reset_test_schema_to_head``), so
       the lifespan migration is redundant here — replace it with a no-op for
       the session. Production startup behaviour is untouched.
    """
    from backend.db import session as db_session_module
    from backend.main import _run_alembic_upgrade as _orig_run_alembic_upgrade

    assert_test_db_distinct(settings.database_url, _get_test_database_url())

    original_engine = db_session_module.engine
    db_session_module.SessionLocal.configure(bind=test_engine)
    db_session_module.engine = test_engine

    import backend.main as _main_module

    _main_module._run_alembic_upgrade = lambda: None

    # 4. Neutralise the lifespan's sweep of build-turn docker objects. In production it runs when the
    #    process owns no turn, so whatever wears ``build_db.OWNER_LABEL`` is garbage. A TEST process owns no
    #    turn either — but the backend that does is alive on the same host, and its build's database wears
    #    the same label. Run on ANDROS (and by the self-hosted CI runner, in the ``docker`` group), the real
    #    sweep removed the database of a running dedo-home turn (03.10.2026, ICCINT-162).
    _orig_reap_build_orphans = _main_module._reap_build_orphans

    async def _no_reap() -> list:
        return []

    _main_module._reap_build_orphans = _no_reap

    # 4b. DEV-577: …nor send a recovered build on (its turn would start a real agent), nor leave the „let the turns go“
    #     flag of a TestClient's shutdown set for the rest of the session.
    _orig_go_on_after_update = _main_module._go_on_after_update
    _main_module._go_on_after_update = lambda surviving, cut_off: []
    _orig_detach_turns = _main_module._detach_turns
    _main_module._detach_turns = lambda: None
    _orig_ask_poradca_again = _main_module._ask_poradca_again
    _main_module._ask_poradca_again = lambda interrupted: []
    #     DEV-1112: …nor send on the runs of Tester UAT waiting in the queue (each would start a browser and an agent).
    _orig_send_skusac_on = _main_module._send_skusac_on
    _main_module._send_skusac_on = lambda waiting: None
    #     DEV-1336: …nor complete a graduation — it commits into a project's repository and pushes it.
    _orig_complete_graduations = _main_module._complete_graduations
    _main_module._complete_graduations = lambda: None

    # 5. The same for the sweep of Poradca's trash (ICCINT-167): ``poradca_data_dir`` defaults to the LIVE
    #    cockpit's directory on this host — a test process has no business emptying it.
    _orig_sweep_poradca_trash = _main_module._sweep_poradca_trash
    _main_module._sweep_poradca_trash = lambda: 0
    #    DEV-978: and the sweep of Tester's browsers — it would remove the containers of a run of the live cockpit.
    _orig_sweep_skusac_browsers = _main_module._sweep_skusac_browsers

    async def _no_skusac_sweep() -> int:
        return 0

    _main_module._sweep_skusac_browsers = _no_skusac_sweep

    # 6. ICCINT-168: Costs fetch the ECB rate when a price list appears — a test never reaches the
    #    internet. A test that cares about the rate passes its own ``fetch_rate``.
    from backend.services import build_sandbox as _build_sandbox
    from backend.services import model_pricing as _model_pricing

    _orig_ecb_rate = _model_pricing.ecb_rate
    _model_pricing.ecb_rate = lambda timeout=15.0: None

    # 7. …and every build turn now reads its session transcript under the Claude config dir. On ANDROS that
    #    is the LIVE agents' directory; a test process reads (and writes) its own, empty one.
    _orig_claude_home = _build_sandbox._CLAUDE_HOME_DIR
    _build_sandbox._CLAUDE_HOME_DIR = tempfile.mkdtemp(prefix="test-claude-home-")

    # 8. DEV-413: a sandboxed build turn copies the other projects' documentation into ``project_docs_dir`` — on
    #    ANDROS the LIVE cockpit's folder, from the LIVE projects. A test process copies nowhere: the folder it is
    #    given does not exist, so a turn runs without the copy; a test of the copy points it at its own.
    _orig_project_docs_dir = settings.project_docs_dir
    settings.project_docs_dir = os.path.join(tempfile.gettempdir(), f"test-project-docs-absent-{os.getpid()}")

    # 9. DEV-534: the screenshots of the conversations — on ANDROS the LIVE cockpit's folder; a finished build in a
    #    test removes its version's folder there. A test process has its own; a test of the screenshots its tmp_path.
    _orig_conversation_images_dir = settings.conversation_images_dir
    settings.conversation_images_dir = tempfile.mkdtemp(prefix="test-conversation-images-")

    yield

    # Restore process-global state exactly as we found it.
    _main_module._run_alembic_upgrade = _orig_run_alembic_upgrade
    _main_module._reap_build_orphans = _orig_reap_build_orphans
    _main_module._go_on_after_update = _orig_go_on_after_update
    _main_module._detach_turns = _orig_detach_turns
    _main_module._ask_poradca_again = _orig_ask_poradca_again
    _main_module._send_skusac_on = _orig_send_skusac_on
    _main_module._complete_graduations = _orig_complete_graduations
    _main_module._sweep_poradca_trash = _orig_sweep_poradca_trash
    _main_module._sweep_skusac_browsers = _orig_sweep_skusac_browsers
    _model_pricing.ecb_rate = _orig_ecb_rate
    shutil.rmtree(_build_sandbox._CLAUDE_HOME_DIR, ignore_errors=True)
    _build_sandbox._CLAUDE_HOME_DIR = _orig_claude_home
    settings.project_docs_dir = _orig_project_docs_dir
    shutil.rmtree(settings.conversation_images_dir, ignore_errors=True)
    settings.conversation_images_dir = _orig_conversation_images_dir
    db_session_module.SessionLocal.configure(bind=original_engine)
    db_session_module.engine = original_engine


@pytest.fixture()
def db_connection(test_engine):
    """Provide a connection with an open transaction that is rolled back after each test."""
    connection = test_engine.connect()
    transaction = connection.begin()

    yield connection

    transaction.rollback()
    connection.close()


@pytest.fixture()
def db_session(db_connection):
    """Provide a Session using SAVEPOINT isolation.

    session.commit() flushes but does NOT commit the outer transaction.
    After the test, the outer transaction is rolled back — all changes disappear.
    """
    session = Session(
        bind=db_connection,
        join_transaction_mode="create_savepoint",
    )

    yield session

    session.close()


@pytest.fixture()
def client(db_session):
    """Provide a FastAPI TestClient with the DB dependency overridden.

    All endpoint tests should use this fixture to ensure requests
    hit the SAVEPOINT-isolated test database, not the production DB.

    Auth dependencies are NOT overridden globally here — that would
    break tests under ``tests/api/test_auth_*.py`` which deliberately
    assert the 401/403 paths. Per-router test files (``test_*_router.py``)
    inline their own RBAC overrides via the auto-patch applied during
    the M2.D RBAC roll-out (2026-05-07).
    """

    def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    # Live-doc writes (project create / task / feat / module) reindex into RAG.
    # Tests must never touch the real Qdrant/Ollama (reachable in this env) —
    # disable indexing by returning no indexer.
    app.dependency_overrides[get_rag_indexer] = lambda: None

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# Create-Project KB isolation (docs/specs/kb-ghost-root-cause.md Fix 1 +
# kb-ghost-followup.md Fix A)
# ---------------------------------------------------------------------------
#
# Lives in the ROOT conftest (not tests/integration/) so EVERY create-touching
# module can reach it, regardless of directory:
#   * tests/integration/  — pulled in for the whole suite via an autouse wrapper
#     in tests/integration/conftest.py (the Fix-A coverage gap: test_auth_flow's
#     create SUCCESS path had NO isolation, so the ghost slug ``test-auth-project``
#     recurred whenever ``template_init_script_path`` was configured).
#   * tests/test_project_router.py, tests/api/test_project_create_validation.py,
#     tests/api/test_project_ports.py — opt in via
#     ``pytestmark = pytest.mark.usefixtures("_isolate_create_project_kb")``.
#
# Deliberately NOT autouse for the ENTIRE suite: KB/RAG read tests (e.g.
# tests/integration/test_knowledge_rag.py) legitimately point settings at their
# own tmp KB, and a blanket autouse would fight them. Scope stays on the
# create-touching paths.


# ---------------------------------------------------------------------------
# Deterministic host port probe
#
# ``port_registry`` now resolves availability against the HOST (the Docker
# published-port map) as well as the ``projects`` table — without that, a port
# a neighbouring container is already serving on reads as free, which is how
# the cockpit handed out 10111 while ``nex-manager-frontend`` was publishing it.
#
# That makes the real machine an input to the test suite, which it must never
# be: ANDROS genuinely publishes 10111 / 10160-10162 / 10170-10173 and the
# suite genuinely uses 10111 / 10160 / 10161 / 10170, so an unstubbed probe
# would make port tests pass or fail depending on what happens to be running.
# The probe is therefore stubbed for EVERY test, defaulting to "host holds
# nothing"; a test that cares fills in ``host_ports``.
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _isolate_system_setting_cache():
    """Clear the process-global typed-settings cache around every test.

    ``system_setting`` memoises ``get_str`` / ``get_int`` for 30s. The DB rows
    a test writes are rolled back with its SAVEPOINT, but that cache is NOT —
    so a test upserting e.g. ``reserved_port_ranges`` would leak its value into
    later tests for half a minute, and the port range / block size / reserved
    ranges are all read through those cached getters.
    """
    from backend.services import system_setting

    system_setting.invalidate_cache()
    yield
    system_setting.invalidate_cache()


@pytest.fixture()
def host_ports() -> dict[int, str]:
    """Fake ``{host_port: container_name}`` map the port registry sees.

    Empty by default, so a test that says nothing about the host keeps its
    original meaning ("free unless our own table says otherwise"). Request
    this fixture and populate it to simulate a neighbouring container::

        def test_x(host_ports, db_session):
            host_ports[10111] = "nex-manager-frontend"
            ...
    """
    return {}


@pytest.fixture(autouse=True)
def _deterministic_host_port_probe(monkeypatch, host_ports):
    """Pin the host port probe to :func:`host_ports` and drop its cache.

    Stubs the two host-facing primitives — the Docker map reader and the bind
    probe — rather than the public helpers, so all the logic under test
    (caching, fail-closed handling, the union in the allocators) really runs.
    A test that wants to exercise probe FAILURE monkeypatches
    ``_docker_published_ports`` itself to raise ``HostProbeError``.

    The module-level snapshot cache is cleared on the way in AND out: it is
    process-global, so a value cached by one test would otherwise leak into
    the next.
    """
    from backend.services import port_registry

    def _fake_docker_published_ports(timeout: float = port_registry.HOST_PROBE_TIMEOUT_SECONDS) -> dict[int, str]:
        return dict(host_ports)

    monkeypatch.setattr(port_registry, "_docker_published_ports", _fake_docker_published_ports)
    monkeypatch.setattr(port_registry, "_bind_probe_says_taken", lambda port: False)
    port_registry.invalidate_host_port_cache()
    yield
    port_registry.invalidate_host_port_cache()


@pytest.fixture(autouse=True)
def _a_machine_with_room(monkeypatch):
    """DEV-305: every deploy asks the machine's Docker how much room its disk has.

    By DEFAULT the suite's machine has plenty of room and no images — no test reaches a real Docker (on ANDROS a live
    one). Stubs the primitives, not the public helpers, so the logic under test really runs; a test about the disk sets
    its own (``tests/test_the_cockpit_keeps_the_disk_of_the_machine.py``).
    """
    from backend.services import machine_disk

    monkeypatch.setattr(machine_disk, "_free_bytes", lambda deploy_host: 10**15)
    monkeypatch.setattr(machine_disk, "_images", lambda deploy_host: [])


@pytest.fixture(autouse=True)
def _a_backend_reached_by_its_own_name(monkeypatch):
    """DEV-306: after every deploy the cockpit asks, inside the running containers, where the backend's name leads.

    By DEFAULT the suite's containers answer with their own backend's address — no test reaches a real Docker. A test
    about it sets its own (``tests/test_a_frontend_reaches_the_backend_of_its_installation.py``).
    """
    from backend.services import backend_reach

    monkeypatch.setattr(backend_reach, "_resolved", lambda container, name, deploy_host: {"10.0.0.2"})
    monkeypatch.setattr(backend_reach, "_addresses", lambda container, deploy_host: {"10.0.0.2", "172.26.0.2"})


@pytest.fixture(autouse=True)
def _no_check_from_the_internet(monkeypatch):
    """DEV-409: after a deploy with a narrow public entry the cockpit asks a service on the internet. By DEFAULT the
    suite never goes there — the service does not answer. A test about it sets its own
    (``backend/tests/test_the_narrow_public_entry_goes_through_a_tunnel.py``)."""
    from backend.services import public_ingress

    monkeypatch.setattr(public_ingress, "_codes", lambda url: None)


@pytest.fixture(autouse=True)
def _an_app_that_reads_no_knowledge(monkeypatch):
    """DEV-410: after every deploy the cockpit reads NEX Knowledge once from an app that links it. By DEFAULT the
    suite's apps link none — no test reaches a real Docker. A test about it sets its own
    (``backend/tests/test_an_app_reads_the_knowledge_of_its_customer.py``)."""
    from backend.services import knowledge_link

    monkeypatch.setattr(knowledge_link, "_read", lambda container, deploy_host: "NOLINK")


@pytest.fixture(autouse=True)
def _names_that_lead_to_their_machine(monkeypatch):
    """DEV-405: before and after a deploy to another machine the cockpit asks public DNS where the installation's names
    lead, and creates a missing one in Cloudflare.

    By DEFAULT every name leads to the machine it is deployed to and Cloudflare is never reached — no test asks the
    real DNS or writes into the real zone. DEV-658: this machine names its installations in ``icc.sk`` like MAGER, so
    a name alone no longer tells the machine; the zone (``_zone_leads_there``) and the record of a name
    (``_ensure_name``) answer for the machine asked about. A test about the names sets its own
    (``backend/tests/test_a_deploy_elsewhere_names_its_installation.py``).
    """
    from backend.services import installation_names

    def _nothing_public(name: str) -> tuple[list[str], int]:
        return [], 0

    def _no_cloudflare(*args, **kwargs):
        raise AssertionError("a test reached Cloudflare — fake it (DEV-405)")

    monkeypatch.setattr(installation_names, "public_answer", _nothing_public)
    monkeypatch.setattr(installation_names, "_cloudflare", _no_cloudflare)
    monkeypatch.setattr(installation_names, "_zone_leads_there", lambda name, target: True)
    monkeypatch.setattr(installation_names, "_ensure_name", lambda name, target, owner: (True, ""))
    monkeypatch.setattr(installation_names, "ensure", lambda compose_path, deploy_host, owner: (True, ""))


@pytest.fixture(autouse=True)
def _a_gate_that_lets_only_tailscale_in(monkeypatch):
    """DEV-42, DEV-658: after every deploy on this machine the cockpit checks the installation cannot be reached from
    outside Tailscale — it resolves the name and asks the live server. By DEFAULT the suite's installations are as
    promised and nothing is asked. A test about the check sets its own (``tests/test_every_app_only_in_tailscale.py``).
    """
    from backend.services import private_access

    monkeypatch.setattr(private_access, "check", lambda compose_path, host, via=None: [])


@pytest.fixture(autouse=True)
def _no_real_ci_questions(monkeypatch):
    """ICCINT-70: the Verifikácia CI floor now WAITS for the run it just pushed — it retries for up to two
    minutes, then up to twenty more for the run to finish.

    That is right in production and poison in a test suite: any test whose fixture happens to name a slug
    that exists on disk would start asking the real GitHub, on a real network, in a loop. Measured the hard
    way — the suite hung until it was killed.

    So by DEFAULT the suite says "this project has no checks", which short-circuits the floor before it can
    ask anything. Tests that mean to exercise the floor say otherwise themselves (``_fake_ci``).
    """
    from backend.services import orchestrator

    monkeypatch.setattr(orchestrator, "_project_has_ci", lambda root: False)


@pytest.fixture
def short_dir():
    """A directory with a short path — for what makes a Unix socket in it (Poradca's tools server).

    The kernel takes 108 bytes for a socket path. Under a parallel run (pytest-xdist, DEV-184) every test's ``tmp_path``
    is ten characters deeper (``…/popen-gw4/…``), and Poradca's socket in it went past the limit — ten tests failed
    with „AF_UNIX path too long“ that pass one by one. In production the path is short (``/opt/data/…``)."""
    path = Path(tempfile.mkdtemp(prefix="nsv-", dir="/tmp"))
    yield path
    shutil.rmtree(path, ignore_errors=True)


@pytest.fixture(autouse=True)
def _a_test_mailbox_that_runs(monkeypatch):
    """DEV-1017: before every Tester run and after every UAT deploy the cockpit keeps the test mailbox of UAT running —
    a container on the UAT Traefik's network. By DEFAULT the suite's mailbox already runs as this version starts it,
    with its certificate older than its start — no test reaches a real Docker (on ANDROS a live one, and the CI runner
    is in the ``docker`` group). A test about the mailbox sets its own
    (``tests/test_DEV1017_skusac_reads_the_mail_of_uat.py``)."""
    from backend.services import uat_mailbox

    def _docker(*args: str, timeout: float = 0) -> tuple[int, str]:
        if args[0] == "inspect":
            return 0, f"{uat_mailbox.spec()}|true|2026-12-29T08:00:00.123456789Z"
        if args[0] == "exec":
            return 0, "1798000000"
        return 1, "Docker v skúškach nebeží."

    monkeypatch.setattr(uat_mailbox, "_docker", _docker)
    monkeypatch.setattr(uat_mailbox, "_name", lambda: (True, ""))


@pytest.fixture(autouse=True)
def _a_test_mail_server_that_runs(monkeypatch):
    """DEV-1128: where the cockpit keeps the test mailbox it keeps the mail server of UAT too — and before every e-mail
    Tester sends. By DEFAULT the suite's server already runs as this version starts it — no test reaches a real Docker.
    A test about the server sets its own (``tests/test_DEV1128_skusac_sends_a_cards_file_by_mail.py``)."""
    from backend.services import uat_mail_server

    def _docker(*args: str, timeout: float = 0) -> tuple[int, str]:
        if args[0] == "inspect":
            return 0, f"{uat_mail_server.spec()}|true"
        return 1, "Docker v skúškach nebeží."

    monkeypatch.setattr(uat_mail_server, "_docker", _docker)


@pytest.fixture(autouse=True)
def _tester_accounts_with_no_personal_data(monkeypatch):
    """DEV-1289: around every card Tester reads and puts back the personal data of its accounts in the app. By DEFAULT
    the suite's apps keep none — no test reaches a real Docker. A test about them sets its own
    (``tests/test_DEV1289_skusac_puts_back_its_accounts_personal_data.py``)."""
    from backend.services.skusac import personal_state

    def _run(container: str, program: str, payload: dict) -> dict:
        if program == personal_state.READ:
            return {"ok": True, "tables": {}}
        return {"ok": True, "done": [], "failed": []}

    monkeypatch.setattr(personal_state, "_run", _run)
