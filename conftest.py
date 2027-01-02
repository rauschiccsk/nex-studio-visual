"""Repo-root conftest — applies to BOTH ``tests/`` and ``backend/tests/``.

``pyproject.toml`` sets ``testpaths = ["tests", "backend/tests"]`` and pytest walks up
from each test file for conftest.py, so a fixture defined in either suite's own conftest
is invisible to the other. Anything that must hold for the whole run belongs here.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.api.dependencies import get_knowledge_base_writer
from backend.config.settings import settings
from backend.main import app
from backend.services import deploy_notices, nexshared, plane_gateway, template_bootstrap
from backend.services.knowledge_base_writer import KnowledgeBaseWriter

# DEV-85: ``TestClient(app)`` runs the app's real life cycle — the main-branch watch would ask GitHub and send Telegram
# messages. Here, at the root, so both test trees see it (pytest reads a conftest only upwards from a test).
settings.ci_watch_enabled = False
settings.kb_publish_enabled = False
settings.build_reminders_enabled = False
settings.ci_runner_cache_retention_enabled = False
settings.plane_follow_enabled = False
settings.uat_triage_enabled = False  # DEV-1331 — the pass asks the agent


@pytest.fixture(autouse=True)
def _library_releases_asked_anew():
    """DEV-1329: GitHub's answers about the libraries' releases are shared a while in the process — each test starts
    without them, so one test's answer (or its fake GitHub) never answers another."""
    nexshared.forget_releases()
    yield
    nexshared.forget_releases()


@pytest.fixture(autouse=True)
def _plane_answers_asked_anew():
    """DEV-1384: the Plane key's window and what a register is made of are shared by every gateway of the process —
    each test starts without them, so one test's fake Plane never answers another."""
    plane_gateway.forget()
    yield
    plane_gateway.forget()


@pytest.fixture(autouse=True)
def _every_deploy_notice_has_its_kind():
    """DEV-992 — a deploy notice without its kind would be drawn as a warning whether the Manažér has to act or not;
    the test that made one fails, so the rule needs no list of the places that write notices."""
    deploy_notices.unkinded.clear()
    yield
    made = list(deploy_notices.unkinded)
    deploy_notices.unkinded.clear()
    assert not made, f"A deploy notice without its kind (deploy_notices.information / warning): {made[0][:200]!r}"


@pytest.fixture(autouse=True)
def _isolate_port_registry(tmp_path_factory, monkeypatch):
    """Keep the suite off the LIVE KB port registry.

    ``reserved_ranges_status`` reads ``/home/icc/knowledge/infrastructure/port-registry.yaml``
    (ICCINT-2). Left alone, tests depend on which blocks ICC has allocated in real life —
    the registry reserved 10110-10159 for NEX Automat and 10180-10189 for NEX Asistent, and
    a dozen tests that had picked ports in those ranges turned red for a reason that had
    nothing to do with what they were testing. Worse, they would turn red again on any
    future allocation, at a moment unrelated to the change that triggered it.

    Pointing at an absent file makes the service fall back to the ``reserved_port_ranges``
    setting, which is what the existing suite already controls per-test.

    The one test that WANTS the real file (``backend/tests/test_port_registry_reservations``
    ::test_live_registry_protects_the_block_that_was_handed_out) sets the attribute back
    explicitly, so the opt-in is visible rather than a silent skip.
    """
    from backend.services import port_registry

    absent = tmp_path_factory.mktemp("no-registry") / "port-registry.yaml"
    monkeypatch.setattr(port_registry, "PORT_REGISTRY_FILE", absent)


#: The Knowledge Base the cockpit runs against — read before any test points the setting elsewhere.
_LIVE_KNOWLEDGE_BASE = Path(settings.knowledge_base_path).resolve()


