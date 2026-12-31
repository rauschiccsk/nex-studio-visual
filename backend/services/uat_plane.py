"""The test Plane of UAT (DEV-1304): NEX Studio Visual keeps it running for the installations of UAT on this machine,
gives each installation a workspace of its own and tells Tester UAT the connection a card about Plane asks for.

31.12.2026 five cards of Chat Desk 0.2.1 at the customer Tibor stayed „Pre človeka“ — Tester's account had no connection
to Plane, and test tickets must never land in a real register. The Director, on the proposal of a test Plane of NEX
Studio Visual's own, like the test bank of UAT, which works on any company's server and needs no key from anyone:
„Súhlasím“.

* The test Plane is :mod:`backend.services.uat_plane_server`, run in this backend's own image (the build sandbox's,
  :func:`build_sandbox.sandbox_image`) on the UAT Traefik's network under its name, read-only, without a published
  port, a route or a name in DNS — only the apps' backends and NEX Studio Visual reach it. What it keeps is in a Docker
  volume, so a new version of the cockpit starts it again (:func:`ensure`) without losing it.
* Each installation has its workspace (:func:`workspace_for` — the name it has in the test bank of UAT, too) with one
  project and a key that opens only it (:func:`connection`).
* A person enters the connection in the app (Chat Desk: Moje nastavenia → Plane); Tester gets it in the context of a
  card about Plane and enters it the same way, then reads what the app wrote (:func:`read`).
"""

from __future__ import annotations

import hashlib
import json
import subprocess

from backend.config.settings import settings
from backend.services import uat_bank
from backend.services.uat_mailbox import last_line, run_docker

#: The label of the test Plane's container, its value the fingerprint of how it was started (:func:`spec`).
LABEL = "nex-studio-visual.uat-plane"
#: The first start pulls nothing (the image is this machine's).
_DOCKER_TIMEOUT = 120.0
#: Where the test Plane keeps what it has in its container.
DATA = "/data"
#: The module the container runs.
SERVER = "backend.services.uat_plane_server"


class PlaneUnavailable(RuntimeError):
    """The test Plane did not do what it was asked — said to the agent or the Manažér as it is, never with a key."""


def _image() -> str:
    from backend.services import build_sandbox

    return build_sandbox.sandbox_image()


def _start_args() -> list[str]:
    name = settings.uat_plane_name
    image = _image()
    return [
        "--name", name,
        "--restart", "unless-stopped",
        "--network", settings.this_machine.network,
        "--network-alias", name,
        "--read-only",
        "--tmpfs", f"/tmp:size={settings.uat_plane_tmp_mb}m",
        "--security-opt", "no-new-privileges",
        "--cap-drop", "ALL",
        "--memory", settings.uat_plane_memory,
        "--pids-limit", str(settings.uat_plane_pids),
        "--volume", f"{settings.uat_plane_volume}:{DATA}",
        "--env", f"UAT_PLANE_DATA={DATA}",
        "--env", f"UAT_PLANE_PORT={settings.uat_plane_port}",
        "--env", f"UAT_PLANE_PROJECT={settings.uat_plane_project}",
        "--env", f"UAT_PLANE_PROJECT_NAME={settings.uat_plane_project_name}",
        # The image's own health check asks for the backend of NEX Studio Visual — the test Plane answers for itself.
        "--health-cmd", "python3 -m backend.services.uat_plane_server health",
        "--entrypoint", "python3",
        image,
        "-m", "backend.services.uat_plane_server", "serve",
    ]  # fmt: skip


def spec() -> str:
    """The fingerprint of how this version starts the test Plane — a container started otherwise is started again."""
    return hashlib.sha256(json.dumps(_start_args()).encode("utf-8")).hexdigest()[:16]


def start_argv() -> list[str]:
    """``docker run`` of the test Plane, its fingerprint on it."""
    args = _start_args()
    image_at = args.index(_image())
    return ["run", "-d", *args[:image_at], "--label", f"{LABEL}={spec()}", *args[image_at:]]


