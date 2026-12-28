"""DEV-813 — what a new version dropped goes out of the installation, and a service it moved to other networks moves.

18.12.2026, Author Asistent 1.1.0: the version dropped ``egress`` (a proxy, built from ``infra/egress``) and
``claude-home-owner`` (a one-shot step), because the call to Claude went onto the app template, and moved ``worker``
from the closed network ``ai_internal`` — whose only way out was ``egress`` — to ``app``. A redeploy only raises the
version of what an installation has (ICCINT-133, DEV-328), so the deploy rehearsal of the UAT of customer tata tried to
build ``egress`` from a folder the project no longer has, and the build stopped as a fault of the cockpit. Had only the
two services gone, ``worker`` would have stayed in a closed network with no way out to Claude. Now the deploy carries
into an installation laid out as the cockpit writes it what the version changed in what it is made of, says so, and
removes the containers of the dropped services before ``up`` and their networks after it; everything else of the
installation stays. Director 18.12.2026: „súhlasím“ (twice — the fix, then its extent to the networks).
"""

from __future__ import annotations

import asyncio
import copy
import subprocess
from pathlib import Path

import pytest
import yaml

from backend.services import deploy as deploy_service
from backend.services import deploy_progress, instance_adoption, verified_build
from backend.services import orchestrator as O
from backend.services import uat_provisioner as P

#: The version the installation runs — a proxy on a closed network and a step that hands the Claude home to the app.
SOURCE_101 = """
services:
  db:
    image: postgres:16-alpine
    environment:
      POSTGRES_USER: app
      POSTGRES_PASSWORD: x
      POSTGRES_DB: app
    networks: [app, ai_internal]
  migrate:
    build:
      context: ./backend
    command: ["alembic", "upgrade", "head"]
    restart: "no"
    networks: [app]
    depends_on:
      db:
        condition: service_started
  claude-home-owner:
    build:
      context: ./backend
    user: "0:0"
    command: ["sh", "-c", "chown -R 1000:1000 /home/app/.claude"]
    restart: "no"
    network_mode: none
    volumes:
      - claude_home:/home/app/.claude
  backend:
    build:
      context: ./backend
    networks: [app]
    volumes:
      - claude_home:/home/app/.claude
    depends_on:
      migrate:
        condition: service_completed_successfully
      claude-home-owner:
        condition: service_completed_successfully
  worker:
    build:
      context: ./backend
    command: ["python", "-m", "app.worker"]
    networks: [ai_internal]
    volumes:
      - claude_home:/home/app/.claude
    depends_on:
      migrate:
        condition: service_completed_successfully
      egress:
        condition: service_started
      claude-home-owner:
        condition: service_completed_successfully
  frontend:
    build:
      context: ./frontend
    networks: [app]
  egress:
    build:
      context: ./infra/egress
    networks: [ai_internal, egress_out]
networks:
  app: {}
  ai_internal:
    internal: true
  egress_out: {}
volumes:
  claude_home: {}
"""
#: The version being deployed — no proxy, no step, the worker on the app's network.
SOURCE_110 = """
services:
  db:
    image: postgres:16-alpine
    environment:
      POSTGRES_USER: app
      POSTGRES_PASSWORD: x
      POSTGRES_DB: app
    networks: [app]
  migrate:
    build:
      context: ./backend
    command: ["alembic", "upgrade", "head"]
    restart: "no"
    networks: [app]
    depends_on:
      db:
        condition: service_started
  backend:
    build:
      context: ./backend
    networks: [app]
    depends_on:
      migrate:
        condition: service_completed_successfully
  worker:
    build:
      context: ./backend
    command: ["python", "-m", "app.worker"]
    networks: [app]
    depends_on:
      migrate:
        condition: service_completed_successfully
  frontend:
    build:
      context: ./frontend
    networks: [app]
networks:
  app: {}
"""
EXAMPLE = "SECRET_KEY=change-me\n"
DROPPED = ("claude-home-owner", "egress")