@pytest.fixture(autouse=True)
def _isolate_knowledge_base_git(monkeypatch):
    """No test commits into the LIVE Knowledge Base or sends it to GitHub (DEV-94).

    Every git command the cockpit runs on a Knowledge Base goes through ``kb_git._run``. On the live one it fails the
    test instead of running: a test that gets there is a gap in its isolation, and a commit there would be pushed.
    """
    from backend.services import kb_git

    real_run = kb_git._run

    def _run(root, args, **kwargs):
        if Path(root).resolve() == _LIVE_KNOWLEDGE_BASE:
            pytest.fail(f"a test ran `git {' '.join(args[:2])}` on the live Knowledge Base {root}")
        return real_run(root, args, **kwargs)

    monkeypatch.setattr(kb_git, "_run", _run)


@pytest.fixture(autouse=True)
def _isolate_knowledge_base_owner(monkeypatch):
    """No test asks who owns the LIVE Knowledge Base (DEV-144).

    What the cockpit writes into a Knowledge Base it hands to that base's owner (``kb_owner.owner``). A test that gets
    there with a temporary copy compares the copy against the owner of the live one — equal only while the suite runs
    as that owner. It did on the old CI runner; 19.10.2026 a runner with another user turned the gap red.
    """
    from backend.services import kb_owner

    real_owner = kb_owner.owner

    def owner(root):
        if Path(root).resolve() == _LIVE_KNOWLEDGE_BASE:
            pytest.fail(f"a test asked who owns the live Knowledge Base {root}")
        return real_owner(root)

    monkeypatch.setattr(kb_owner, "owner", owner)


@pytest.fixture(autouse=True)
def _isolate_schema_publishing(tmp_path_factory, monkeypatch):
    """Keep the suite from ever committing into the LIVE Knowledge Base (DEV-7).

    Approving a database schema commits into the Knowledge Base repository. Every path in the pipeline reaches
    it through ``database_schema.kb_root()``, so here it points at an empty folder that is no repository: a test
    that walks into the approval by accident is refused, it never writes. Tests about publishing point it at
    their own repository explicitly.
    """
    from backend.services import database_schema

    empty = tmp_path_factory.mktemp("no-knowledge-base")
    monkeypatch.setattr(database_schema, "kb_root", lambda: empty)


@pytest.fixture(autouse=True)
def _isolate_smoke_scratch(tmp_path_factory, monkeypatch):
    """Keep the suite off the LIVE scratch folder of project checks (DEV-58).

    Every run of a project's release check makes and removes a folder under ``release_smoke_tmp_root`` and the
    backend's start sweeps it; here it is an empty folder of this run. Tests about a missing root point it
    elsewhere explicitly.
    """
    monkeypatch.setattr(settings, "release_smoke_tmp_root", str(tmp_path_factory.mktemp("smoke-scratch")))


@pytest.fixture(autouse=True)
def _isolate_release_acceptance_log(tmp_path_factory, monkeypatch):
    """Keep the suite off the LIVE files with the whole output of the projects' release checks (DEV-989)."""
    monkeypatch.setattr(settings, "release_acceptance_log_dir", str(tmp_path_factory.mktemp("release-acceptance")))


@pytest.fixture(autouse=True)
def _no_smoke_crash_window(monkeypatch):
    """Let the launch check look at the services a second time at once (DEV-232).

    Live, the second look waits until ``settings.smoke_crash_window_seconds`` passed since the first, so a service
    caught running between two crashes is seen restarted; here every passing launch check would sleep for it. The
    window is pinned by its own test, which sets it explicitly.
    """
    monkeypatch.setattr(settings, "smoke_crash_window_seconds", 0)


@pytest.fixture(autouse=True)
def _isolate_audit_browser(monkeypatch):
    """Keep the suite from preparing the Auditor's browser image on the LIVE Docker (DEV-70).

    Every verification round asks for it first, and preparing it may pull 2.56 GB — over the very line DEV-70 protects;
    the test job runs on ANDROS. Here it is ready; tests about the preparation give it a fake Docker explicitly.
    """
    from backend.services import host_docker_guard

    monkeypatch.setattr(host_docker_guard, "ensure_audit_browser", lambda: host_docker_guard.READY)


@pytest.fixture(autouse=True)
def _isolate_agent_profiles(tmp_path_factory, monkeypatch):
    """Keep the role profiles the cockpit writes for turns outside the sandbox in this run's folder (DEV-70)."""
    monkeypatch.setattr(settings, "agent_profile_dir", str(tmp_path_factory.mktemp("agent-profiles")))


