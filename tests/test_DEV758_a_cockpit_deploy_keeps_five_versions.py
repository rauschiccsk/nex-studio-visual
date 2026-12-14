"""DEV-758 — a deploy of the cockpit keeps the images of the five newest versions and every image a container uses.

14.12.2026 the disk of ANDROS reached 85 %: ``scripts/deploy-prod.sh`` built two images on every deploy and removed none
— 1 130 of them from 578 versions since July (ICCINT-342). Director: „Súhlasím, založ tiket a uprav skript nasadenia.“

``scripts/prune-cockpit-images.sh`` is run for real with ``docker`` replaced by a stub that answers the containers and
the images it is given and records what it is told to remove.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRUNE = ROOT / "scripts" / "prune-cockpit-images.sh"
DEPLOY = ROOT / "scripts" / "deploy-prod.sh"

_DOCKER = """#!/usr/bin/env bash
case "$1" in
  ps) [[ -n "${PS_FAILS:-}" ]] && exit 1; printf '%s\\n' "$USED" ;;
  images) printf '%s\\n' "$IMAGES" ;;
  rmi) echo "$2" >> "$RMI_LOG" ;;
esac
"""


def _images(*versions: str) -> list[str]:
    return [f"nex-studio-visual-{half}:v{v}" for v in versions for half in ("backend", "frontend")]


TEN = [f"1.0.{n}" for n in range(1, 11)]
OTHERS = ["postgres:16-alpine", "nex-inbox-backend:v1.0.1", "<none>:<none>"]


def _prune(tmp_path: Path, *args: str, used: list[str], images: list[str], ps_fails: bool = False):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    docker = bin_dir / "docker"
    docker.write_text(_DOCKER, encoding="utf-8")
    docker.chmod(0o755)
    removed = tmp_path / "rmi.log"
    removed.write_text("", encoding="utf-8")
    env = {
        **os.environ,
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "DOCKER_HOST": "unix:///nonexistent",
        "USED": "\n".join(used),
        "IMAGES": "\n".join(images),
        "RMI_LOG": str(removed),
        **({"PS_FAILS": "1"} if ps_fails else {}),
    }
    done = subprocess.run(["bash", str(PRUNE), *args], capture_output=True, text=True, env=env, timeout=60)
    return done, removed.read_text(encoding="utf-8").split()


def test_the_five_newest_versions_and_every_image_in_use_stay(tmp_path):
    used = ["nex-studio-visual-backend:v1.0.10", "nex-studio-visual-backend:v1.0.3", "postgres:16-alpine"]

    done, removed = _prune(tmp_path, "1.0.10", used=used, images=[*_images(*TEN), *OTHERS])

    assert done.returncode == 0, done.stderr
    expected = sorted(set(_images("1.0.1", "1.0.2", "1.0.3", "1.0.4", "1.0.5")) - {"nex-studio-visual-backend:v1.0.3"})
    assert sorted(removed) == expected  # 1.0.10 is the newest, not the oldest; a stopped container keeps its image
    assert "ponechané verzie 1.0.6 1.0.7 1.0.8 1.0.9 1.0.10" in done.stdout


def test_nothing_goes_when_the_containers_cannot_be_read(tmp_path):
    done, removed = _prune(tmp_path, "1.0.10", used=[], images=_images(*TEN), ps_fails=True)

    assert done.returncode == 1
    assert removed == []
    assert "zoznam kontajnerov sa nedal prečítať" in done.stderr


def test_nothing_goes_when_an_older_version_was_deployed(tmp_path):
    done, removed = _prune(tmp_path, "1.0.2", used=["nex-studio-visual-backend:v1.0.2"], images=_images(*TEN))

    assert done.returncode == 1
    assert removed == []
    assert "nasadená v1.0.2 nie je medzi 5 najnovšími verziami" in done.stderr


def test_a_dry_run_says_what_would_go_and_removes_nothing(tmp_path):
    done, removed = _prune(tmp_path, "--dry-run", "1.0.10", used=[], images=_images(*TEN))

    assert done.returncode == 0, done.stderr
    assert removed == []
    assert done.stdout.count("zmazal by som: ") == 10


def test_the_deploy_cleans_up_only_after_the_new_stack_is_up():
    script = DEPLOY.read_text(encoding="utf-8")
    up = script.index('docker compose -f "$COMPOSE" up -d --force-recreate --wait')
    prune = script.index('scripts/prune-cockpit-images.sh" "$VERSION"')

    assert up < prune
    assert script.index('if [[ "$DRY_RUN" == "1" ]]; then') < prune