def _git(project: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(project), *args], capture_output=True, check=True)


def _project(tmp_path: Path, monkeypatch) -> Path:
    """The project with its release 1.0.1 tagged in git, its working tree at 1.0.1 as installed."""
    monkeypatch.setattr(P, "_docker_image_exists", lambda image: True)
    project = tmp_path / "projects" / "author-asistent"
    project.mkdir(parents=True)
    (project / ".env.example").write_text(EXAMPLE, encoding="utf-8")
    (project / "docker-compose.yml").write_text(SOURCE_101, encoding="utf-8")
    _git(project.parent, "init", "-q", "-b", "main", str(project))
    _git(project, "add", "-A")
    _git(project, "-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-q", "-m", "release 1.0.1")
    _git(project, "tag", "v1.0.1")
    return project


def _deploy(tmp_path: Path, version: str, uat: str = "uat"):
    return P.provision_uat(
        "author-asistent",
        "tata",
        projects_root=tmp_path / "projects",
        uat_root=tmp_path / uat,
        customer_slug="tata",
        app="author-asistent",
        full_project_slug="author-asistent",
        version=version,
    )


def _compose(result) -> dict:
    return yaml.safe_load(result.compose_path.read_text(encoding="utf-8"))


def _write(result, compose: dict) -> None:
    """The installation's compose replaced by *compose*, its header (the cockpit's marker) kept."""
    text = result.compose_path.read_text(encoding="utf-8")
    header = "".join(line for line in text.splitlines(keepends=True) if line.startswith("#"))
    result.compose_path.write_text(header + yaml.safe_dump(compose, sort_keys=False), encoding="utf-8")


def test_what_the_version_dropped_goes_out_and_the_worker_moves_to_the_apps_network(tmp_path, monkeypatch):
    project = _project(tmp_path, monkeypatch)
    first = _deploy(tmp_path, "1.0.1")
    (project / "docker-compose.yml").write_text(SOURCE_110, encoding="utf-8")
    fresh = _compose(_deploy(tmp_path, "1.1.0", uat="fresh"))

    again = _deploy(tmp_path, "1.1.0")
    compose = _compose(again)
    services = compose["services"]

    assert set(services) == set(fresh["services"]), "the installation is made of what a new one would be"
    for name in ("db", "backend", "worker"):
        assert P._networks_of(services[name]) == P._networks_of(fresh["services"][name]), name
        assert set(P._awaited(services[name])) == set(P._awaited(fresh["services"][name])), name
    assert set(compose["networks"]) == set(fresh["networks"])
    project_name = _compose(first)["name"]
    assert again.dropped == P.Dropped(
        services=DROPPED, networks=(f"{project_name}_ai_internal", f"{project_name}_egress_out")
    )
    said = [w for w in again.warnings if any(name in w for name in ("egress", "ai_internal"))]
    assert said == [
        "Nová verzia zrušila služby claude-home-owner, egress — NEX Studio Visual ich z inštalácie odstránilo, aj "
        "čakanie služieb backend, worker na ne; ich dáta (úložiská) ostávajú.",
        "Nová verzia presunula služby do iných sietí — inštalácia to prevzala: db odpojená od siete ai_internal; "
        "worker zo siete ai_internal do siete app.",
        "Siete ai_internal, egress_out nová verzia zrušila — z inštalácie sú preč.",
    ], "said once each, and not taken for what only CI runs (DEV-295)"