@pytest.fixture(autouse=True)
def _isolate_instance_health(monkeypatch):
    """Keep the suite from asking a LIVE installation how it is (DEV-67).

    Every deploy asks the installation's backend for its health before and after the new version starts —
    ``docker compose exec`` into a container. The test job runs on ANDROS next to live installations, and a runner
    test that fakes provisioning may name a real installation's compose. Here the health is unreadable, which the
    deploy treats as "nothing to compare". Tests about the health check stub its Docker step explicitly.
    """
    from backend.services import orchestrator

    async def _unreadable(*_args, **_kwargs):
        return None

    monkeypatch.setattr(orchestrator, "instance_health", _unreadable)


#: Skutočný pracovný priečinok. Počas skúšok doň nesmie ukazovať ŽIADNY modul.
_SKUTOCNY_PROJECTS_ROOT = Path("/opt/projects")


def _moduly_s_cestou_na_projekty():
    """Moduly `backend.services`, ktoré si pamätajú vlastnú kópiu cesty k projektom.

    ⚠️ Hľadá sa PRAVIDLOM, nie zoznamom. Predošlá podoba izolácie vymenúvala dva moduly — a vlastnú
    kópiu ``Path("/opt/projects")`` má šesť. 26.09.2026 tak pri behu skúšok pribudlo do skutočného
    priečinka trinásť projektov; zapisoval ich ``version.write_zadanie`` cez ``_PROJECTS_ROOT``,
    o ktorom izolácia nevedela. Zoznam sa rozíde pri siedmom module; pravidlo nie.
    """
    import importlib
    import pkgutil

    import backend.services as balik

    najdene = []
    for info in pkgutil.iter_modules(balik.__path__):
        try:
            modul = importlib.import_module(f"backend.services.{info.name}")
        except Exception:  # noqa: BLE001 — modul, ktorý sa nedá načítať, nemá ako zapisovať
            continue
        for meno in dir(modul):
            if "PROJECTS_ROOT" not in meno.upper():
                continue
            if getattr(modul, meno, None) == _SKUTOCNY_PROJECTS_ROOT:
                najdene.append((modul, meno))
    return najdene


@pytest.fixture(scope="session", autouse=True)
def _isolate_projects_root(tmp_path_factory):
    """Presmeruje cestu k projektom do dočasného priečinka pre CELÝ beh — v OBOCH skúšobniach.

    **Prečo to je tu a nie v `tests/conftest.py`.** ``pyproject.toml`` má dve cesty ku skúškam
    (``tests`` a ``backend/tests``) a pytest hľadá conftest smerom NAHOR od každého súboru — takže
    fixtúra v jednej skúšobni je pre druhú neviditeľná. Izolácia tam bola a skúška, ktorá odpad
    vyrába (``backend/tests/test_metrics_phase_stamp.py``), býva v tej druhej. Od júla tak do
    skutočného priečinka pribudlo 54 priečinkov ``metrics-phase-<hex>`` (ICCINT-157).

    **A prečo sa moduly hľadajú, nie vymenúvajú** — viď :func:`_moduly_s_cestou_na_projekty`.

    Per-test ``monkeypatch.setattr(<modul>, "PROJECTS_ROOT", ...)`` naďalej prebíja; toto len
    odsúva PREDVOLENÚ hodnotu preč od skutočného priečinka.
    """
    tmp = tmp_path_factory.mktemp("projects_root")
    povodne = [(modul, meno, getattr(modul, meno)) for modul, meno in _moduly_s_cestou_na_projekty()]
    for modul, meno, _stara in povodne:
        setattr(modul, meno, tmp)
    yield tmp
    for modul, meno, stara in povodne:
        setattr(modul, meno, stara)


