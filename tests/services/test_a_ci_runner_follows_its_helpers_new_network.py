"""DEV-765 — a CI runner that lost the network of its helper comes back by itself.

The runner has no network of its own: it shares the one of its helper, the Docker daemon of the pair
(``network_mode: service:docker``), so a port a test publishes is on the job's localhost. When the helper restarts it
gets a new network, and the runner stays in the old one with nothing but ``lo``: DNS fails and GitHub sees it offline.
After the boot of 15.12.2026 three of ANDROS's 34 runners stayed so (their helpers had restarted once) and nothing
said so. Approved: "Súhlasím, založ tiket a oprav kokpit".

Measured 15.12.2026 on a throwaway pair: a runner that ends after its helper restarted is started by Docker
(``restart: unless-stopped``) into the helper's new network; a runner that ends while its helper is stopped is not —
"cannot join network namespace of a non running container" — and stays stopped even after the helper is back.

Pinned here: the template runs the runner behind a watch that ends it once only ``lo`` is left AND the helper's daemon
answers again, never before; the runner itself stays the container's main command, as before.
"""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

import pytest
import yaml

from backend.services import ci_runner

WATCH = "network-watch"
TICK = "0.1"  # seconds between two looks, instead of the template's default


@pytest.fixture(scope="module")
def template() -> dict:
    return yaml.safe_load(ci_runner.COMPOSE_FILE.read_text(encoding="utf-8"))


def _watch_script(template: dict) -> str:
    """The watch as the container gets it: compose turns ``$$`` into ``$`` (and would fill in a lone ``$`` itself)."""
    assert WATCH in template["configs"], "the runner has no watch over the network it shares with its helper"
    raw = template["configs"][WATCH]["content"]
    assert "$" not in raw.replace("$$", ""), "a lone $ in the watch would be filled in by compose, not by bash"
    return raw.replace("$$", "$")


def test_the_runner_runs_behind_the_watch_and_restarts_by_itself(template: dict) -> None:
    runner, daemon = template["services"]["runner"], template["services"]["docker"]
    configs = {c["source"]: c for c in runner["configs"]}
    assert WATCH in configs, "the watch is not handed to the runner"
    watch_at = configs[WATCH]["target"]
    assert configs[WATCH]["mode"] == 0o555
    assert runner["command"] == [watch_at, "./run.sh"]
    assert runner["network_mode"] == "service:docker"
    assert runner["restart"] == "unless-stopped", "Docker must start the ended runner into the helper's new network"
    socket = runner["environment"]["DOCKER_HOST"]
    assert f"--host={socket}" in daemon["command"], "the watch asks the helper's daemon, the one on the runner's socket"


class _Pair:
    """The watch from the template, a stand-in runner, a stand-in ``docker`` and the runner's network interfaces."""

    def __init__(self, tmp_path: Path, script: str, *, interfaces: tuple[str, ...], helper_answers: bool) -> None:
        self.tmp = tmp_path
        self.watch = tmp_path / "network-watch.sh"
        self.watch.write_text(script, encoding="utf-8")
        self.watch.chmod(0o755)
        self.net = tmp_path / "net"
        self.net.mkdir()
        for name in interfaces:
            (self.net / name).touch()
        self.helper_up = tmp_path / "helper-up"
        if helper_answers:
            self.helper_up.touch()
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        (bin_dir / "docker").write_text(
            f'#!/usr/bin/env bash\n[ "$1" = info ] && [ -e "{self.helper_up}" ]\n', encoding="utf-8"
        )
        (bin_dir / "docker").chmod(0o755)
        self.runner = tmp_path / "run.sh"
        self.env = {
            **os.environ,
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "CI_NETWORK_DIR": str(self.net),
            "CI_NETWORK_WATCH_SECONDS": TICK,
        }

    def start(self, *, runner_ends_after: float | None = None, code: int = 0) -> subprocess.Popen:
        """Runs the watch in front of a runner that records its arguments and pid and runs ``runner_ends_after``
        seconds (None = until it is ended)."""
        runs = f"sleep {runner_ends_after}; exit {code}" if runner_ends_after is not None else "exec sleep 60"
        self.runner.write_text(
            f'#!/usr/bin/env bash\necho "$$ $*" > "{self.tmp / "runner.txt"}"\n{runs}\n', encoding="utf-8"
        )
        self.runner.chmod(0o755)
        # Into a file, not a pipe: the watch runs beside the runner and would hold a pipe open after the runner ended.
        with (self.tmp / "out.txt").open("w", encoding="utf-8") as out:
            return subprocess.Popen(
                [str(self.watch), str(self.runner), "--startuptype", "service"],
                env=self.env,
                stdout=out,
                stderr=subprocess.STDOUT,
            )

    def runner_record(self) -> list[str]:
        return (self.tmp / "runner.txt").read_text(encoding="utf-8").split()


def _ended(proc: subprocess.Popen, timeout: float = 10) -> tuple[int, str]:
    code = proc.wait(timeout=timeout)
    return code, (Path(proc.args[0]).parent / "out.txt").read_text(encoding="utf-8")


def test_a_runner_left_with_only_lo_is_ended_once_its_helper_answers(tmp_path: Path, template: dict) -> None:
    pair = _Pair(tmp_path, _watch_script(template), interfaces=("lo",), helper_answers=True)
    code, out = _ended(pair.start())
    assert code == -9, "the runner must end, so that Docker starts it into the helper's new network"
    assert "network-watch:" in out and "DEV-765" in out


def test_while_the_helper_is_down_the_runner_is_not_ended(tmp_path: Path, template: dict) -> None:
    """Ended now, Docker could not start it into the network of a stopped helper and would leave it stopped."""
    pair = _Pair(tmp_path, _watch_script(template), interfaces=("lo",), helper_answers=False)
    proc = pair.start()
    try:
        time.sleep(1.5)  # fifteen looks
        assert proc.poll() is None, "the runner was ended while its helper did not answer"
        pair.helper_up.touch()
        code, _ = _ended(proc)
        assert code == -9, "once the helper answers again, the runner must end"
    finally:
        proc.kill()
        proc.wait()


def test_a_runner_with_its_network_is_left_alone(tmp_path: Path, template: dict) -> None:
    pair = _Pair(tmp_path, _watch_script(template), interfaces=("eth0", "lo"), helper_answers=True)
    code, out = _ended(pair.start(runner_ends_after=1, code=7))
    assert code == 7, "the runner ran to its own end and its exit code is the container's"
    assert "network-watch:" not in out


def test_the_runner_stays_the_main_command_with_its_arguments(tmp_path: Path, template: dict) -> None:
    """run.sh keeps its place: the same process the container started (signals and its update relaunch as before),
    not a child of the watch."""
    pair = _Pair(tmp_path, _watch_script(template), interfaces=("eth0", "lo"), helper_answers=True)
    proc = pair.start(runner_ends_after=0.5)
    code, _ = _ended(proc)
    assert code == 0
    assert pair.runner_record() == [str(proc.pid), "--startuptype", "service"]