def test_nothing_else_of_the_installation_changes(tmp_path, monkeypatch):
    """Its volumes stay — the data of a dropped service are the customer's. The mounts of the Claude home the version
    took out of ``backend`` and ``worker`` go out of them (DEV-952, Director 28.12.2026: „Súhlasím“); the volume
    stays."""
    project = _project(tmp_path, monkeypatch)
    _deploy(tmp_path, "1.0.1", uat="only-the-version")
    only_the_version = _compose(_deploy(tmp_path, "1.1.0", uat="only-the-version"))
    _deploy(tmp_path, "1.0.1")
    (project / "docker-compose.yml").write_text(SOURCE_110, encoding="utf-8")

    changed = _compose(_deploy(tmp_path, "1.1.0"))

    expected = copy.deepcopy(only_the_version)
    for name in DROPPED:
        del expected["services"][name]
    del expected["services"]["backend"]["depends_on"]["claude-home-owner"]
    for name in ("egress", "claude-home-owner"):
        del expected["services"]["worker"]["depends_on"][name]
    expected["services"]["db"]["networks"] = ["app"]
    expected["services"]["worker"]["networks"] = ["app"]
    del expected["networks"]["ai_internal"], expected["networks"]["egress_out"]
    for name in ("backend", "worker"):  # DEV-952: SOURCE_110 mounts no Claude home there
        del expected["services"][name]["volumes"]
    assert changed == expected
    assert "claude_home" in changed["volumes"]


def test_without_the_version_the_installation_runs_nothing_goes_out_and_it_is_said(tmp_path, monkeypatch):
    project = _project(tmp_path, monkeypatch)
    _deploy(tmp_path, "1.0.1")
    subprocess.run(["rm", "-rf", str(project / ".git")], check=True)
    (project / "docker-compose.yml").write_text(SOURCE_110, encoding="utf-8")

    again = _deploy(tmp_path, "1.1.0")

    assert set(DROPPED) <= set(_compose(again)["services"])
    assert [w for w in again.warnings if "egress" in w] == [
        "Inštalácia má služby claude-home-owner, egress, ktoré NEX Studio Visual do novej inštalácie tohto projektu "
        "nezapisuje. Či ich zrušila nová verzia, nevie povedať (inštalácia nehlási svoju verziu alebo projekt nemá jej "
        "značku v gite), preto ostávajú."
    ]
    assert again.dropped == P.Dropped()


def test_an_installation_with_its_own_service_names_keeps_what_it_has(tmp_path, monkeypatch):
    project = _project(tmp_path, monkeypatch)
    first = _deploy(tmp_path, "1.0.1")
    own = _compose(first)
    own["services"]["redis"] = {"image": "redis:7-alpine", "networks": ["app"]}  # a hand-written one of its own
    _write(first, own)
    (project / "docker-compose.yml").write_text(SOURCE_110, encoding="utf-8")

    again = _deploy(tmp_path, "1.1.0")
    services = _compose(again)["services"]

    assert set(DROPPED) <= set(services)
    assert P._networks_of(services["worker"]) == {"ai_internal"}
    assert [w for w in again.warnings if "egress" in w] == [
        "Nová verzia zrušila služby claude-home-owner, egress a presunula služby db, worker do iných sietí a zrušila "
        "siete ai_internal, egress_out a zmenila nastavenie služieb backend, worker, no inštalácia má služby, ktoré "
        "NEX Studio Visual do novej inštalácie nezapisuje (redis), preto NEX Studio Visual inštaláciu v tomto "
        "nezmenilo. „Postaviť nanovo“ postaví UAT celé z projektu (dáta UAT sa zahodia)."
    ]
    assert again.dropped == P.Dropped()


def test_a_service_named_by_another_beyond_waiting_keeps_the_installation_as_it_is():
    """A service that takes the volumes of a dropped one would not start without it — nothing goes out, and why."""
    then = yaml.safe_load(SOURCE_101)
    source = yaml.safe_load(SOURCE_110)
    installation = copy.deepcopy(then)
    installation["services"]["backend"]["volumes_from"] = ["claude-home-owner:ro"]
    before = copy.deepcopy(installation)

    changes = P.version_changes_into_installation(installation, then, source, copy.deepcopy(source), keep=set())

    assert installation == before
    assert changes.dropped == P.Dropped()
    assert changes.refused == "služby inštalácie sa na ne odvolávajú inak než čakaním: backend (claude-home-owner)"


