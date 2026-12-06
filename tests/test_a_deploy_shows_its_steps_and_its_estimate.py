"""DEV-644 — a running deploy says its steps, how long each usually takes and how far the build is; a finished one says
how long it took.

06.12.2026, the PROD deploy of Orthodox Hermenia 2.1.0 to MAGER: the page said „prenášam zdrojový kód a staviam
obrazy“ for 13, 32 and 45 minutes, until the cockpit's limit stopped the build — nobody could tell from the screen that
it took twice its 16–22 minutes. The Director: „Nasadenie aplikácie na UAT alebo PROD trvá dosť dlho, a za ten čas veľa
z toho neukazuje obrazovka. Určite môžeme nejako odhadnúť objem práce a zobraziť prehľadne s indikátorom?“ and „Presný
dátum a čas nasadenia je uvedené, chcel by som aby bolo za tým vypísané aj trvanie nasadenia. Chcem to aj pre UAT a aj
pre PROD“. On the ticket: „Súhlasím“.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from backend.config.settings import settings
from backend.db.models.deploy import DeployEvent
from backend.services import deploy_estimate as E
from backend.services import deploy_progress as P
from backend.services import orchestrator as O
from backend.services import uat_provisioner, verified_build
from tests import test_red_ci_after_the_gate_stops_the_deploy as red_ci

INSTALLATION = Path("/opt/customers/skit/orthodox-hermenia")

#: A build's output as BuildKit's plain progress writes it.
BUILD_OUTPUT = [
    '#0 building with "default" instance using docker driver',
    "#5 [backend 1/3] FROM docker.io/library/python:3.12-slim",
    "#5 DONE 0.4s",
    "#6 [backend 2/3] RUN pip install torch",
    "#6 0.512 Collecting torch==2.15.0",
    "#7 [frontend build 1/4] COPY package.json ./",
    "#7 CACHED",
    "#20 naming to docker.io/library/skit-orthodox-hermenia-frontend:v2.1.0 done",
]


@pytest.fixture(autouse=True)
def _clean():
    P._vycisti_vsetko()
    yield
    P._vycisti_vsetko()


class _Clock:
    def __init__(self, monkeypatch, start: float = 1_000_000.0) -> None:
        self.now = start
        monkeypatch.setattr(P.time, "time", lambda: self.now)

    def wait(self, seconds: float) -> None:
        self.now += seconds


# ── 1. each step keeps its time ──────────────────────────────────────────────


def test_every_finished_step_keeps_how_long_it_took(monkeypatch) -> None:
    clock = _Clock(monkeypatch)
    P.zacni(INSTALLATION)
    clock.wait(8)
    P.krok(INSTALLATION, P.KROK_STAVBA)
    clock.wait(812)
    P.krok(INSTALLATION, P.KROK_SPUSTENIE)
    clock.wait(20)
    P.krok(INSTALLATION, P.KROK_MIGRACIA)
    clock.wait(5)

    run = P.skonci(INSTALLATION)

    assert run is not None
    assert run.hotove == (("priprava", 8), ("stavba", 812), ("spustenie", 20), ("migracia", 5))
    assert run.zaznam()[1] == {"key": "stavba", "seconds": 812}
    assert run.skoncene == clock.now
    assert P.bezi(INSTALLATION) is False


def test_the_end_of_nothing_returns_nothing() -> None:
    assert P.skonci(INSTALLATION) is None


def test_a_deploy_plans_the_backup_only_on_prod_and_the_cleanup_only_elsewhere() -> None:
    assert P.planned("uat", elsewhere=False) == ["priprava", "stavba", "spustenie", "migracia", "overenie"]
    assert P.planned("prod", elsewhere=True) == [
        "priprava",
        "stavba",
        "zaloha",
        "spustenie",
        "migracia",
        "overenie",
        "upratovanie",
    ]


# ── 2. the build says where it is ────────────────────────────────────────────


def test_the_build_counts_its_images_and_steps_from_its_output() -> None:
    P.zacni(INSTALLATION)
    P.krok(INSTALLATION, P.KROK_STAVBA)
    P.stavba_obrazov(INSTALLATION, 6)

    for line in BUILD_OUTPUT:
        P.riadok_stavby(INSTALLATION, line)

    assert P.stav(INSTALLATION).stavba == P.BuildProgress(images_done=1, images_total=6, steps_done=2, steps_total=7)
    assert P.stav(INSTALLATION).obrazov == 6


def test_the_counts_belong_to_the_build_only() -> None:
    P.zacni(INSTALLATION)
    P.krok(INSTALLATION, P.KROK_STAVBA)
    P.stavba_obrazov(INSTALLATION, 6)
    P.riadok_stavby(INSTALLATION, BUILD_OUTPUT[1])

    P.krok(INSTALLATION, P.KROK_ZALOHA)
    P.riadok_stavby(INSTALLATION, BUILD_OUTPUT[2])

    assert P.stav(INSTALLATION).stavba is None


@pytest.mark.asyncio
async def test_a_step_hands_its_output_line_by_line_as_it_comes() -> None:
    heard: list[str] = []
    script = "printf '#5 [backend 1/3] FROM x\\n'; printf '#5 DONE 0.1s\\n'; printf 'no newline at the end'"
    listening = O._STEP_LINES.set(heard.append)
    try:
        done, why = await O._deploy_compose_step(["sh", "-c", script], {}, asyncio.get_running_loop().time() + 30, 30)
    finally:
        O._STEP_LINES.reset(listening)

    assert (done, why) == (True, "")
    assert heard == ["#5 [backend 1/3] FROM x", "#5 DONE 0.1s", "no newline at the end"]


@pytest.mark.asyncio
async def test_a_failed_step_still_says_the_end_of_its_output() -> None:
    listening = O._STEP_LINES.set(lambda line: None)
    try:
        done, why = await O._deploy_compose_step(
            ["sh", "-c", "printf 'the build broke here'; exit 3"], {}, asyncio.get_running_loop().time() + 30, 30
        )
    finally:
        O._STEP_LINES.reset(listening)

    assert (done, why) == (False, "exit 3: the build broke here")


@pytest.mark.asyncio
async def test_the_build_is_read_in_plain_progress_and_its_limit_is_said(monkeypatch, tmp_path) -> None:
    compose = tmp_path / "docker-compose.yml"
    compose.write_text(
        "services:\n  backend:\n    build: ./backend\n  worker:\n    build: ./backend\n  db:\n    image: postgres\n",
        encoding="utf-8",
    )
    seen: dict = {}

    async def _step(cmd, env, deadline, step_limit):
        seen["env"] = env
        listener = O._STEP_LINES.get()
        for line in BUILD_OUTPUT:
            listener(line)
        return False, "stop here"

    async def _no_provenance(*_a, **_k):
        return {}

    monkeypatch.setattr(O, "_deploy_compose_step", _step)
    monkeypatch.setattr(O, "_build_provenance_env", _no_provenance)
    monkeypatch.setattr(O, "_uat_compose_path", lambda *a, **k: compose)
    monkeypatch.setattr(verified_build, "prepare", lambda compose, commit=None: verified_build.Preparation(None))
    P.zacni(compose.parent)

    await O._run_uat_deploy("nex-manager", "skit", environment="uat", customer_slug="skit", app="manager")

    assert seen["env"]["COMPOSE_PROGRESS"] == "plain"
    assert seen["env"]["BUILDKIT_PROGRESS"] == "plain"
    run = P.stav(compose.parent)
    assert run.stavba == P.BuildProgress(images_done=1, images_total=2, steps_done=2, steps_total=7)
    assert settings.deploy_build_timeout_seconds - 5 <= E.view(run, [], E.Usual({}, None)).stops_in_seconds
    assert O._STEP_LINES.get() is None, "the listener belongs to the build only"


@pytest.mark.asyncio
async def test_the_migration_is_a_step_of_its_own(monkeypatch, tmp_path) -> None:
    compose = tmp_path / "docker-compose.yml"
    compose.write_text("services:\n  backend:\n    build: ./backend\n", encoding="utf-8")
    during: list[str] = []

    async def _step(cmd, env, deadline, step_limit):
        return True, ""

    async def _migrate(*_a, **_k):
        during.append(P.stav(compose.parent).krok)
        return False, "stop here"

    async def _no_provenance(*_a, **_k):
        return {}

    async def _no_predecessors(*_a, **_k):
        return True, ""

    async def _made(*_a, **_k):
        return [], ""

    monkeypatch.setattr(O, "_deploy_compose_step", _step)
    monkeypatch.setattr(O, "remove_predecessors", _no_predecessors)
    monkeypatch.setattr(O, "_run_post_up_migration", _migrate)
    monkeypatch.setattr(O, "_build_provenance_env", _no_provenance)
    monkeypatch.setattr(O, "_uat_compose_path", lambda *a, **k: compose)
    monkeypatch.setattr(O.instance_data_dirs, "prepare", lambda *a, **k: ([], ""))
    monkeypatch.setattr(O.instance_data_dirs, "align_owners", lambda *a, **k: ([], ""))
    monkeypatch.setattr(verified_build, "prepare", lambda compose, commit=None: verified_build.Preparation(None))
    P.zacni(compose.parent)

    await O._run_uat_deploy("nex-manager", "skit", environment="uat", customer_slug="skit", app="manager")

    assert during == [P.KROK_MIGRACIA]
    assert [key for key, _s in P.stav(compose.parent).hotove] == ["priprava", "stavba", "spustenie"]


# ── 3. the usual time of a step ──────────────────────────────────────────────


def _event(db, project, customer, *, machine: str, steps: dict[str, int], status: str = "ok") -> DeployEvent:
    start = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    event = DeployEvent(
        customer_id=customer.id,
        project_id=project.id,
        version_number="1.7.0",
        environment="prod",
        event_type="deploy",
        status=status,
        machine=machine,
        started_at=start,
        finished_at=start + timedelta(seconds=sum(steps.values())),
        steps=[{"key": k, "seconds": s} for k, s in steps.items()],
    )
    db.add(event)
    db.flush()
    return event


def _project_with_customer(db):
    project, _version = red_ci._finished_version(db)
    project.name = f"Projekt {project.slug}"  # two projects in one test — the name is unique
    db.flush()
    customer = red_ci.customer_service.create(
        db, project.id, red_ci.CustomerCreate(name="SKIT", slug=f"skit{project.slug[-4:]}", subdomain="skit")
    )
    return project, customer


def test_the_usual_time_is_the_median_of_this_projects_deploys_to_this_machine(db_session) -> None:
    project, customer = _project_with_customer(db_session)
    for build in (1200, 1320, 960):
        _event(db_session, project, customer, machine="mager", steps={"stavba": build, "zaloha": 30})
    _event(db_session, project, customer, machine="mager", steps={"stavba": 2700}, status="failed")
    _event(db_session, project, customer, machine="", steps={"stavba": 60})

    usual = E.usual(db_session, project.id, "mager")

    assert usual == E.Usual({"stavba": 1200, "zaloha": 30}, "projekt")


def test_without_its_own_deploys_a_project_gets_the_machines(db_session) -> None:
    other, other_customer = _project_with_customer(db_session)
    project, _customer = _project_with_customer(db_session)
    _event(db_session, other, other_customer, machine="mager", steps={"stavba": 300})

    assert E.usual(db_session, project.id, "mager") == E.Usual({"stavba": 300}, "stroj")
    assert E.usual(db_session, project.id, "") == E.Usual({}, None), "no history — no number, never a made-up one"


# ── 4. where the running deploy stands ───────────────────────────────────────


def _running_backup(monkeypatch) -> P.Priebeh:
    clock = _Clock(monkeypatch)
    P.zacni(INSTALLATION)
    clock.wait(10)
    P.krok(INSTALLATION, P.KROK_STAVBA)
    clock.wait(600)
    P.krok(INSTALLATION, P.KROK_ZALOHA)
    clock.wait(40)
    return P.stav(INSTALLATION)


def test_the_rest_takes_the_usual_times_of_the_steps_to_come(monkeypatch) -> None:
    run = _running_backup(monkeypatch)
    usual = E.Usual(
        {"priprava": 9, "stavba": 500, "zaloha": 60, "spustenie": 20, "migracia": 5, "overenie": 15}, "projekt"
    )

    seen = E.view(run, P.planned("prod", elsewhere=False), usual, now=P.time.time())

    assert [(s.key, s.state, s.seconds) for s in seen.steps] == [
        ("priprava", "hotovy", 10),
        ("stavba", "hotovy", 600),
        ("zaloha", "bezi", 40),
        ("spustenie", "caka", None),
        ("migracia", "caka", None),
        ("overenie", "caka", None),
    ]
    assert seen.remaining_seconds == (60 - 40) + 20 + 5 + 15
    assert seen.longer_than_usual is False


def test_a_step_to_come_without_history_leaves_the_rest_unsaid(monkeypatch) -> None:
    run = _running_backup(monkeypatch)
    usual = E.Usual({"zaloha": 60, "spustenie": 20, "migracia": 5}, "stroj")

    seen = E.view(run, P.planned("prod", elsewhere=False), usual, now=P.time.time())

    assert seen.remaining_seconds is None


def test_a_step_is_longer_than_usual_only_past_both_the_factor_and_the_margin(monkeypatch) -> None:
    run = _running_backup(monkeypatch)
    now = P.time.time()
    plan = P.planned("prod", elsewhere=False)

    assert E.view(run, plan, E.Usual({"zaloha": 20}, "projekt"), now=now).longer_than_usual is False  # 40 s of 20
    assert E.view(run, plan, E.Usual({"zaloha": 20}, "projekt"), now=now + 101).longer_than_usual is True
    assert E.view(run, plan, E.Usual({"zaloha": 360}, "projekt"), now=now + 460).longer_than_usual is False
    assert E.view(run, plan, E.Usual({"zaloha": 360}, "projekt"), now=now + 541).longer_than_usual is True


def test_a_step_the_deploy_skipped_reads_done_without_a_time(monkeypatch) -> None:
    clock = _Clock(monkeypatch)
    P.zacni(INSTALLATION)
    clock.wait(5)
    P.krok(INSTALLATION, P.KROK_OVERENIE)

    seen = E.view(P.stav(INSTALLATION), P.planned("uat", elsewhere=False), E.Usual({}, None), now=clock.now)

    assert [(s.key, s.state, s.seconds) for s in seen.steps] == [
        ("priprava", "hotovy", 5),
        ("stavba", "hotovy", None),
        ("spustenie", "hotovy", None),
        ("migracia", "hotovy", None),
        ("overenie", "bezi", 0),
    ]


# ── 5. the record and the page ───────────────────────────────────────────────


async def test_a_deploy_records_when_it_ran_and_how_long_each_step_took(db_session, monkeypatch, tmp_path) -> None:
    from backend.services import ci_status
    from backend.services import deploy as deploy_service

    clock = _Clock(monkeypatch)

    async def _runner(**kwargs):
        place = uat_provisioner.instance_dir_for(
            environment="uat", customer_slug="mager", full_project_slug=kwargs["project_slug"]
        )
        clock.wait(7)
        P.krok(place, P.KROK_STAVBA)
        clock.wait(300)
        return True, "OK", "https://uat-mager-x.isnex.eu"

    async def _green(project_root, sha=None, *, cerstvy=False):
        return red_ci._ci("green", detail="CI zelené")

    monkeypatch.setattr(red_ci.orchestrator.claude_agent, "PROJECTS_ROOT", tmp_path)
    project, _version = red_ci._finished_version(db_session)
    customer = red_ci.customer_service.create(
        db_session, project.id, red_ci.CustomerCreate(name="MÁGERSTAV", slug="mager", subdomain="mager")
    )
    monkeypatch.setattr(red_ci.orchestrator, "_project_has_ci", lambda root: False)
    monkeypatch.setattr(ci_status, "stav_commitu", _green)

    outcome = await deploy_service.deploy(
        db_session,
        customer.id,
        version_number="1.7.0",
        environment="uat",
        actor_id=project.created_by,
        deploy_runner=_runner,
    )

    event, _url, _bumped = outcome
    assert event.steps == [{"key": "priprava", "seconds": 7}, {"key": "stavba", "seconds": 300}]
    assert (event.finished_at - event.started_at).total_seconds() == 307
    assert deploy_service.deploy_seconds(event) == 307
    row = deploy_service.build_matrix(db_session, project, ci=red_ci._ci("green", detail="CI zelené"))["rows"][0]
    assert row["uat_last_deploy_seconds"] == 307
    assert row["prod_last_deploy_seconds"] is None


def test_a_deploy_recorded_before_the_times_has_no_duration() -> None:
    from backend.services import deploy as deploy_service

    assert deploy_service.deploy_seconds(DeployEvent(started_at=None, finished_at=None)) is None
    assert deploy_service.deploy_seconds(None) is None
