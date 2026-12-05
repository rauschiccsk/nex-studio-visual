"""DEV-635 — no test reaches a live installation: not on this machine (/opt/uat, /opt/customers), not on a customer's.

05.12.2026 a test of the adoption ran the real render with the right to write over a hand-written installation; the
render's roots were defaults bound when the module loaded, so it wrote into /opt/uat/andros/nex-manager — the live UAT
of ANDROS s.r.o.: its docker-compose.yml and .env were replaced. The Director: „Súhlasím“ (the protection goes into
DEV-635).

Pinned, by rule rather than by list: during the suite no module keeps a root of the live installations, no function
defaults to one (a default is bound once, at import — out of the suite's reach), and a process that would reach
another machine is refused and fails its test.
"""

from __future__ import annotations

import importlib
import inspect
import pkgutil
from pathlib import Path

import pytest

import backend
from backend.services import instance_adoption, orchestrator, remote_instance
from conftest import LIVE_INSTALLATION_ROOTS

#: The projects' folder — a function defaulting to it reads or writes the live projects past the suite's isolation.
LIVE_PROJECTS_ROOT = Path("/opt/projects")


def _modules():
    for info in pkgutil.walk_packages(backend.__path__, "backend."):
        if ".tests" in info.name or info.name.startswith("backend.scripts"):
            continue
        try:
            yield importlib.import_module(info.name)
        except Exception:  # noqa: BLE001 — a module that cannot be loaded cannot write either
            continue


def _live(value: object) -> bool:
    if not isinstance(value, (str, Path)) or not str(value).startswith("/"):
        return False
    path = Path(value)
    inside = any(path == root or root in path.parents for root in LIVE_INSTALLATION_ROOTS)
    return inside or path == LIVE_PROJECTS_ROOT


def _functions(module):
    for value in vars(module).values():
        if inspect.isfunction(value) and value.__module__ == module.__name__:
            yield value
        elif inspect.isclass(value) and value.__module__ == module.__name__:
            yield from (m for m in vars(value).values() if inspect.isfunction(m))


def test_no_module_keeps_a_root_of_the_live_installations() -> None:
    kept = sorted(
        f"{module.__name__}.{name} = {value}"
        for module in _modules()
        for name, value in vars(module).items()
        if not name.startswith("__") and _live(value) and Path(str(value)) != LIVE_PROJECTS_ROOT
    )

    assert kept == []


def test_no_function_defaults_to_a_live_root() -> None:
    """A default is bound when the module loads, out of the suite's reach: the render that hit ANDROS had one."""
    defaults = sorted(
        f"{fn.__module__}.{fn.__qualname__}({p.name}={p.default})"
        for module in _modules()
        for fn in _functions(module)
        for p in inspect.signature(fn).parameters.values()
        if _live(p.default)
    )

    assert defaults == []


@pytest.mark.parametrize("environment", ["uat", "prod"])
def test_an_installation_the_suite_names_is_not_a_live_one(environment) -> None:
    """What wrote into ANDROS: the folder of a customer's installation, as the adoption and the deploy name it."""
    folders = [
        instance_adoption.instance_dir_for(
            environment=environment, customer_slug="andros", full_project_slug="nex-manager"
        ),
        orchestrator._uat_compose_path(
            "andros-uat", environment=environment, customer_slug="andros", full_project_slug="nex-manager"
        ).parent,
    ]

    assert [f for f in folders if any(root in f.parents for root in LIVE_INSTALLATION_ROOTS)] == []


def test_a_process_that_would_reach_another_machine_is_refused(reached_machines) -> None:
    with pytest.raises(RuntimeError, match="DEV-635: a test may not reach another machine"):
        remote_instance.read_text(Path("/opt/customers/icc/nex-manager"), ".env", deploy_host="mager")

    assert reached_machines == ["docker (DOCKER_HOST=ssh://mager)"]
    reached_machines.clear()


def test_ssh_itself_is_refused(reached_machines) -> None:
    import subprocess

    with pytest.raises(RuntimeError, match="DEV-635"):
        subprocess.run(["ssh", "-o", "BatchMode=yes", "mager", "true"], check=False)

    assert [tried.split(" ")[0] for tried in reached_machines] == ["ssh"]
    reached_machines.clear()