def test_a_network_the_installation_shares_is_never_left():
    """The cockpit's routing network (and an external one) is the installation's tie to the others on the machine."""
    then = {
        "services": {"backend": {"networks": ["app", "proxy"]}, "frontend": {"networks": ["app"]}},
        "networks": {"app": {}, "proxy": {}},
    }
    source = {
        "services": {"backend": {"networks": ["app"]}, "frontend": {"networks": ["app"]}},
        "networks": {"app": {}},
    }
    installation = {
        "name": "uat-tata-author-asistent",
        "services": {"backend": {"networks": ["app", "proxy", "nex-proxy-net"]}, "frontend": {"networks": ["app"]}},
        "networks": {"app": {}, "proxy": {"external": True}, "nex-proxy-net": {"external": True}},
    }

    changes = P.version_changes_into_installation(
        installation, then, source, source, keep=P._shared_networks(installation, "nex-proxy-net")
    )

    assert changes == P.VersionChanges()
    assert installation["services"]["backend"]["networks"] == ["app", "proxy", "nex-proxy-net"]
    assert set(installation["networks"]) == {"app", "proxy", "nex-proxy-net"}


def test_a_joined_network_keeps_the_settings_the_service_has_on_it_and_gets_those_the_render_gives():
    then = {"services": {"worker": {"networks": ["closed"]}}, "networks": {"closed": {"internal": True}}}
    source = {"services": {"worker": {"networks": ["app", "jobs"]}}, "networks": {"app": {}, "jobs": {}}}
    render = {
        "services": {"worker": {"networks": {"app": None, "jobs": {"aliases": ["queue"]}}}},
        "networks": {"app": {}, "jobs": {"driver": "bridge"}},
    }
    installation = {
        "name": "p",
        "services": {"worker": {"networks": {"closed": None, "app": {"aliases": ["own"]}}}},
        "networks": {"closed": {"internal": True}, "app": {}},
    }

    changes = P.version_changes_into_installation(installation, then, source, render, keep=set())

    assert installation["services"]["worker"]["networks"] == {
        "app": {"aliases": ["own"]},
        "jobs": {"aliases": ["queue"]},
    }
    assert installation["networks"] == {"app": {}, "jobs": {"driver": "bridge"}}
    assert changes.dropped == P.Dropped(networks=("p_closed",))


def test_the_containers_of_the_dropped_services_go_before_up_and_no_other_stray_one():
    compose = {"services": {"backend": {}, "worker": {}}}
    running = [("p-backend", "backend"), ("p-egress", "egress"), ("p-test-db", "test-db")]
    running.append(("p-owner", "claude-home-owner"))

    assert P.predecessors(compose, running, DROPPED) == ["p-egress", "p-owner"]
    assert P.predecessors(compose, running) == [], "without this deploy's word, a stray container stays (DEV-564)"


def _docker(monkeypatch, listed: str = "") -> list[list[str]]:
    calls: list[list[str]] = []

    async def fake(cmd, env, deadline, limit):
        calls.append(cmd)
        return (listed if cmd[1] == "ps" else ""), ""

    monkeypatch.setattr(O, "_docker_output", fake)
    return calls


def test_the_deploy_removes_the_dropped_services_containers_before_up(tmp_path, monkeypatch):
    compose = tmp_path / "docker-compose.yml"
    compose.write_text(yaml.safe_dump({"name": "p", "services": {"backend": {}}}), encoding="utf-8")
    calls = _docker(monkeypatch, listed="p-backend\tbackend\np-egress\tegress\np-test-db\ttest-db\n")

    done = asyncio.run(O.remove_predecessors(compose, {}, 10**9, 1, ("egress",)))

    assert done == (True, "")
    assert calls[-1] == ["docker", "rm", "-f", "-v", "p-egress"]


def test_the_deploy_removes_the_dropped_networks_after_up_and_only_those(monkeypatch):
    calls = _docker(monkeypatch)

    asyncio.run(O.remove_dropped_networks(("p_ai_internal", "p_egress_out"), {}, 10**9, 1))
    asyncio.run(O.remove_dropped_networks((), {}, 10**9, 1))

    assert calls == [["docker", "network", "rm", "p_ai_internal", "p_egress_out"]]


