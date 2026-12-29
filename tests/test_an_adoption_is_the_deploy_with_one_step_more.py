"""DEV-635 — „Prevziať inštaláciu“ is the deploy with one step more, not a copy of it.

05.12.2026 the Director adopted the hand-written UAT NEX Manager of ANDROS s.r.o. (built 14.07.2026, before the
cockpit) and the adoption failed with HTTP 500: ``adopting_deploy_runner() got an unexpected keyword argument
'customer_name'``. The adoption had its own copy of the deploy runner; since 13.11.2026 (DEV-377) the deploy hands its
runner the customer's name, since 17.11.2026 (DEV-420) the export of the verified commit — the copy knew neither, and
none of what the deploy does after the render (names, health before and after, return to the previous version).
Its tests called it with arguments of their own, never with those the deploy sends. Director: „Súhlasím“.

Pinned: the adoption hands the deploy runner everything the deploy hands it — nothing lost, nothing it does not know;
the one step more is setting the hand-written files aside, and only the adoption may write over that directory; an
adoption never rotates the secrets nor drops the database, whatever the caller asks.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.services import deploy as deploy_service
from backend.services import instance_adoption, orchestrator, uat_provisioner
from backend.services.deploy_notices import warning
from tests.test_deploy_service import _deploy, _make_customer, _make_project, _make_user, _make_version

SET_ASIDE = ["docker-compose.yml.pre-nex-studio", ".env.pre-nex-studio"]


def _comparable(handed: dict) -> dict:
    """The arguments a runner was handed — the export of the commit by its commit (its folder is a fresh one)."""
    seen = dict(handed)
    if seen.get("source") is not None:
        seen["source"] = seen["source"].commit
    return seen


@pytest.fixture
def handed(db_session, monkeypatch):
    """One customer of a project with a verified version; ``deploy(runner)`` deploys it to UAT through
    ``runner`` and returns what reached the deploy runner."""
    reached: dict = {}

    async def the_deploy_runner(**kwargs):
        reached.clear()
        reached.update(kwargs)
        return deploy_service.RunnerResult(True, "OK", "https://uat-andros-manager.icc.sk", [])

    monkeypatch.setattr(deploy_service, "_default_deploy_runner", the_deploy_runner)
    monkeypatch.setattr(instance_adoption, "set_aside_hand_authored", lambda *a, **k: list(SET_ASIDE))
    user = _make_user(db_session)
    project = _make_project(db_session, user=user)
    _make_version(db_session, project, "0.1.0")
    customer = _make_customer(db_session, project)

    async def deploy(runner) -> dict:
        await _deploy(db_session, customer, version_number="0.1.0", environment="uat", actor=user, runner=runner)
        return _comparable(reached)

    return deploy


@pytest.mark.asyncio
async def test_the_adoption_hands_the_deploy_runner_everything_the_deploy_hands_it(handed) -> None:
    plain = await handed(lambda **kwargs: deploy_service._default_deploy_runner(**kwargs))
    adopted = await handed(instance_adoption.adopting_deploy_runner)

    assert {"customer_name", "source", "deploy_host"} <= set(plain), "the deploy hands less than it did"
    expected = {**plain, "provision": instance_adoption.provision_over_hand_written}
    assert adopted == expected


@pytest.mark.asyncio
async def test_the_report_names_the_hand_written_files_set_aside(db_session, monkeypatch) -> None:
    async def the_deploy_runner(**_kwargs):
        return deploy_service.RunnerResult(True, "OK", "https://x", [warning("upozornenie")], new_version_started=True)

    monkeypatch.setattr(deploy_service, "_default_deploy_runner", the_deploy_runner)
    monkeypatch.setattr(instance_adoption, "set_aside_hand_authored", lambda *a, **k: list(SET_ASIDE))

    result = await instance_adoption.adopting_deploy_runner(
        project_slug="nex-manager", uat_slug="andros-uat", version_number="1.8.0", force_fresh=False
    )

    assert tuple(result) == (
        True,
        "OK Ručné súbory odložené: docker-compose.yml.pre-nex-studio, .env.pre-nex-studio.",
        "https://x",
    )
    assert (result.warnings, result.new_version_started) == (["upozornenie"], True)


# ── the one difference, by the real deploy runner ─────────────────────────────────────────────────────────────────


class _Provisioned:
    fe_service = "frontend"
    warnings: list[str] = []

    def __init__(self, compose_path: Path) -> None:
        self.compose_path = compose_path


@pytest.fixture
def rendered(tmp_path, monkeypatch):
    """The real deploy runner with the render, Docker and the machine replaced — what the render was asked is kept."""
    asked: list[dict] = []
    dropped: list[Path] = []

    def provision_uat(*_args, **kwargs):
        asked.append(kwargs)
        return _Provisioned(tmp_path / "docker-compose.yml")

    async def nothing(*_args, **_kwargs):
        return None

    async def started(*_args, **_kwargs):
        return orchestrator.InstanceDeployResult(True, "OK", new_version_started=True)

    def compose_down_with_volumes(installation):
        dropped.append(installation)
        return True, ""

    monkeypatch.setattr(uat_provisioner, "provision_uat", provision_uat)
    monkeypatch.setattr(uat_provisioner, "compose_down_with_volumes", compose_down_with_volumes)
    monkeypatch.setattr(uat_provisioner, "derive_uat_slug", lambda _slug: "manager")
    monkeypatch.setattr(instance_adoption, "set_aside_hand_authored", lambda *a, **k: [])
    monkeypatch.setattr(orchestrator, "instance_health", nothing)
    monkeypatch.setattr(orchestrator, "health_regressions", nothing)
    monkeypatch.setattr(orchestrator, "instance_version", nothing)
    monkeypatch.setattr(orchestrator, "_run_uat_deploy", started)
    return asked, dropped


RUN = {"project_slug": "nex-manager", "uat_slug": "andros-uat", "version_number": "1.8.0"}


@pytest.mark.asyncio
async def test_only_the_adoption_writes_over_a_hand_written_directory(rendered) -> None:
    asked, _dropped = rendered

    await deploy_service._default_deploy_runner(**RUN, force_fresh=False)
    await instance_adoption.adopting_deploy_runner(**RUN, force_fresh=False)

    assert [a.get("allow_overwrite", False) for a in asked] == [False, True]


@pytest.mark.asyncio
async def test_an_adoption_never_rotates_the_secrets_nor_drops_the_database(rendered) -> None:
    """The database in that folder runs with its own password: fresh secrets or dropped volumes would cut it off."""
    asked, dropped = rendered

    await instance_adoption.adopting_deploy_runner(**RUN, force_fresh=True)

    assert (asked[0]["rotate_secrets"], dropped) == (False, [])
