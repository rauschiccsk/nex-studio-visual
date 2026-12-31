"""The test bank of UAT (DEV-1073): NEX Studio Visual keeps it running for the installations of UAT on this machine,
gives an app that marks its bank settings ``# @uat-bank: <part>`` its address, user and keys, and puts a card's
statement in it for Tester UAT.

30.12.2026 six cards of NEX DualBook 0.8.x at MÁGERSTAV stayed „Pre človeka“ — UAT had no connection to UniCredit
BusinessNet Connect and the button „Stiahnuť z banky“ was off. Director on the proposal of our own test bank with the
same interface, like the mail server of UAT: „súhlasím“. It needs no contract, certificate or key from a bank, makes
exactly the states the cards want, and never touches real money.

* The bank is :mod:`backend.services.uat_bank_server`, run in this backend's own image (the build sandbox's,
  :func:`build_sandbox.sandbox_image`) on the UAT Traefik's network under its name, read-only, without a published port,
  a route or a name in DNS — only the apps' backends and NEX Studio Visual reach it. Its files and keys are in a
  Docker volume, so a new version of the cockpit starts it again (:func:`ensure`) without losing them.
* An installation signs in as its own technical user (:func:`user_for`); the bank keeps its files apart by it.
* In UAT the cockpit writes the marked settings on every deploy (:func:`env_values`); PROD keeps the customer's bank.
* Tester puts a card's statement in the installation's folder of today (:func:`put_statement`) and signs its newest
  payment file as a person would in the bank (:func:`sign`).
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess

from backend.config.settings import settings
from backend.services import env_contract
from backend.services.uat_mailbox import last_line, run_docker

#: The label of the bank's container, its value the fingerprint of how it was started (:func:`spec`).
LABEL = "nex-studio-visual.uat-bank"
#: The first start may pull nothing (the image is this machine's), a key takes seconds.
_DOCKER_TIMEOUT = 180.0
#: Where the bank keeps its files and keys in its container.
DATA = "/data"
#: What is not a letter, digit or hyphen in a technical user's name.
_NOT_IN_USER = re.compile(r"[^a-z0-9-]+")
_USER_LONGEST = 80


class BankUnavailable(RuntimeError):
    """The test bank did not do what it was asked — said to the agent or the Manažér as it is, never with a key."""


def _image() -> str:
    from backend.services import build_sandbox

    return build_sandbox.sandbox_image()


def _start_args() -> list[str]:
    name = settings.uat_bank_name
    image = _image()
    return [
        "--name", name,
        "--restart", "unless-stopped",
        # gpg starts its agent as a daemon, which the server (PID 1) would never reap — the init does.
        "--init",
        "--network", settings.this_machine.network,
        "--network-alias", name,
        "--read-only",
        "--tmpfs", f"/tmp:size={settings.uat_bank_tmp_mb}m",
        "--security-opt", "no-new-privileges",
        "--cap-drop", "ALL",
        "--memory", settings.uat_bank_memory,
        "--pids-limit", str(settings.uat_bank_pids),
        "--volume", f"{settings.uat_bank_volume}:{DATA}",
        "--env", f"UAT_BANK_DATA={DATA}",
        "--env", f"UAT_BANK_PORT={settings.uat_bank_port}",
        "--env", f"UAT_BANK_KEY_BITS={settings.uat_bank_key_bits}",
        "--env", f"UAT_BANK_KEY_DAYS={settings.uat_bank_key_days}",
        "--env", f"UAT_BANK_RENEW_DAYS={settings.uat_bank_renew_days}",
        "--env", f"UAT_BANK_TIMEZONE={settings.display_timezone}",
        # The image's own health check asks for the backend of NEX Studio Visual — the bank answers for itself.
        "--health-cmd", "python3 -m backend.services.uat_bank_server health",
        "--entrypoint", "python3",
        image,
        "-m", "backend.services.uat_bank_server", "serve",
    ]  # fmt: skip


def spec() -> str:
    """The fingerprint of how this version starts the bank — a container started otherwise is started again."""
    return hashlib.sha256(json.dumps(_start_args()).encode("utf-8")).hexdigest()[:16]


def start_argv() -> list[str]:
    """``docker run`` of the bank, its fingerprint on it."""
    args = _start_args()
    image_at = args.index(_image())
    return ["run", "-d", *args[:image_at], "--label", f"{LABEL}={spec()}", *args[image_at:]]


def _docker(*args: str, timeout: float = _DOCKER_TIMEOUT) -> tuple[int, str]:
    """:func:`backend.services.uat_mailbox.run_docker` — a seam for the tests."""
    return run_docker(*args, timeout=timeout)


def ensure() -> tuple[bool, str]:
    """``(the bank runs, problem)`` — started when it does not run as this version starts it; ``problem`` says why it
    does not run, empty when it does."""
    name = settings.uat_bank_name
    code, out = _docker("inspect", "-f", '{{index .Config.Labels "' + LABEL + '"}}|{{.State.Running}}', name)
    have, running = (out.split("|") + ["", ""])[:2] if code == 0 else ("", "")
    if code != 0 and "no such" not in out.lower():
        return False, f"Skúšobná banka UAT sa nedá overiť: {last_line(out)}"
    if have == spec() and running.strip() == "true":
        return True, ""
    _docker("rm", "-f", name)
    code, out = _docker(*start_argv())
    if code != 0:
        return False, f"Skúšobná banka UAT sa nespustila: {last_line(out)}"
    return True, ""


def _ask(*args: str, data: bytes = b"") -> dict:
    """One command of the bank in its container (``docker exec``); its answer. Never a key in an error."""
    try:
        done = subprocess.run(
            [
                "docker",
                "exec",
                "-i",
                settings.uat_bank_name,
                "python3",
                "-m",
                "backend.services.uat_bank_server",
                *args,
            ],
            input=data,
            capture_output=True,
            timeout=settings.uat_bank_timeout_seconds,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise BankUnavailable(f"Skúšobná banka UAT neodpovedala ({type(exc).__name__}).") from exc
    if done.returncode != 0:
        said = last_line(done.stderr.decode("utf-8", errors="replace")).removeprefix("uat-bank: ")
        raise BankUnavailable(f"Skúšobná banka UAT odmietla „{args[0]}“: {said[:200]}")
    try:
        answer = json.loads(done.stdout.decode("utf-8").strip().splitlines()[-1])
    except (ValueError, IndexError) as exc:
        raise BankUnavailable("Skúšobná banka UAT odpovedala nezrozumiteľne.") from exc
    if not isinstance(answer, dict):
        raise BankUnavailable("Skúšobná banka UAT odpovedala nezrozumiteľne.")
    return answer


# --- an installation -------------------------------------------------------------------------------------------------


def user_for(customer_dir: str, project_slug: str) -> str:
    """The technical user of an installation — ``<customer>-<project>``, as the bank's rule for a user allows; the same
    for every deploy of the installation, so it keeps its files."""
    user = _NOT_IN_USER.sub("-", f"{customer_dir}-{project_slug}".lower()).strip("-")
    if len(user) > _USER_LONGEST:
        user = f"{user[: _USER_LONGEST - 9].rstrip('-')}-{hashlib.sha256(user.encode()).hexdigest()[:8]}"
    return user or "uat"


def address() -> str:
    """The bank's address on the UAT network — plain HTTP, the network is the fence."""
    return f"http://{settings.uat_bank_name}:{settings.uat_bank_port}/"