@pytest.mark.asyncio
async def test_the_deploy_takes_the_containers_out_before_up_and_the_networks_after(monkeypatch, tmp_path):
    compose = tmp_path / "docker-compose.yml"
    compose.write_text("services:\n  backend:\n    build: ./backend\n", encoding="utf-8")
    order: list[tuple] = []

    async def _step(cmd, env, deadline, step_limit):
        if "up" in cmd:
            order.append(("up",))
        return True, ""

    async def _containers(compose_path, env, deadline, limit, dropped=()):
        order.append(("containers", dropped))
        return True, ""

    async def _networks(networks, env, deadline, limit):
        order.append(("networks", networks))

    async def _migrate(*_a, **_k):
        return False, "stop here"

    async def _no_provenance(*_a, **_k):
        return {}

    monkeypatch.setattr(O, "_deploy_compose_step", _step)
    monkeypatch.setattr(O, "remove_predecessors", _containers)
    monkeypatch.setattr(O, "remove_dropped_networks", _networks)
    monkeypatch.setattr(O, "_run_post_up_migration", _migrate)
    monkeypatch.setattr(O, "_build_provenance_env", _no_provenance)
    monkeypatch.setattr(O, "_uat_compose_path", lambda *a, **k: compose)
    monkeypatch.setattr(O.instance_data_dirs, "prepare", lambda *a, **k: ([], ""))
    monkeypatch.setattr(O.instance_data_dirs, "align_owners", lambda *a, **k: ([], ""))
    monkeypatch.setattr(verified_build, "prepare", lambda compose, commit=None: verified_build.Preparation(None))
    deploy_progress.zacni(compose.parent)

    await O._run_uat_deploy(
        "author-asistent",
        "tata",
        environment="uat",
        customer_slug="tata",
        app="author-asistent",
        dropped=P.Dropped(services=DROPPED, networks=("p_ai_internal",)),
    )

    assert order == [("containers", DROPPED), ("up",), ("networks", ("p_ai_internal",))]


class _Provisioned:
    """What the render wrote — and what it took out of the installation."""

    def __init__(self, tmp_path: Path):
        self.fe_service = "frontend"
        self.warnings: list[str] = []
        self.compose_path = tmp_path / "docker-compose.yml"
        self.compose_path.write_text("services: {}\n", encoding="utf-8")
        self.uat_dir = tmp_path
        self.previous_remote_files: dict = {}
        self.dropped = P.Dropped(services=DROPPED, networks=("p_ai_internal",))


@pytest.mark.asyncio
@pytest.mark.parametrize("uat_slug", ["tata", "tata-prod"])
async def test_the_deploy_runner_hands_what_the_render_took_out_to_the_deploy(uat_slug, tmp_path, monkeypatch):
    handed: list = []

    async def _deploy(*_a, **k):
        handed.append(k.get("dropped"))
        return O.InstanceDeployResult(True, "OK", new_version_started=True)

    async def _health(*_a, **_k):
        return None

    monkeypatch.setattr(P, "provision_uat", lambda *a, **k: _Provisioned(tmp_path))
    monkeypatch.setattr(P, "derive_uat_slug", lambda slug: "author-asistent")
    monkeypatch.setattr(P, "assert_no_installation_here", lambda *a, **k: None)
    monkeypatch.setattr(instance_adoption, "set_aside_hand_authored", lambda *a, **k: [])
    monkeypatch.setattr(O, "instance_health", _health)
    monkeypatch.setattr(O, "_run_prod_deploy", _deploy)
    monkeypatch.setattr(O, "_run_uat_deploy", _deploy)

    await deploy_service._default_deploy_runner(
        project_slug="author-asistent", uat_slug=uat_slug, version_number="1.1.0", force_fresh=False
    )

    assert handed == [P.Dropped(services=DROPPED, networks=("p_ai_internal",))]
