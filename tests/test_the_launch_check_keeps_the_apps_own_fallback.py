"""DEV-826 — the launch check leaves a required customer value unset where the app's compose has its own fallback.

19.12.2026, NEX Archive 0.1.0: the check after a fix stopped with ``service "backend" refers to undefined volume smoke:
invalid compose project`` and not one container started. ``ARCHIVE_HOST_DIR`` („Adresár archívu na serveri“) is a
required customer value, so the launch check gave it its test word (DEV-229) — and the app mounts its archive from it:
``${ARCHIVE_HOST_DIR:-archive-unprepared}:/archive``. Empty, it is the app's own volume for CI and the release smoke;
filled with the test word, Docker read it as a volume the compose never declares. The app was in order.

Pinned: a required customer value the compose falls back for with a value of its own stays unset, exactly as CI runs
the app; one the compose only forwards (``${AUTHOR_USERNAME:-}``, the login the release smoke of Author Asistent uses)
keeps its test value; and the compose the launch check hands Docker is valid — measured by the real
``docker compose config``, which never reaches the daemon (its address points nowhere here).
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from backend.services import orchestrator

#: The shape of NEX Archive's compose (no values copied): the archive mount falls back to the app's own volume, the
#: same variable is also forwarded empty to the backend, and a login is only forwarded.
COMPOSE = """x-backend-env: &backend-env
  ARCHIVE_HOST_DIR: ${ARCHIVE_HOST_DIR:-}
  AUTHOR_USERNAME: ${AUTHOR_USERNAME:-}
# A word in a comment is no fallback: ${IN_A_COMMENT:-ignored}
x-archive-volume: &archive-volume ${ARCHIVE_HOST_DIR:-archive-unprepared}:/archive

services:
  backend:
    image: busybox
    environment: *backend-env
    volumes:
      - *archive-volume

volumes:
  archive-unprepared:
"""

EXAMPLE = """# @customer required: „Adresár archívu na serveri“
ARCHIVE_HOST_DIR=
# @customer required: „Prihlasovacie meno“
AUTHOR_USERNAME=
LOG_LEVEL=info
"""


class _Docker:
    """Stands in for every ``docker compose`` step of the launch check; at ``up`` it keeps the env the check rendered
    and asks the real ``docker compose config`` whether the compose it would start is valid."""

    def __init__(self) -> None:
        self.env_at_up: dict[str, str] | None = None
        self.config: tuple[int, str] | None = None

    async def __call__(self, cmd: list[str], timeout: int, env=None) -> tuple[int, str]:
        if "up" in cmd:
            rendered = Path(cmd[cmd.index("--env-file") + 1]).read_text(encoding="utf-8").splitlines()
            self.env_at_up = dict(line.split("=", 1) for line in rendered if "=" in line and not line.startswith("#"))
            base = cmd[: cmd.index("up")]
            done = subprocess.run([*base, "config", "--services"], capture_output=True, text=True, env=env, timeout=60)
            self.config = (done.returncode, done.stdout + done.stderr)
        return 0, "ok"


async def _launch(monkeypatch, tmp_path: Path) -> _Docker:
    monkeypatch.setenv("DOCKER_HOST", "unix:///nonexistent")
    app = tmp_path / "nex-archive"
    app.mkdir()
    (app / "docker-compose.yml").write_text(COMPOSE, encoding="utf-8")
    (app / ".env.example").write_text(EXAMPLE, encoding="utf-8")
    docker = _Docker()
    monkeypatch.setattr(orchestrator, "_compose_smoke_step", docker)
    async with orchestrator._boot_smoke_stack("nex-archive", app / "docker-compose.yml", {}):
        pass
    return docker


@pytest.mark.asyncio
async def test_a_required_value_the_compose_falls_back_for_stays_unset_like_in_ci(monkeypatch, tmp_path):
    docker = await _launch(monkeypatch, tmp_path)

    assert docker.env_at_up is not None
    assert "ARCHIVE_HOST_DIR" not in docker.env_at_up
    assert docker.env_at_up["AUTHOR_USERNAME"] == orchestrator.SMOKE_CUSTOMER_VALUE  # only forwarded: DEV-229 stands
    assert docker.env_at_up["LOG_LEVEL"] == "info"


@pytest.mark.asyncio
async def test_the_compose_the_launch_check_starts_is_valid(monkeypatch, tmp_path):
    docker = await _launch(monkeypatch, tmp_path)

    assert docker.config is not None
    code, output = docker.config
    assert (code, output.split()) == (0, ["backend"]), output


def test_only_a_fallback_with_a_value_of_its_own_counts(tmp_path):
    compose = tmp_path / "docker-compose.yml"
    compose.write_text(
        "# ${IN_A_COMMENT:-x}\n"
        "services:\n"
        "  app:\n"
        "    image: busybox\n"
        "    environment:\n"
        "      OWN: ${OWN:-mock}\n"
        "      UNSET_ONLY: ${UNSET_ONLY-1000}\n"
        "      FORWARDED: ${FORWARDED:-}\n"
        "      BLANK: '${BLANK:-  }'\n"
        "      REQUIRED: ${REQUIRED:?set it}\n"
        "      BARE: ${BARE}\n"
        "      OTHER_VARIABLE: ${OTHER_VARIABLE:-${BARE}}\n"
        "    user: '${UID_IN_A_LIST:-1000}:${GID_IN_A_LIST:-1000}'\n",
        encoding="utf-8",
    )

    assert orchestrator._compose_own_fallbacks(compose) == {"OWN", "UNSET_ONLY", "UID_IN_A_LIST", "GID_IN_A_LIST"}


def test_a_compose_that_cannot_be_read_falls_back_for_nothing(tmp_path):
    assert orchestrator._compose_own_fallbacks(tmp_path / "missing.yml") == frozenset()
    broken = tmp_path / "docker-compose.yml"
    broken.write_text("services: [\n", encoding="utf-8")
    assert orchestrator._compose_own_fallbacks(broken) == frozenset()


def test_a_required_secret_keeps_its_rule_whatever_the_compose_falls_back_to(tmp_path):
    example = tmp_path / ".env.example"
    example.write_text("# @customer-secret required: „Heslo“\nSTATION_PASSWORD=\n", encoding="utf-8")
    dst = tmp_path / "smoke.env"

    assert orchestrator._render_smoke_env(example, dst, own_fallbacks=frozenset({"STATION_PASSWORD"}))
    env = dict(line.split("=", 1) for line in dst.read_text(encoding="utf-8").splitlines() if "=" in line)
    assert len(env["STATION_PASSWORD"]) == 64  # by UAT's rule (token_hex(32)), never left to a compose default