# ⚠️ ICCINT-157: TÁTO fixtúra býva v KOREŇOVOM conftest, aby ju videli OBE skúšobne.
# Dovtedy bola v `tests/conftest.py` a `backend/tests/` do nej nevidí — preto jeho skúšky
# zakladania projektu chodili po skutočnom `/opt/projects` a nechávali tam odpad.
# Zámerne NIE autouse: skúšky, ktoré čítajú Znalostnú bázu, si ju nastavujú samy. Prihlasuje sa
# cez `pytestmark = pytest.mark.usefixtures("_isolate_create_project_kb")`.


@pytest.fixture()
def _isolate_create_project_kb(tmp_path, monkeypatch):
    """Redirect the Create-Project flow's KB writes to an ISOLATED tmp KB.

    ``POST /api/v1/projects`` has bootstrap side-effects (the ``init.sh``
    subprocess, the :class:`KnowledgeBaseWriter`) that otherwise land dirs
    under the SHARED ``/home/icc/knowledge/projects/<slug>/`` — the ghost
    scaffold dirs cleaned by hand 2026-06-13 + 2026-07-09. Isolation, not
    clean-up: point the KB root at ``tmp_path`` so nothing touches the real KB
    even on a mid-test crash, and force ``init.sh`` into ``dry_run`` so its
    subprocess performs no ``/opt/projects`` or KB filesystem writes regardless
    of whether ``template_init_script_path`` is configured in this environment.

    Neutralises all three ghost vectors:
      1. ``settings.knowledge_base_path`` → tmp (``get_knowledge_base_writer``
         reads it at call time).
      2. ``get_knowledge_base_writer`` DI on the shared app → a tmp-rooted
         writer (belt-and-suspenders; modules that mount the router on their
         OWN app also override this on that app).
      3. ``invoke_init_script`` → dry-run (the historical ghost vector).

    Doubles as a live regression sentinel: snapshots the real KB ``projects``
    dir before the test and asserts NO new dir appeared there afterwards (the
    exact ghost-dir check the fix targets).
    """
    # Capture the REAL KB projects dir BEFORE we monkeypatch settings.
    real_kb_projects = Path(settings.knowledge_base_path) / "projects"
    before = {p.name for p in real_kb_projects.iterdir()} if real_kb_projects.is_dir() else set()

    kb_root = tmp_path / "knowledge"
    (kb_root / "projects").mkdir(parents=True)

    # (1) Settings-rooted KB access (``get_knowledge_base_writer`` reads this at
    #     call time) + (2) belt-and-suspenders DI override of the writer itself.
    monkeypatch.setattr(settings, "knowledge_base_path", str(kb_root))
    app.dependency_overrides[get_knowledge_base_writer] = lambda: KnowledgeBaseWriter(kb_root)

    # (3) init.sh — the historical ghost vector. Force dry-run so the subprocess
    #     never writes to /opt/projects or the KB even if the init script path is
    #     configured. Patched on the route module because it imports
    #     ``invoke_init_script`` by value (binding-by-value), so patching the
    #     source module would not rebind the route's reference.
    real_invoke = template_bootstrap.invoke_init_script

    def _dry_run_invoke(db, project, **kwargs):
        kwargs.setdefault("dry_run", True)
        return real_invoke(db, project, **kwargs)

    monkeypatch.setattr("backend.api.routes.projects.invoke_init_script", _dry_run_invoke)

    yield kb_root

    app.dependency_overrides.pop(get_knowledge_base_writer, None)

    after = {p.name for p in real_kb_projects.iterdir()} if real_kb_projects.is_dir() else set()
    new_dirs = after - before
    assert not new_dirs, (
        f"Create-Project test polluted the real KB {real_kb_projects}: {sorted(new_dirs)} — "
        "KB isolation broke (docs/specs/kb-ghost-root-cause.md Fix 1 / kb-ghost-followup.md Fix A)."
    )


@pytest.fixture(autouse=True)
def _no_installation_of_this_machine_in_the_way(monkeypatch):
    """A deploy to another machine finds no installation of this machine in its working folder (DEV-277).

    Live, the deploy asks this machine's Docker which containers come from that folder; the suite runs with
    ``DOCKER_HOST=unix:///nonexistent``, so the question fails and every deploy to another machine would be refused.
    The guard's own tests answer it explicitly — an installation running here, a stopped one, a Docker that cannot be
    asked.
    """
    from backend.services import uat_provisioner

    monkeypatch.setattr(uat_provisioner, "_containers_here_of", lambda instance_dir: ([], None))


