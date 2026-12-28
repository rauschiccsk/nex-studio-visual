"""DEV-952 — what a new version changed in a service the installation keeps goes into the installation.

25.12.2026, NEX Archive 0.2.1: its one-shot step ``prepare-storage`` got a new command (a script that hands the empty
archive folder to the app, DEV-904), two variables (``ARCHIVE_UID``, ``ARCHIVE_GID``) and the archive folder mounted at
``/archive``. A redeploy only raised the version of what the installation had (ICCINT-133), so the UAT of ICC ran the
step in the 0.2.1 image with the 0.2.0 command and without the folder: the folder stayed root's and nothing could be
archived (DEV-951). Now the deploy takes, item by item, what the version itself added, changed or removed in such a
service — how it starts (``command``, ``entrypoint``), its variables by name, its mounts by their path in the container
— as the cockpit writes it into a new installation; every other item of the installation stays. Director 28.12.2026:
„súhlasím“ (the ticket), „Súhlasím“ (its extent to the variables and mounts).
"""

from __future__ import annotations

import copy
import subprocess
from pathlib import Path

import yaml

from backend.services import uat_provisioner as P

#: The version the installation runs — the step only hands over the incoming folder.
SOURCE_020 = """
services:
  db:
    image: postgres:16-alpine
    environment:
      POSTGRES_USER: app
      POSTGRES_PASSWORD: x
      POSTGRES_DB: app
    volumes:
      - db-data:/var/lib/postgresql/data
  prepare-storage:
    build:
      context: ./backend
    user: "0:0"
    command: ["chown", "${ARCHIVE_UID:-1000}:${ARCHIVE_GID:-1000}", "/data/incoming"]
    restart: "no"
    volumes:
      - incoming:/data/incoming
  backend:
    build:
      context: ./backend
    environment:
      TZ: Europe/Bratislava
      ARCHIVE_HOST_DIR: ${ARCHIVE_HOST_DIR:-}
    volumes:
      - incoming:/data/incoming
      - ${ARCHIVE_HOST_DIR:-archive-unprepared}:/archive
    depends_on:
      db:
        condition: service_started
      prepare-storage:
        condition: service_completed_successfully
  frontend:
    build:
      context: ./frontend
volumes:
  db-data: {}
  incoming: {}
  archive-unprepared: {}
"""
#: The version being deployed — the step runs a script, knows whose the folders are and has the archive folder.
SOURCE_021 = SOURCE_020.replace(
    """    command: ["chown", "${ARCHIVE_UID:-1000}:${ARCHIVE_GID:-1000}", "/data/incoming"]
    restart: "no"
    volumes:
      - incoming:/data/incoming
""",
    """    command: ["sh", "/app/scripts/prepare_storage.sh"]
    environment:
      ARCHIVE_UID: ${ARCHIVE_UID:-1000}
      ARCHIVE_GID: ${ARCHIVE_GID:-1000}
    restart: "no"
    volumes:
      - incoming:/data/incoming
      - ${ARCHIVE_HOST_DIR:-archive-unprepared}:/archive
""",
)
EXAMPLE = "SECRET_KEY=change-me\nARCHIVE_HOST_DIR=\n"
#: The two variables are new — the deploy adds them before (ICCINT-104) and says so there; said once each.
SAID = (
    "Nová verzia zmenila nastavenie služieb — inštalácia ho prevzala: prepare-storage (spúšťací príkaz; "
    "pripojenie /archive)."
)


def _git(project: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(project), *args], capture_output=True, check=True)


def _project(tmp_path: Path, monkeypatch) -> Path:
    """The project with its release 0.2.0 tagged in git, its working tree at 0.2.0 as installed."""
    monkeypatch.setattr(P, "_docker_image_exists", lambda image: True)
    project = tmp_path / "projects" / "nex-archive"
    project.mkdir(parents=True)
    (project / ".env.example").write_text(EXAMPLE, encoding="utf-8")
    (project / "docker-compose.yml").write_text(SOURCE_020, encoding="utf-8")
    _git(project.parent, "init", "-q", "-b", "main", str(project))
    _git(project, "add", "-A")
    _git(project, "-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-q", "-m", "release 0.2.0")
    _git(project, "tag", "v0.2.0")
    return project


def _deploy(tmp_path: Path, version: str, uat: str = "uat"):
    return P.provision_uat(
        "nex-archive",
        "icc",
        projects_root=tmp_path / "projects",
        uat_root=tmp_path / uat,
        customer_slug="icc",
        app="nex-archive",
        full_project_slug="nex-archive",
        version=version,
    )


def _compose(result) -> dict:
    return yaml.safe_load(result.compose_path.read_text(encoding="utf-8"))


def _write(result, compose: dict) -> None:
    """The installation's compose replaced by *compose*, its header (the cockpit's marker) kept."""
    text = result.compose_path.read_text(encoding="utf-8")
    header = "".join(line for line in text.splitlines(keepends=True) if line.startswith("#"))
    result.compose_path.write_text(header + yaml.safe_dump(compose, sort_keys=False), encoding="utf-8")