#: The parts that need the installation's keys — asked of the bank only when the app marks one.
_KEY_PARTS = frozenset(
    {env_contract.BANK_SIGNING_KEY, env_contract.BANK_SIGNING_PASSPHRASE, env_contract.BANK_PUBLIC_KEY}
)


def env_values(contract: env_contract.Contract, user: str) -> dict[str, str]:
    """What the cockpit writes in UAT into each variable the app marks ``# @uat-bank: <part>``: the bank's address, the
    installation's technical user and the password the bank takes, the bank's public key and the installation's signing
    key with its passphrase (both in Base64, as BusinessNet Connect's keys are given). Empty without a marker.

    Raises:
        BankUnavailable: the bank did not give the keys.
    """
    if not contract.uat_bank:
        return {}
    values = {
        env_contract.BANK_URL: address(),
        env_contract.BANK_USER: user,
        env_contract.BANK_PASSWORD: settings.uat_bank_password,
    }
    if any(part in _KEY_PARTS for _key, part in contract.uat_bank):
        keys = _ask("keys", user)
        values |= {
            env_contract.BANK_PUBLIC_KEY: str(keys.get("bank_public_key") or ""),
            env_contract.BANK_SIGNING_KEY: str(keys.get("signing_key") or ""),
            env_contract.BANK_SIGNING_PASSPHRASE: str(keys.get("signing_passphrase") or ""),
        }
    return {key: values[part] for key, part in contract.uat_bank}


def installation_values(contract: env_contract.Contract, user: str) -> dict[str, str]:
    """:func:`env_values` of an installation deployed into UAT, the bank started first when it does not run.

    Raises:
        BankUnavailable: the bank does not run or did not give the keys — the sentence says why.
    """
    if not contract.uat_bank:
        return {}
    running, problem = ensure()
    if not running:
        raise BankUnavailable(problem)
    return env_values(contract, user)


# --- Tester ----------------------------------------------------------------------------------------------------------


def put_statement(user: str, file_name: str, data: bytes, folder: str = "") -> str:
    """A card's statement into today's folder of the installation *user* — the next download of the app finds it; the
    path under ``statements/<client>/``."""
    name = file_name.rsplit("/", 1)[-1]
    answer = _ask("put", user, folder or settings.uat_bank_statement_folder, name, data=data)
    return str(answer.get("path") or "")


def sign(user: str) -> str:
    """The installation's newest payment file signed as a person signs it in the bank; its name."""
    return str(_ask("sign", user).get("signed") or "")
