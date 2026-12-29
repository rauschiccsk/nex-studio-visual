"""DEV-955 — an installation raised before 5.52.0 shows how it differs from the version it runs, and takes it.

NEX Studio Visual 5.52.0 (DEV-952) takes into a service the installation keeps what a new version changed in it — its
start, its variables, its mounts — comparing the project at the installed version with the deployed one. An
installation raised before 5.52.0 carries the old shape of a service under the new number, and no later deploy sees it
(NEX Archive on the UAT of ICC, DEV-951). Now the cockpit compares the installation itself with how it writes the
version the installation reports — for every service it keeps: its start, its variables by name, its mounts by their
path in the container — says the difference on the deploy page (a variable by its name, never its value) and takes it
on the Manažér's confirmation, by the code a redeploy takes a version's changes with; the installation then restarts as
at a redeploy. A hand-written installation is not compared (that is „Prevziať inštaláciu…“), and a version the
project's git has no tag of is said in one sentence, with nothing offered. The Director approved DEV-955 on 28.12.2026
in the cockpit's batch of 5.53.0.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
import yaml

from backend.core.security import get_current_user
from backend.db.models.deploy import DeployEvent
from backend.main import app
from backend.services import claude_agent, installation_drift
from backend.services import deploy as deploy_service
from backend.services import uat_provisioner as P
from backend.services.deploy_notices import information
from backend.services.instance_adoption import RenderRequest
from tests.test_deploy_service import _make_customer, _make_project, _make_user, _make_version
from tests.test_DEV952_a_redeploy_takes_what_a_new_version_changed_in_a_service import (
    EXAMPLE,
    SOURCE_020,
    SOURCE_021,
)

#: A project whose new installation the cockpit writes otherwise than the project has it: the database's password
#: of ``migrate`` is the installation's (DEV-407) and the worker is told its environment (DEV-503).
RICH = """
services:
  db:
    image: postgres:16-alpine
    environment:
      POSTGRES_USER: app
      POSTGRES_PASSWORD: dev_password_change_me
      POSTGRES_DB: app
    volumes:
      - db-data:/var/lib/postgresql/data
  migrate:
    build:
      context: ./backend
    command: ["alembic", "upgrade", "head"]
    environment:
      DATABASE_URL: postgresql+psycopg2://app:dev_password_change_me@db:5432/app
      DB_PASSWORD: dev_password_change_me
    depends_on:
      db:
        condition: service_started
  backend:
    build:
      context: ./backend
    environment:
      DATABASE_URL: ${DATABASE_URL}
      LOG_LEVEL: info
    volumes:
      - uploads:/app/uploads
  worker:
    build:
      context: ./backend
    command: ["python", "-m", "app.worker"]
    environment:
      NEX_ENVIRONMENT: ${NEX_ENVIRONMENT}
      DATABASE_URL: ${DATABASE_URL}
  frontend:
    build:
      context: ./frontend
volumes:
  db-data: {}
  uploads: {}