def _said(result) -> list[str]:
    return [w for w in result.warnings if "nastavenie služieb" in w]


def test_the_step_the_version_changed_starts_as_a_new_installation_would(tmp_path, monkeypatch):
    project = _project(tmp_path, monkeypatch)
    _deploy(tmp_path, "0.2.0")
    (project / "docker-compose.yml").write_text(SOURCE_021, encoding="utf-8")
    fresh = _compose(_deploy(tmp_path, "0.2.1", uat="fresh"))["services"]["prepare-storage"]

    again = _deploy(tmp_path, "0.2.1")
    step = _compose(again)["services"]["prepare-storage"]

    assert step["command"] == fresh["command"] == ["sh", "/app/scripts/prepare_storage.sh"]
    assert step["environment"] == fresh["environment"]
    assert set(step["environment"]) == {"ARCHIVE_UID", "ARCHIVE_GID"}
    assert step["volumes"] == fresh["volumes"]
    assert [P._mount_key(entry) for entry in step["volumes"]] == ["/data/incoming", "/archive"]
    assert _said(again) == [SAID], "said once, by names only"
    assert [w for w in again.warnings if "ARCHIVE_UID" in w] == [
        "Nová verzia potrebuje premenné, ktoré inštalácia nemala — doplnené: prepare-storage: ARCHIVE_GID, ARCHIVE_UID"
    ]
    assert again.dropped == P.Dropped()


def test_nothing_else_of_the_installation_changes(tmp_path, monkeypatch):
    """What the version did not change keeps what the installation has — a value set in it by hand too."""
    project = _project(tmp_path, monkeypatch)
    _deploy(tmp_path, "0.2.0", uat="only-the-version")
    only_the_version = _compose(_deploy(tmp_path, "0.2.1", uat="only-the-version"))
    first = _deploy(tmp_path, "0.2.0")
    own = _compose(first)
    own["services"]["backend"]["environment"]["TZ"] = "Europe/Prague"
    _write(first, own)
    (project / "docker-compose.yml").write_text(SOURCE_021, encoding="utf-8")
    fresh = _compose(_deploy(tmp_path, "0.2.1", uat="fresh"))

    changed = _compose(_deploy(tmp_path, "0.2.1"))

    expected = copy.deepcopy(only_the_version)
    expected["services"]["backend"]["environment"]["TZ"] = "Europe/Prague"
    for key in ("command", "environment", "volumes"):
        expected["services"]["prepare-storage"][key] = fresh["services"]["prepare-storage"][key]
    assert changed == expected


def test_an_installation_with_its_own_service_names_keeps_what_it_has(tmp_path, monkeypatch):
    project = _project(tmp_path, monkeypatch)
    first = _deploy(tmp_path, "0.2.0")
    own = _compose(first)
    own["services"]["redis"] = {"image": "redis:7-alpine"}  # a hand-written one of its own
    _write(first, own)
    (project / "docker-compose.yml").write_text(SOURCE_021, encoding="utf-8")

    again = _deploy(tmp_path, "0.2.1")
    step = _compose(again)["services"]["prepare-storage"]

    assert step["command"] == ["chown", "${ARCHIVE_UID:-1000}:${ARCHIVE_GID:-1000}", "/data/incoming"]
    assert [P._mount_key(entry) for entry in step["volumes"]] == ["/data/incoming"]
    assert _said(again) == [
        "Nová verzia zmenila nastavenie služieb prepare-storage, no inštalácia má služby, ktoré NEX Studio Visual do "
        "novej inštalácie nezapisuje (redis), preto NEX Studio Visual inštaláciu v tomto nezmenilo. „Postaviť nanovo“ "
        "postaví UAT celé z projektu (dáta UAT sa zahodia)."
    ]


def _installation(services: dict, **top) -> dict:
    return {"name": "uat-icc-nex-archive", "services": services, **top}


def test_a_variable_goes_in_as_rendered_out_when_dropped_and_one_left_alone_keeps_the_installations_value():
    then = {"services": {"backend": {"environment": {"A": "1", "B": "2", "C": "3"}}}}
    source = {"services": {"backend": {"environment": {"A": "1", "B": "20", "D": "${D:-4}"}}}}
    render = {"services": {"backend": {"environment": ["A=1", "B=rendered", "D=${D:-4}"]}}}
    installation = _installation({"backend": {"environment": {"A": "own", "B": "2", "C": "3", "E": "own"}}})

    changes = P.version_changes_into_installation(installation, then, source, render, keep=set())

    assert installation["services"]["backend"]["environment"] == {
        "A": "own",
        "E": "own",
        "B": "rendered",
        "D": "${D:-4}",
    }
    assert changes.reconfigured == {"backend": P.Reconfigured(variables=("B", "C", "D"))}


def test_the_list_form_of_the_installations_variables_is_kept():
    then = {"services": {"backend": {"environment": ["A=1", "B=2"]}}}
    source = {"services": {"backend": {"environment": ["A=1", "B=3", "PASSTHROUGH"]}}}
    installation = _installation({"backend": {"environment": ["A=own", "B=2"]}})

    P.version_changes_into_installation(installation, then, source, source, keep=set())

    assert installation["services"]["backend"]["environment"] == ["A=own", "B=3", "PASSTHROUGH"]


