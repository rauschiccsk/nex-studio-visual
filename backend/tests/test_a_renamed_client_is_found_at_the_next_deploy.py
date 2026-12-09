"""DEV-688 — a service DEV-564 gave the installation's own name is the project's service at every next deploy: it is not
reported missing and it gets what the new version asks of it.

09.12.2026 NEX Finance 0.2.0 on UAT MÁGERSTAV: the deploy ended „ok“ and warned „Projekt má služby, ktoré NEX Studio
Visual do inštalácie nedoplnilo: worker — projekt ju mal už vo verzii 0.1.1 … „Postaviť nanovo“ postaví UAT celé z
projektu (dáta UAT sa zahodia).“ The worker was there as ``uat-mager-finance-worker``, ran 0.2.0 and loaded from NEX
DualBook. The check and the pairing of services looked for the name „worker“, which DEV-564 had replaced — so the
warning advised throwing the UAT data away for nothing, and a key a new version adds to the worker would never reach it.
Director: „Súhlasím, založ tikety a implementuj celý balík.“
"""

from __future__ import annotations

from pathlib import Path

import yaml

from backend.services import uat_provisioner as P
from backend.tests.test_every_reader_of_knowledge_is_on_the_machine_network import (  # noqa: F401 — fixtures
    SOURCE,
    WRITTEN,
    _git,
    released,
)

MISSING = "Projekt má služby, ktoré NEX Studio Visual do inštalácie nedoplnilo"


def _deploy(tmp_path: Path, version: str):
    return P.provision_uat(
        "nex-helpdesk",
        "icc",
        projects_root=tmp_path / "projects",
        uat_root=tmp_path / "uat",
        customer_slug="icc",
        app="helpdesk",
        full_project_slug="nex-helpdesk",
        version=version,
    )


def _release(project: Path, version: str, source: str) -> None:
    (project / "docker-compose.yml").write_text(source, encoding="utf-8")
    _git(project, "add", "-A")
    _git(project, "-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-q", "-m", f"release {version}")
    _git(project, "tag", f"v{version}")


def _missing_warnings(outcome) -> list[str]:
    return [w for w in outcome.warnings if w.startswith(MISSING)]


def test_the_next_deploy_finds_the_renamed_services_and_warns_of_nothing_missing(tmp_path, released) -> None:  # noqa: F811
    first = _deploy(tmp_path, "1.0.0")
    assert set(WRITTEN.values()) <= set(yaml.safe_load(first.compose_path.read_text(encoding="utf-8"))["services"])

    again = _deploy(tmp_path, "1.0.0")

    assert _missing_warnings(again) == []


def test_a_service_really_missing_is_still_said(tmp_path, released) -> None:  # noqa: F811
    compose_path = _deploy(tmp_path, "1.0.0").compose_path
    written = compose_path.read_text(encoding="utf-8")
    header = "".join(line for line in written.splitlines(keepends=True) if line.startswith("#"))
    compose = yaml.safe_load(written)
    del compose["services"][WRITTEN["mailer"]]
    compose_path.write_text(header + yaml.safe_dump(compose), encoding="utf-8")

    again = _deploy(tmp_path, "1.0.0")

    assert [w.split(" — ")[0] for w in _missing_warnings(again)] == [f"{MISSING}: mailer"]


def test_a_key_the_new_version_asks_of_the_renamed_worker_reaches_it(tmp_path, released) -> None:  # noqa: F811
    _deploy(tmp_path, "1.0.0")
    _release(released, "1.1.0", SOURCE.replace("      QUEUE: calls\n", "      QUEUE: calls\n      BATCH_SIZE: '50'\n"))

    bumped = _deploy(tmp_path, "1.1.0")

    worker = yaml.safe_load(bumped.compose_path.read_text(encoding="utf-8"))["services"][WRITTEN["worker"]]
    assert worker["environment"]["BATCH_SIZE"] == "50"
    assert _missing_warnings(bumped) == []


def test_the_pairs_know_the_name_the_project_gives_a_renamed_service() -> None:
    installation = {
        "name": "uat-icc-helpdesk",
        "services": {
            "backend": {"image": "uat-icc-helpdesk-backend:1.0.0"},
            "uat-icc-helpdesk-worker": {"image": "uat-icc-helpdesk-backend:1.0.0", "environment": {"QUEUE": "calls"}},
        },
    }
    source = {"services": {"backend": {"build": "./backend"}, "worker": {"environment": {"QUEUE": "c", "NEW": "1"}}}}

    assert ("worker", "uat-icc-helpdesk-worker") in P._service_pairs(
        source["services"], installation["services"], P.former_service_names(installation)
    )
    assert P._chybajuce_env(installation, source) == {"uat-icc-helpdesk-worker": ["NEW"]}


def test_only_a_key_of_the_installation_s_own_name_is_read_as_renamed() -> None:
    installation = {
        "name": "uat-icc-helpdesk",
        "services": {
            "uat-icc-helpdesk-worker": {},
            "worker-uat-icc-helpdesk": {},
            "uat-icc-helpdesk-": {},
            "redis": {},
        },
    }

    assert P.former_service_names(installation) == {"uat-icc-helpdesk-worker": "worker"}
    assert P.former_service_names({"services": {"uat-icc-helpdesk-worker": {}}}) == {}


def test_a_service_the_next_version_brings_comes_beside_the_renamed_ones(tmp_path, released) -> None:  # noqa: F811
    """The reviewer of DEV-688: the installation's renamed keys read as services of its own, so a new one stayed out."""
    _deploy(tmp_path, "1.0.0")
    brings = (
        SOURCE.replace("      QUEUE: calls\n", "      QUEUE: calls\n    depends_on: [data-owner]\n")
        + "  data-owner:\n    build: ./backend\n    command: ['chown', '-R', '1000', '/data']\n    restart: 'no'\n"
        + "  scheduler:\n    build: ./backend\n    command: ['python', '-m', 'app.scheduler']\n"
        + "    depends_on: [worker]\n"
    )
    _release(released, "1.1.0", brings)

    bumped = _deploy(tmp_path, "1.1.0")

    services = yaml.safe_load(bumped.compose_path.read_text(encoding="utf-8"))["services"]
    assert {"data-owner", "scheduler"} <= set(services)
    assert P._awaited(services["scheduler"]) == {
        WRITTEN["worker"]: P._awaited(services["scheduler"])[WRITTEN["worker"]]
    }
    assert "data-owner" in P._awaited(services[WRITTEN["worker"]])
    assert _missing_warnings(bumped) == []


def test_a_renamed_service_is_built_the_way_the_new_version_builds_it(tmp_path, released) -> None:  # noqa: F811
    """The reviewer of DEV-688: DEV-328 paired the build by image, role or name — none fits a renamed worker."""
    _deploy(tmp_path, "1.0.0")
    _release(
        released,
        "1.1.0",
        SOURCE.replace(
            "  worker:\n    build: ./backend\n",
            "  worker:\n    build:\n      context: ./backend\n      dockerfile: Dockerfile.worker\n",
        ),
    )

    bumped = _deploy(tmp_path, "1.1.0")

    worker = yaml.safe_load(bumped.compose_path.read_text(encoding="utf-8"))["services"][WRITTEN["worker"]]
    assert worker["build"]["dockerfile"] == "Dockerfile.worker"