@pytest.fixture(autouse=True)
def _no_docker_for_the_data_owners(monkeypatch):
    """A deploy's step that gives the data to the application's user asks no Docker (DEV-280).

    Live it asks the Docker of the machine the installation runs on — for an installation on MAGER over
    ``ssh://mager``. Here every image answers that it runs as root and no volume exists, so the step changes nothing
    and reaches no machine. Its own tests answer for themselves.
    """
    import subprocess

    from backend.services import instance_data_dirs

    def _docker(cmd, deploy_host, timeout):
        if "--entrypoint" in cmd:
            return subprocess.CompletedProcess(cmd, 0, "uid=0(root) gid=0(root) groups=0(root)\n", "")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(instance_data_dirs, "_docker", _docker)


@pytest.fixture(autouse=True)
def _no_real_deploy_rehearsal(monkeypatch):
    """DEV-329 — after a passing smoke the Verifikácia rehearses the deploy: real installations are read, images built.

    By DEFAULT no test reaches it — a smoke test would otherwise read /opt/uat and spawn Docker. The rehearsal's own
    tests call its parts, and the real ``rehearse`` they import before this fixture runs.
    """
    from backend.services import deploy_rehearsal

    async def rehearsed(project_slug: str, version: str, **_kw: object) -> tuple[bool, str]:
        return True, "Skúška nasadenia: v skúškach kokpitu sa nespúšťa."

    monkeypatch.setattr(deploy_rehearsal, "rehearse", rehearsed)


@pytest.fixture(autouse=True)
def _no_real_version_question(monkeypatch):
    """DEV-336 — after every deploy the cockpit asks, inside the running backend, which version it reports.

    By DEFAULT no test reaches a real Docker for it: the version cannot be read, which is no claim. The tests about it
    call the real ``instance_version`` they import before this fixture runs.
    """
    from backend.services import orchestrator

    async def unread(compose, project_slug, deploy_host=None):
        return None

    monkeypatch.setattr(orchestrator, "instance_version", unread)


@pytest.fixture(autouse=True)
def _no_real_image_removal(monkeypatch):
    """DEV-342 — deleting a project throws its images away on the machine's Docker.

    By DEFAULT no test reaches a real Docker for it: nothing is removed and nothing is said. The tests about it call the
    real ``throw_away_project_images`` they import before this fixture runs.
    """
    from backend.services import orchestrator

    monkeypatch.setattr(orchestrator, "throw_away_project_images", lambda repositories: None)


@pytest.fixture(autouse=True)
def _no_real_health_question_after_founding(monkeypatch):
    """DEV-349 — after a project is founded, the smoke asks its backend for its health inside the stack (a real
    ``docker compose exec``). By DEFAULT no test reaches a real Docker for it: the answer is "nothing to report". The
    tests about it call the real ``_ask_backend_health`` they import before this fixture runs."""
    from backend.services import create_project_postscaffold

    monkeypatch.setattr(create_project_postscaffold, "_ask_backend_health", lambda *a, **k: None)


# ── DEV-635: no test reaches a live installation ─────────────────────────────────────────────────────────────────────
#
# 05.12.2026 a test of the adoption ran the real render with the right to write over a hand-written installation —
# into /opt/uat/andros/nex-manager, the live UAT of ANDROS s.r.o. on this machine: its docker-compose.yml and .env were
# replaced. Until then only discipline kept the suite away (every test replaces the render itself); one test that did
# not was enough. Installations live here under /opt/uat and /opt/customers, and on the customers' machines behind
# Docker over ssh — the suite reaches neither.

#: Where installations live on this machine. During the suite NO module may point here.
LIVE_INSTALLATION_ROOTS = (Path("/opt/uat"), Path("/opt/customers"))