def test_a_mount_goes_by_its_path_in_the_container_and_a_new_volume_gets_its_definition():
    then = {"services": {"worker": {"volumes": ["data:/data", "./cache:/cache", "logs:/logs"]}}}
    source = {
        "services": {
            "worker": {
                "volumes": ["data:/data", "./cache:/cache:ro", {"type": "volume", "source": "jobs", "target": "/jobs"}]
            }
        },
        "volumes": {"data": {}, "jobs": {}},
    }
    render = {
        "services": {
            "worker": {
                "volumes": [
                    "data:/data",
                    "/srv/icc/cache:/cache:ro",
                    {"type": "volume", "source": "jobs", "target": "/jobs"},
                ]
            }
        },
        "volumes": {"data": {}, "jobs": {"labels": {"by": "cockpit"}}},
    }
    installation = _installation(
        {"worker": {"volumes": ["/srv/icc/data:/data", "./cache:/cache", "logs:/logs"]}}, volumes={"logs": {}}
    )

    changes = P.version_changes_into_installation(installation, then, source, render, keep=set())

    assert installation["services"]["worker"]["volumes"] == [
        "/srv/icc/data:/data",  # the installation's own source of a mount the version left alone
        "/srv/icc/cache:/cache:ro",
        {"type": "volume", "source": "jobs", "target": "/jobs"},
    ]
    assert installation["volumes"] == {"logs": {}, "jobs": {"labels": {"by": "cockpit"}}}, "the data of logs stay"
    assert changes.reconfigured == {"worker": P.Reconfigured(mounts=("/cache", "/jobs", "/logs"))}


def test_a_start_the_version_dropped_is_gone_and_one_it_kept_stays_the_installations():
    then = {"services": {"backend": {"entrypoint": ["/old.sh"], "command": ["serve"]}}}
    source = {"services": {"backend": {"command": ["serve"]}}}
    installation = _installation({"backend": {"entrypoint": ["/old.sh"], "command": ["serve", "--own"]}})

    changes = P.version_changes_into_installation(installation, then, source, source, keep=set())

    assert installation["services"]["backend"] == {"command": ["serve", "--own"]}
    assert changes.reconfigured == {"backend": P.Reconfigured(start=("entrypoint",))}


def test_a_variables_value_is_never_said():
    then = {"services": {"backend": {"environment": {"API_KEY": "old-value-1234"}}}}
    source = {"services": {"backend": {"environment": {"API_KEY": "new-value-5678"}}}}
    installation = _installation({"backend": {"environment": {"API_KEY": "old-value-1234"}}})

    changes = P.version_changes_into_installation(installation, then, source, source, keep=set())
    said = P.version_changes_said(changes, environment="uat")

    assert said == ["Nová verzia zmenila nastavenie služieb — inštalácia ho prevzala: backend (premenná API_KEY)."]
    assert not any("old-value-1234" in sentence or "new-value-5678" in sentence for sentence in said)


def test_a_service_the_version_did_not_change_is_left_as_it_is():
    then = yaml.safe_load(SOURCE_020)
    installation = _installation(copy.deepcopy(then["services"]), volumes=copy.deepcopy(then["volumes"]))
    installation["services"]["backend"]["environment"]["TZ"] = "Europe/Prague"
    before = copy.deepcopy(installation)

    changes = P.version_changes_into_installation(
        installation, then, copy.deepcopy(then), copy.deepcopy(then), keep=set()
    )

    assert changes == P.VersionChanges()
    assert installation == before


def test_a_variable_the_installation_keeps_in_its_env_goes_in_as_a_reference_to_its_own_value():
    """ICCINT-104, DEV-488 — the project's value (a development one) never reaches the customer."""
    then = {"services": {"backend": {"environment": {"TENANT_SLUG": "dev"}}}}
    source = {"services": {"backend": {"environment": {"TENANT_SLUG": "dev2", "MODE": "x"}}}}
    installation = _installation({"backend": {"environment": {"TENANT_SLUG": "dev"}}})

    changes = P.version_changes_into_installation(
        installation, then, source, source, keep=set(), own_keys=frozenset({"TENANT_SLUG"})
    )

    assert installation["services"]["backend"]["environment"] == {"TENANT_SLUG": "${TENANT_SLUG}", "MODE": "x"}
    assert changes.reconfigured == {"backend": P.Reconfigured(variables=("MODE", "TENANT_SLUG"))}


def test_what_the_installation_has_already_as_the_version_wants_is_not_said_as_changed():
    then = {"services": {"backend": {"command": ["a"], "environment": {"A": "1"}}}}
    source = {"services": {"backend": {"command": ["b"], "environment": {"A": "2"}}}}
    installation = _installation({"backend": {"command": ["b"], "environment": {"A": "2"}}})

    changes = P.version_changes_into_installation(installation, then, source, source, keep=set())

    assert changes.reconfigured == {}
    assert P.version_changes_said(changes, environment="uat") == []