def _docker(*args: str, timeout: float = _DOCKER_TIMEOUT) -> tuple[int, str]:
    """:func:`backend.services.uat_mailbox.run_docker` — a seam for the tests."""
    return run_docker(*args, timeout=timeout)


def ensure() -> tuple[bool, str]:
    """``(the test Plane runs, problem)`` — started when it does not run as this version starts it; ``problem`` says why
    it does not run, empty when it does."""
    name = settings.uat_plane_name
    code, out = _docker("inspect", "-f", '{{index .Config.Labels "' + LABEL + '"}}|{{.State.Running}}', name)
    have, running = (out.split("|") + ["", ""])[:2] if code == 0 else ("", "")
    if code != 0 and "no such" not in out.lower():
        return False, f"Skúšobný Plane UAT sa nedá overiť: {last_line(out)}"
    if have == spec() and running.strip() == "true":
        return True, ""
    _docker("rm", "-f", name)
    code, out = _docker(*start_argv())
    if code != 0:
        return False, f"Skúšobný Plane UAT sa nespustil: {last_line(out)}"
    return True, ""


def _ask(*args: str) -> dict:
    """One command of the test Plane in its container (``docker exec``); its answer. Never a key in an error."""
    try:
        done = subprocess.run(
            ["docker", "exec", "-i", settings.uat_plane_name, "python3", "-m", SERVER, *args],
            capture_output=True,
            timeout=settings.uat_plane_timeout_seconds,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise PlaneUnavailable(f"Skúšobný Plane UAT neodpovedal ({type(exc).__name__}).") from exc
    if done.returncode != 0:
        said = last_line(done.stderr.decode("utf-8", errors="replace")).removeprefix("uat-plane: ")
        raise PlaneUnavailable(f"Skúšobný Plane UAT odmietol „{args[0]}“: {said[:200]}")
    try:
        answer = json.loads(done.stdout.decode("utf-8").strip().splitlines()[-1])
    except (ValueError, IndexError) as exc:
        raise PlaneUnavailable("Skúšobný Plane UAT odpovedal nezrozumiteľne.") from exc
    if not isinstance(answer, dict):
        raise PlaneUnavailable("Skúšobný Plane UAT odpovedal nezrozumiteľne.")
    return answer


# --- an installation -------------------------------------------------------------------------------------------------


def workspace_for(customer_dir: str, project_slug: str) -> str:
    """The workspace of an installation — the name it has in the test bank of UAT (:func:`uat_bank.user_for`): the same
    for every deploy and run, so it keeps its tickets."""
    return uat_bank.user_for(customer_dir, project_slug)


def address() -> str:
    """The test Plane's address on the UAT network — plain HTTP, the network is the fence."""
    return f"http://{settings.uat_plane_name}:{settings.uat_plane_port}"


def connection(workspace: str) -> dict[str, str]:
    """What a person enters in an app to connect it to Plane, for the installation's *workspace*: ``url``,
    ``workspace``, ``project`` and ``api_key`` — the test Plane started first when it does not run.

    Raises:
        PlaneUnavailable: the test Plane does not run or did not give the connection — the sentence says why.
    """
    running, problem = ensure()
    if not running:
        raise PlaneUnavailable(problem)
    made = _ask("workspace", workspace)
    found = {
        "url": address(),
        "workspace": str(made.get("workspace") or ""),
        "project": str(made.get("project") or ""),
        "api_key": str(made.get("api_key") or ""),
    }
    if not all(found.values()):
        raise PlaneUnavailable("Skúšobný Plane UAT nedal celé prepojenie inštalácie.")
    return found


def read(workspace: str) -> dict:
    """Everything in the installation's workspace (:func:`uat_plane_server.read`).

    Raises:
        PlaneUnavailable: the test Plane did not answer.
    """
    return _ask("read", workspace)