def _modules_with_a_live_installation_root():
    """``(module, name, root)`` for every module of ``backend.services`` and ``backend.api`` keeping its own copy of an
    installation root — found by rule, not listed, for the reason :func:`_moduly_s_cestou_na_projekty` gives."""
    import importlib
    import pkgutil

    import backend.api
    import backend.services

    found = []
    for package in (backend.services, backend.api):
        for info in pkgutil.walk_packages(package.__path__, f"{package.__name__}."):
            try:
                module = importlib.import_module(info.name)
            except Exception:  # noqa: BLE001 — a module that cannot be loaded cannot write either
                continue
            for name, value in vars(module).items():
                if isinstance(value, Path) and value in LIVE_INSTALLATION_ROOTS:
                    found.append((module, name, value))
    return found


@pytest.fixture(scope="session", autouse=True)
def _isolate_installation_roots(tmp_path_factory):
    """Moves every installation root of the cockpit into a temporary folder for the WHOLE run — in BOTH test trees.

    A test's own ``monkeypatch.setattr(<module>, "UAT_ROOT", ...)`` still wins; this only moves the DEFAULT away from
    the live installations. The functions read the roots at call time (``tests/test_no_test_reaches_a_live_installation
    .py`` keeps it so), so a default bound at import cannot slip past.
    """
    stand_in = tmp_path_factory.mktemp("installations")
    original = _modules_with_a_live_installation_root()
    for module, name, root in original:
        setattr(module, name, stand_in / root.name)
    yield stand_in
    for module, name, root in original:
        setattr(module, name, root)


#: Programs that open a connection to another machine.
_PROGRAMS_TO_ANOTHER_MACHINE = frozenset({"ssh", "scp", "sftp", "rsync"})


@pytest.fixture(autouse=True)
def reached_machines(monkeypatch):
    """Refuses every process that would reach another machine — Docker over ``ssh://`` or ssh itself — and fails the
    test that tried, even when its code swallowed the refusal.

    The suite's ``DOCKER_HOST=unix:///nonexistent`` keeps this machine's Docker away, but a deploy to a customer's
    machine sets its own ``DOCKER_HOST=ssh://<machine>`` (``remote_instance.docker_env``) and would pass. A test that
    means to see the refusal reads this list and empties it.
    """
    import os
    import shlex
    import subprocess

    tried: list[str] = []
    real_init = subprocess.Popen.__init__

    def refusing(self, args, *rest, **kwargs):
        env = kwargs.get("env") if kwargs.get("env") is not None else os.environ
        words = shlex.split(args) if isinstance(args, str) else [str(a) for a in args]
        program = Path(words[0]).name if words else ""
        docker_host = str(env.get("DOCKER_HOST", ""))
        if docker_host.startswith("ssh://") or program in _PROGRAMS_TO_ANOTHER_MACHINE:
            tried.append(f"{program} (DOCKER_HOST={docker_host or '—'})")
            raise RuntimeError(f"DEV-635: a test may not reach another machine — {tried[-1]}")
        return real_init(self, args, *rest, **kwargs)

    monkeypatch.setattr(subprocess.Popen, "__init__", refusing)
    yield tried
    assert not tried, f"DEV-635: the test tried to reach another machine: {tried}"


def keep_overrides_to_the_test(overrides: dict):
    """What a test puts into ``overrides`` (the app's ``dependency_overrides``) is gone after it; what was there before
    the test is there again. A generator: the test runs at its ``yield``."""
    before = dict(overrides)
    yield
    overrides.clear()
    overrides.update(before)


@pytest.fixture(autouse=True)
def _no_override_outlives_its_test():
    """No override of the app's dependencies outlives the test that set it (DEV-983).

    The ``client`` fixtures clear the overrides when they end, but a test that signs a user in without one did not:
    Skúšač's fixture ``wired`` signs the owner in through ``tests.test_uat_checks._world`` → ``_as`` and needs no
    client, so the signed-in user — a lambda over that test's database session — stayed for every later test of the
    same worker. 29.12.2026 three runs of the whole suite and CI failed each on another test with „This Connection is
    closed“, raised by that lambda. Kept here, at the root, so it holds around every test of both trees."""
    yield from keep_overrides_to_the_test(app.dependency_overrides)
