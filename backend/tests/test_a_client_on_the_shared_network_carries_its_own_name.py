"""DEV-564 — a service the cockpit puts on the machine's shared network as a client carries there a name of its
installation only; the deploy removes the container it ran as before.

30.11.2026 on MAGER (MSG-334, Máger Dedo): the worker of NEX HelpDesk ICC reads NEX Knowledge, so DEV-506 put it on
``nex-ts-net``, and compose gave it its name „worker“ there — beside the „worker“ of NEX Knowledge ICC and of Orthodox
Hermenia SK, whose backends and frontends are on that network too. The hlásič raised it daily since 24.11. Director:
„Súhlasím“.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import yaml

from backend.services import orchestrator
from backend.services import uat_provisioner as P
from backend.tests.test_every_reader_of_knowledge_is_on_the_machine_network import (  # noqa: F401 — fixtures
    NET,
    WRITTEN,
    _as_written_before,
    _deploy,
    _render,
    project,
    released,
)

SHARED = "nex-ts-net"

INSTALLATION = {
    "name": "icc-helpdesk",
    "networks": {"hd-net": {"driver": "bridge"}, "proxy": {"external": True, "name": SHARED}},
    "services": {
        "db": {"image": "postgres:16-alpine", "container_name": "icc-helpdesk-db", "networks": ["hd-net"]},
        "backend": {
            "image": "icc-helpdesk-backend:1.0.0",
            "container_name": "icc-helpdesk-backend",
            "networks": ["hd-net", "proxy"],
            "labels": ["traefik.enable=true"],
            "depends_on": {"db": {"condition": "service_healthy"}},
        },
        "worker": {
            "image": "icc-helpdesk-backend:1.0.0",
            "container_name": "icc-helpdesk-worker",
            "networks": ["hd-net", "proxy"],
        },
        "watcher": {
            "image": "icc-helpdesk-backend:1.0.0",
            "depends_on": ["worker"],
            "links": ["worker", "backend"],
            "volumes_from": ["worker:ro"],
            "networks": ["hd-net"],
        },
    },
}


def _names_on(svc: dict, network: str) -> list[str]:
    """The names a service answers to on *network* as compose gives them: its key and its aliases there."""
    return sorted({*((svc["networks"].get(network) or {}).get("aliases") or [])})


# ── 1. the client gets its own name on the shared network ────────────────────────────────────


def test_a_client_on_the_shared_network_is_keyed_by_its_container_and_answers_to_its_name_only_at_home() -> None:
    written, renamed = P.own_names_on_the_shared_network(INSTALLATION)

    services = written["services"]
    assert renamed == ["worker"]
    assert list(services) == ["db", "backend", "icc-helpdesk-worker", "watcher"]
    worker = services["icc-helpdesk-worker"]
    assert worker["container_name"] == "icc-helpdesk-worker"
    assert _names_on(worker, "hd-net") == ["worker"]
    assert _names_on(worker, "proxy") == []


def test_what_the_others_say_of_it_follows_and_a_link_keeps_the_callers_name() -> None:
    watcher = P.own_names_on_the_shared_network(INSTALLATION)[0]["services"]["watcher"]

    assert watcher["depends_on"] == ["icc-helpdesk-worker"]
    assert watcher["links"] == ["icc-helpdesk-worker:worker", "backend"]
    assert watcher["volumes_from"] == ["icc-helpdesk-worker:ro"]


def test_a_routed_service_and_one_off_the_shared_network_keep_their_names() -> None:
    services = P.own_names_on_the_shared_network(INSTALLATION)[0]["services"]

    assert services["backend"]["networks"] == ["hd-net", "proxy"]
    assert services["db"]["networks"] == ["hd-net"]


def test_a_second_pass_changes_nothing() -> None:
    once, _ = P.own_names_on_the_shared_network(INSTALLATION)
    twice, renamed = P.own_names_on_the_shared_network(once)

    assert (twice, renamed) == (once, [])


def test_without_a_container_name_it_gets_the_installation_s_one() -> None:
    plain = yaml.safe_load(yaml.safe_dump(INSTALLATION))
    del plain["services"]["worker"]["container_name"]

    services = P.own_names_on_the_shared_network(plain)[0]["services"]

    assert services["icc-helpdesk-worker"]["container_name"] == "icc-helpdesk-worker"


def test_the_written_compose_of_a_helpdesk_has_no_worker_on_the_machine_network(project) -> None:  # noqa: F811
    """The way every deploy writes it (render_uat_compose): the readers of DEV-506 under their own names."""
    services = yaml.safe_load(P.render_uat_compose(_render(project)))["services"]

    assert "worker" not in services and "mailer" not in services
    for former, own in WRITTEN.items():
        assert _names_on(services[own], "default") == [former]
        assert _names_on(services[own], NET) == []


def test_a_redeploy_says_it_once(tmp_path, released) -> None:  # noqa: F811
    compose_path = _deploy(tmp_path).compose_path
    written = compose_path.read_text(encoding="utf-8")
    header = "".join(line for line in written.splitlines(keepends=True) if line.startswith("#"))
    compose_path.write_text(header + yaml.safe_dump(_as_written_before(yaml.safe_load(written))), encoding="utf-8")

    first = _deploy(tmp_path)
    again = _deploy(tmp_path)

    assert P.OWN_NAMES_GIVEN.format(services="mailer, worker") in first.warnings
    assert not [w for w in again.warnings if "vlastné meno" in w]


# ── 2. the container it ran as before goes at the deploy ────────────────────────────────────

NEW = P.own_names_on_the_shared_network(INSTALLATION)[0]


def test_the_deploy_removes_the_container_that_ran_it_under_its_former_name() -> None:
    running = [("icc-helpdesk-worker", "worker"), ("icc-helpdesk-backend", "backend"), ("icc-helpdesk-db", "db")]

    assert P.predecessors(NEW, running) == ["icc-helpdesk-worker"]


def test_without_a_container_name_before_it_is_found_by_the_name_it_keeps() -> None:
    assert P.predecessors(NEW, [("icc-helpdesk-worker-1", "worker")]) == ["icc-helpdesk-worker-1"]


def test_a_return_to_the_previous_version_removes_the_renamed_one() -> None:
    assert P.predecessors(INSTALLATION, [("icc-helpdesk-worker", "icc-helpdesk-worker")]) == ["icc-helpdesk-worker"]


def test_a_service_a_version_dropped_and_its_own_containers_stay() -> None:
    running = [("icc-helpdesk-redis", "redis"), ("icc-helpdesk-worker", "icc-helpdesk-worker")]

    assert P.predecessors(NEW, running) == []


class _Docker:
    """``docker`` as the deploy calls it: what ``ps`` prints, every command recorded."""

    def __init__(self, listed: str, ps_fails: bool = False) -> None:
        self.listed, self.ps_fails, self.calls = listed, ps_fails, []

    async def __call__(self, *cmd, **_kw):
        self.calls.append(list(cmd))
        failed = self.ps_fails and cmd[1] == "ps"
        listed = self.listed.encode() if cmd[1] == "ps" else b""
        docker = self

        class _Proc:
            returncode = 1 if failed else 0

            async def communicate(self):
                return (b"", b"Cannot connect") if failed else (listed, b"")

            def kill(self):
                docker.calls.append(["kill"])

        return _Proc()


def _run(compose: Path, docker: _Docker, monkeypatch) -> tuple[bool, str]:
    monkeypatch.setattr(orchestrator.asyncio, "create_subprocess_exec", docker)

    async def go():
        return await orchestrator.remove_predecessors(compose, {}, asyncio.get_running_loop().time() + 30, 30)

    return asyncio.run(go())


def test_before_up_it_removes_the_predecessor_of_this_installation_only(tmp_path, monkeypatch) -> None:
    compose = tmp_path / "docker-compose.yml"
    compose.write_text(yaml.safe_dump(NEW), encoding="utf-8")
    docker = _Docker("icc-helpdesk-worker\tworker\nicc-helpdesk-backend\tbackend\n")

    assert _run(compose, docker, monkeypatch) == (True, "")
    assert docker.calls[0][:5] == ["docker", "ps", "-a", "--filter", "label=com.docker.compose.project=icc-helpdesk"]
    assert docker.calls[1:] == [["docker", "rm", "-f", "-v", "icc-helpdesk-worker"]]


def test_with_nothing_in_the_way_nothing_is_removed(tmp_path, monkeypatch) -> None:
    compose = tmp_path / "docker-compose.yml"
    compose.write_text(yaml.safe_dump(NEW), encoding="utf-8")
    docker = _Docker("icc-helpdesk-worker\ticc-helpdesk-worker\n")

    assert _run(compose, docker, monkeypatch) == (True, "")
    assert [call[1] for call in docker.calls] == ["ps"]


def test_when_the_containers_cannot_be_listed_the_deploy_says_so_and_does_not_start(tmp_path, monkeypatch) -> None:
    compose = tmp_path / "docker-compose.yml"
    compose.write_text(yaml.safe_dump(NEW), encoding="utf-8")

    done, why = _run(compose, _Docker("", ps_fails=True), monkeypatch)

    assert (done, why) == (False, "kontajnery inštalácie sa nedali vypísať (exit 1: Cannot connect)")


# ── 3. the return to the previous version clears the way the same way ──────────────────────────


def test_a_return_removes_the_renamed_container_before_it_starts_the_previous_version(tmp_path, monkeypatch) -> None:
    from backend.tests.test_a_failed_prod_deploy_goes_back_to_the_previous_version import (
        _Machine,
        _Provisioned,
        _return,
    )

    machine = _Machine(monkeypatch)

    async def _predecessors(compose, env, deadline, limit):
        machine.compose_cmds.append((["predecessors", str(compose)], env))
        return True, ""

    monkeypatch.setattr(orchestrator, "remove_predecessors", _predecessors)
    provisioned = _Provisioned(tmp_path)

    returned, _sentence = _return(provisioned)

    assert returned is True
    assert [cmd[0] if cmd[0] == "predecessors" else cmd[4] for cmd, _env in machine.compose_cmds] == [
        "predecessors",
        "up",
    ]
    assert machine.compose_cmds[0][0][1] == str(provisioned.compose_path)


def test_a_return_that_cannot_clear_the_way_does_not_start_and_says_why(tmp_path, monkeypatch) -> None:
    from backend.tests.test_a_failed_prod_deploy_goes_back_to_the_previous_version import (
        _Machine,
        _Provisioned,
        _return,
    )

    machine = _Machine(monkeypatch)

    async def _blocked(*_a, **_k):
        return False, "kontajnery inštalácie sa nedali vypísať (exit 1: Cannot connect)"

    monkeypatch.setattr(orchestrator, "remove_predecessors", _blocked)

    returned, sentence = _return(_Provisioned(tmp_path))

    assert returned is True
    assert machine.compose_cmds == []
    assert sentence == (
        "Predpis predošlej verzie 1.4.2 je späť, ale nespustila sa: kontajnery inštalácie sa nedali vypísať "
        "(exit 1: Cannot connect) — inštalácia nebeží."
    )