"""
RICH_EXAMPLE = "DATABASE_URL=postgresql+psycopg2://app:dev_password_change_me@db:5432/app\nSECRET_KEY=change-me\n"

SAID_020_021 = ["prepare-storage: iný spúšťací príkaz; chýba pripojenie /archive"]
PREVIEW_020_021 = ["prepare-storage: spúšťací príkaz sa nastaví ako vo verzii 0.2.1; pribudne pripojenie /archive"]
TAKEN_020_021 = (
    "NEX Studio Visual prevzalo do inštalácie nastavenie verzie 0.2.1: prepare-storage (spúšťací príkaz; pripojenie "
    "/archive)."
)


def _git(project: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(project), *args], capture_output=True, check=True)


def _commit(project: Path, message: str, tag: str | None = None) -> None:
    _git(project, "add", "-A")
    _git(project, "-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", message)
    if tag:
        _git(project, "tag", tag)


def _project(root: Path, monkeypatch, *, source: str = SOURCE_020, example: str = EXAMPLE, tag: str = "v0.2.0") -> Path:
    """The project ``nex-archive`` under *root* with its release *tag* in git, its working tree as released."""
    monkeypatch.setattr(P, "_docker_image_exists", lambda image: True)
    project = root / "nex-archive"
    project.mkdir(parents=True, exist_ok=True)
    (project / ".env.example").write_text(example, encoding="utf-8")
    (project / "docker-compose.yml").write_text(source, encoding="utf-8")
    if not (project / ".git").exists():
        _git(root, "init", "-q", "-b", "main", str(project))
    _commit(project, f"release {tag}", tag)
    return project


def _deploy(tmp_path: Path, version: str, *, uat: str = "uat", take_drift: bool = False):
    return P.provision_uat(
        "nex-archive",
        "icc",
        projects_root=tmp_path / "projects",
        uat_root=tmp_path / uat,
        customer_slug="icc",
        app="nex-archive",
        full_project_slug="nex-archive",
        version=version,
        take_drift=take_drift,
    )


def _raised_before_5_52(tmp_path: Path, monkeypatch) -> Path:
    """The installation of 0.2.0 raised to 0.2.1 as a cockpit before 5.52.0 raised it: the version of its images, and
    the variables the version asks for that it was missing (ICCINT-104) — the start and the mounts as 0.2.0 had them."""
    project = _project(tmp_path / "projects", monkeypatch)
    _deploy(tmp_path, "0.2.0")
    (project / "docker-compose.yml").write_text(SOURCE_021, encoding="utf-8")
    _commit(project, "release 0.2.1", "v0.2.1")
    with monkeypatch.context() as m:
        m.setattr(P, "_reconfigured", lambda then, now: P.Reconfigured())
        _deploy(tmp_path, "0.2.1")
    return project


def _render(tmp_path: Path, environment: str = "uat") -> RenderRequest:
    return RenderRequest(
        project_path=tmp_path / "projects" / "nex-archive",
        slug=f"icc-{environment}",
        project="nex-archive",
        environment=environment,
        customer_slug="icc",
        app="nex-archive",
    )


def _compare(tmp_path: Path, uat: str = "uat"):
    return installation_drift.compare(
        tmp_path / uat / "icc" / "nex-archive", render=_render(tmp_path), deploy_host=None
    )


def _compose(result) -> dict:
    return yaml.safe_load(result.compose_path.read_text(encoding="utf-8"))


# --- what the deploy page says ------------------------------------------------------------------------------------


def test_an_installation_raised_before_5_52_says_how_it_differs_from_its_version(tmp_path, monkeypatch):
    _raised_before_5_52(tmp_path, monkeypatch)

    found = _compare(tmp_path)

    assert (found.version, found.unreadable) == ("0.2.1", "")
    assert found.said == SAID_020_021
    assert found.preview == PREVIEW_020_021


def test_a_new_installation_of_the_version_differs_in_nothing(tmp_path, monkeypatch):
    """What the cockpit writes otherwise than the project has it (the database's password of a step, the environment
    told to the worker, a variable kept in the installation's .env) is no difference."""
    _project(tmp_path / "projects", monkeypatch, source=RICH, example=RICH_EXAMPLE, tag="v1.0.0")
    _deploy(tmp_path, "1.0.0")

    found = _compare(tmp_path)

    assert (found.version, found.unreadable, found.services) == ("1.0.0", "", ())


def test_a_database_password_is_taken_as_the_installations_never_the_projects(tmp_path, monkeypatch):
    """DEV-407 — the version's render connects every service to the database by the installation's settings; taking a
    difference must not write the project's development password into a customer's installation."""
    _project(tmp_path / "projects", monkeypatch, source=RICH, example=RICH_EXAMPLE, tag="v1.0.0")
    first = _deploy(tmp_path, "1.0.0")
    text = first.compose_path.read_text(encoding="utf-8")
    assert text.count("DB_PASSWORD: ${DB_PASSWORD}") == 1
    first.compose_path.write_text(text.replace("DB_PASSWORD: ${DB_PASSWORD}", "DB_PASSWORD: old-one"), encoding="utf-8")
    env = first.compose_path.parent / ".env"
    kept = [line for line in env.read_text(encoding="utf-8").splitlines() if not line.startswith("DB_PASSWORD=")]
    env.write_text("\n".join(kept) + "\n", encoding="utf-8")

    assert _compare(tmp_path).said == ["migrate: iná hodnota premennej DB_PASSWORD"]
    taken = _compose(_deploy(tmp_path, "1.0.0", take_drift=True))

    assert taken["services"]["migrate"]["environment"]["DB_PASSWORD"] == "${POSTGRES_PASSWORD}"
    assert _compare(tmp_path).services == ()


def test_a_hand_written_installation_is_not_compared(tmp_path, monkeypatch):
    """Taking over a hand-written installation is a decision of its own (Prevziať inštaláciu…, ICCINT-102)."""
    _project(tmp_path / "projects", monkeypatch)
    folder = tmp_path / "uat" / "icc" / "nex-archive"
    folder.mkdir(parents=True)
    (folder / "docker-compose.yml").write_text(
        "services:\n  backend:\n    image: nex-archive-backend:v0.2.0\n", encoding="utf-8"
    )

    assert _compare(tmp_path) is None
    assert installation_drift.compare(tmp_path / "uat" / "nowhere", render=_render(tmp_path), deploy_host=None) is None


def test_a_version_without_its_tag_is_said_in_one_sentence(tmp_path, monkeypatch):
    project = _project(tmp_path / "projects", monkeypatch)
    _deploy(tmp_path, "0.2.0")
    _git(project, "tag", "-d", "v0.2.0")

    found = _compare(tmp_path)

    assert found.services == ()
    assert found.unreadable == (
        "Projekt nemá v gite značku verzie 0.2.0, na ktorej inštalácia beží — NEX Studio Visual preto nevie porovnať "
        "jej nastavenie s tým, ako túto verziu zapisuje."
    )


def test_a_variables_value_is_never_said(tmp_path):
    installation = {"name": "x", "services": {"backend": {"environment": {"API_KEY": "old-value-1234", "OWN": "x"}}}}
    render = {"services": {"backend": {"environment": {"API_KEY": "new-value-5678", "NEW": "${NEW:-9}"}}}}

    drift = P.installation_drift(installation, render, own_keys=frozenset())
    services = installation_drift.service_drifts(installation, drift)
    said = [s.said() for s in services] + [s.preview("1.0.0") for s in services]

    assert said == [
        "backend: chýba premenná NEW; iná hodnota premennej API_KEY",
        "backend: pribudne premenná NEW; zmení sa premenná API_KEY",
    ]
    assert not any(value in sentence for sentence in said for value in ("old-value-1234", "new-value-5678", "9"))


def test_the_difference_the_manazer_saw_is_recognised_again():
    same = installation_drift.Found(
        "1.0.0", (installation_drift.ServiceDrift("backend", start=("command",)),), unreadable=""
    )
    again = installation_drift.Found(
        "1.0.0", (installation_drift.ServiceDrift("backend", start=("command",)),), unreadable=""
    )
    other = installation_drift.Found(
        "1.0.0", (installation_drift.ServiceDrift("backend", variables_missing=("A",)),), unreadable=""
    )

    assert same.fingerprint == again.fingerprint != other.fingerprint


# --- what is a difference -----------------------------------------------------------------------------------------


def test_a_variable_the_installation_keeps_in_its_env_is_no_difference_as_a_reference_and_goes_in_as_one():
    """ICCINT-104, DEV-488 — the project's value (a development one) never reaches the customer."""
    installation = {
        "name": "x",
        "services": {"backend": {"environment": {"TENANT": "old", "REF": "${REF}", "OWN": "x"}}},
    }
    render = {"services": {"backend": {"environment": {"TENANT": "dev", "REF": "dev", "NEW": "n"}}}}
    own = frozenset({"TENANT", "REF"})

    drift = P.installation_drift(installation, render, own_keys=own)
    taken = P.take_installation_drift(installation, drift, render, own_keys=own)

    assert drift == {"backend": P.Reconfigured(variables=("NEW", "TENANT"))}
    assert taken == drift
    assert installation["services"]["backend"]["environment"] == {
        "OWN": "x",
        "REF": "${REF}",
        "TENANT": "${TENANT}",
        "NEW": "n",
    }
    assert P.installation_drift(installation, render, own_keys=own) == {}


def test_what_the_installation_has_on_its_own_stays_and_is_no_difference():
    """A variable and a mount the project does not name, a mount from the machine's own folder (ICCINT-130) and the data
    of a named volume the cockpit writes now into the installation's folder (DEV-279) stay the installation's."""
    installation = {
        "name": "x",
        "services": {
            "backend": {
                "environment": {"OWN": "x", "NEX_ENVIRONMENT": "uat"},
                "volumes": ["/srv/icc/inbox:/app/inbox", "uploads:/app/uploads", "own:/own"],
            }
        },
        "volumes": {"uploads": None, "own": None},
    }
    render = {
        "services": {
            "backend": {
                "environment": {"NEX_ENVIRONMENT": "${NEX_ENVIRONMENT}"},
                "volumes": ["inbox:/app/inbox", "./uploads:/app/uploads", "jobs:/jobs"],
            }
        },
        "volumes": {"inbox": None, "jobs": None},
    }

    drift = P.installation_drift(installation, render, own_keys=frozenset())
    P.take_installation_drift(installation, drift, render, own_keys=frozenset())

    assert drift == {"backend": P.Reconfigured(mounts=("/jobs",))}
    assert installation["services"]["backend"]["volumes"] == [
        "/srv/icc/inbox:/app/inbox",
        "uploads:/app/uploads",
        "own:/own",
        "jobs:/jobs",
    ]
    assert installation["volumes"] == {"uploads": None, "own": None, "jobs": None}, "a volume declared empty too"
    assert installation["services"]["backend"]["environment"] == {"OWN": "x", "NEX_ENVIRONMENT": "uat"}


def test_a_start_the_version_does_not_have_goes():
    installation = {"name": "x", "services": {"backend": {"entrypoint": ["/old.sh"], "command": ["serve"]}}}
    render = {"services": {"backend": {"command": ["serve"]}}}

    drift = P.installation_drift(installation, render, own_keys=frozenset())
    P.take_installation_drift(installation, drift, render, own_keys=frozenset())

    assert drift == {"backend": P.Reconfigured(start=("entrypoint",))}
    assert installation["services"]["backend"] == {"command": ["serve"]}


def test_a_service_keyed_by_the_installations_own_name_is_compared_as_the_projects():
    """DEV-564 — a service on the machine's shared network is keyed by its container's name."""
    installation = {"name": "uat-icc-x", "services": {"uat-icc-x-worker": {"command": ["old"]}}}
    render = {"services": {"worker": {"command": ["new"]}}}

    assert P.installation_drift(installation, render, own_keys=frozenset()) == {
        "uat-icc-x-worker": P.Reconfigured(start=("command",))
    }


# --- taking it ----------------------------------------------------------------------------------------------------


def test_a_redeploy_alone_leaves_the_difference_and_says_it_on_the_page(tmp_path, monkeypatch):
    """Nothing changes silently — PROD installations are among them."""
    _raised_before_5_52(tmp_path, monkeypatch)

    again = _deploy(tmp_path, "0.2.1")

    assert not [w for w in again.warnings if "nastavenie verzie" in w]
    assert _compare(tmp_path).said == SAID_020_021


def test_taking_writes_the_services_as_a_new_installation_of_the_version_and_the_difference_is_gone(
    tmp_path, monkeypatch
):
    _raised_before_5_52(tmp_path, monkeypatch)
    fresh = _compose(_deploy(tmp_path, "0.2.1", uat="fresh"))

    taken = _deploy(tmp_path, "0.2.1", take_drift=True)
    services = _compose(taken)["services"]

    for key in ("command", "environment", "volumes"):
        assert services["prepare-storage"][key] == fresh["services"]["prepare-storage"][key]
    assert [w for w in taken.warnings if "nastavenie verzie" in w] == [TAKEN_020_021]
    assert _compare(tmp_path).services == ()


def test_taking_without_the_versions_tag_stops_before_anything_is_written(tmp_path, monkeypatch):
    project = _project(tmp_path / "projects", monkeypatch)
    first = _deploy(tmp_path, "0.2.0")
    before = first.compose_path.read_text(encoding="utf-8")
    _git(project, "tag", "-d", "v0.2.0")

    with pytest.raises(ValueError, match="nemá v gite značku verzie 0.2.0"):
        _deploy(tmp_path, "0.2.0", take_drift=True)
    assert first.compose_path.read_text(encoding="utf-8") == before


@pytest.mark.asyncio
async def test_the_taking_runner_is_the_deploy_runner_with_the_difference_taken(monkeypatch):
    seen: dict = {}

    async def runner(**run):
        seen.update(run)
        return deploy_service.RunnerResult(True, "OK", None)

    monkeypatch.setattr(deploy_service, "_default_deploy_runner", runner)

    await installation_drift.taking_deploy_runner(
        project_slug="nex-archive", uat_slug="icc-uat", version_number="0.2.1", force_fresh=True, customer_name="ICC"
    )

    assert seen["force_fresh"] is False, "the data stay"
    assert seen["customer_name"] == "ICC", "everything the deploy hands a runner goes on"
    assert seen["provision"].func is P.provision_uat and seen["provision"].keywords == {"take_drift": True}


# --- the deploy page ----------------------------------------------------------------------------------------------


@pytest.fixture
def world(tmp_path, monkeypatch, db_session):
    """A customer ICC whose UAT of NEX Archive was raised to 0.2.1 before 5.52.0; the cockpit knows the version."""
    projects = tmp_path / "projects"
    monkeypatch.setattr(P, "PROJECTS_ROOT", projects)
    monkeypatch.setattr(P, "UAT_ROOT", tmp_path / "uat")
    monkeypatch.setattr(P, "PROD_ROOT", tmp_path / "prod")
    monkeypatch.setattr(claude_agent, "PROJECTS_ROOT", projects)
    # The UAT of ICC at the cockpit's path of the customer's installation (UAT_ROOT/icc/nex-archive).
    _raised_before_5_52(tmp_path, monkeypatch)
    user = _make_user(db_session)
    project = _make_project(db_session, user=user, slug="nex-archive")
    _make_version(db_session, project, "0.2.1")
    customer = _make_customer(db_session, project, slug="icc", subdomain="icc")
    app.dependency_overrides[get_current_user] = lambda: user
    yield customer
    app.dependency_overrides.pop(get_current_user, None)


def test_the_deploy_page_says_the_difference_and_offers_to_take_it(client, world):
    response = client.get(f"/api/v1/customers/{world.id}/installation-drift", params={"environment": "uat"})

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["compared"], body["version"], body["unreadable"]) == (True, "0.2.1", None)
    assert [(s["service"], s["said"], s["preview"]) for s in body["services"]] == [
        ("prepare-storage", SAID_020_021[0], PREVIEW_020_021[0])
    ]
    assert (body["can_take"], body["why_not"]) == (True, None)
    assert body["fingerprint"]


def test_taking_is_refused_when_the_difference_is_not_the_one_seen(client, world):
    response = client.post(
        f"/api/v1/customers/{world.id}/installation-drift", json={"environment": "uat", "fingerprint": "other"}
    )

    assert response.status_code == 409
    assert response.json()["detail"] == installation_drift.CHANGED_MEANWHILE


def test_taking_deploys_the_version_the_installation_runs_with_the_taking_runner(
    client, world, db_session, monkeypatch
):
    seen: dict = {}

    async def runner(**run):
        seen.update(run)
        return deploy_service.RunnerResult(True, "OK", None, [information("prevzaté")])

    monkeypatch.setattr(installation_drift, "taking_deploy_runner", runner)
    shown = client.get(f"/api/v1/customers/{world.id}/installation-drift", params={"environment": "uat"}).json()

    response = client.post(
        f"/api/v1/customers/{world.id}/installation-drift",
        json={"environment": "uat", "fingerprint": shown["fingerprint"]},
    )

    assert response.status_code == 200, response.text
    # DEV-992 — what the taking took is information (NEX Studio Visual did it by itself), served apart from warnings.
    assert response.json()["ok"] is True and response.json()["warnings"] == []
    assert response.json()["information"] == ["prevzaté"]
    assert seen["version_number"] == "0.2.1" and seen["force_fresh"] is False
    event = db_session.get(DeployEvent, response.json()["event"]["id"])
    assert (event.version_number, event.environment, event.event_type) == ("0.2.1", "uat", "deploy")


def test_prod_is_not_offered_without_the_versions_acceptance(world, db_session):
    assert installation_drift.why_not(db_session, world, "prod", "0.2.1") == (
        "Verzia 0.2.1 nemá u zákazníka akceptovaný UAT — prevzatie nastavenia je nasadenie do PROD a to sa bez "
        "akceptácie nerobí."
    )
    assert installation_drift.why_not(db_session, world, "uat", "0.2.1") is None
    assert installation_drift.why_not(db_session, world, "uat", "9.9.9") == (
        "Verziu 9.9.9 NEX Studio Visual medzi verziami projektu nemá — nastavenie sa preberá nasadením verzie, "
        "ktorú pozná."
    )
