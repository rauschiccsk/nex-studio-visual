"""The container of one card's session of Skúšač UAT — the list of what it gets IS the guarantee (DEV-980).

Skúšač tries a card the way a person does: by the screen. So its container has less than Poradca's (:mod:`backend.
services.poradca.sandbox`), from which it takes the pattern:

  * **no project, no files** — Claude Code runs in restricted mode with no built-in tool at all (``--tools ""``); what
    the card says comes in the prompt and the screen through the tools. Judging a card by the code would be judging
    something other than what a person sees;
  * **no browser, no UAT** — the browser runs in its own fenced container (:mod:`.browser`) and the agent drives it
    only through the tools the backend serves on a unix socket valid for one card (the shim of Poradca relays it);
  * **no passwords** — the tool ``sign_in`` signs in; the agent never gets a password (:mod:`.accounts`);
  * a temporary home, an unprivileged user without capabilities, a read-only root, memory and process caps, a fenced
    network (the model's service on the internet, never the host), login only through an environment variable passed
    by its name.

If the container cannot start, the card ends with a reason — it never runs outside it.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional
from uuid import UUID

from backend.config.settings import settings
from backend.services import build_db, build_sandbox
from backend.services.poradca import sandbox as poradca_sandbox

#: The tools are called in Claude Code as ``mcp__skusac__<tool>``.
MCP_SERVER_NAME = "skusac"
#: Where the container sees the directory with the socket of this card.
CONTAINER_RUN_DIR = "/run/skusac"
SOCKET_NAME = poradca_sandbox.SOCKET_NAME
#: The owner label the startup sweep removes (:func:`backend.services.build_db.reap_orphans`) — a card cut off by a
#: restart of the backend leaves nothing behind.
OWNER = "skusac"

_HOME = "/home/andros"
_CLAUDE_DIR = f"{_HOME}/.claude"
_CLAUDE_BIN_DIR = "/home/andros/.local"
_USER = "1000:1000"
#: Passed by NAME — the value never goes into argv, hence not into ``ps``.
_PASSTHROUGH_ENV: tuple[str, ...] = ("CLAUDE_CODE_OAUTH_TOKEN", "DISABLE_AUTOUPDATER", "LANG")


class AgentUnavailable(RuntimeError):
    """The card's container cannot be prepared — the run stops with the reason, it never runs without it."""


@dataclass(frozen=True)
class CardCall:
    """What one card's session is asked, under which rules and with which model."""

    prompt: str
    charter: str
    session_id: UUID
    model: Optional[str]
    effort: Optional[str]


def container_name(token: str) -> str:
    return f"nsv-skusac-agent-{token}"


def network_name(token: str) -> str:
    return f"nsv-skusac-net-{token}"


def prepare_run_dir(token: str) -> Path:
    """The directory of the card's socket — in Poradca's directory, which the backend and docker see at the same path
    (``settings.poradca_data_dir`` in the PROD compose); owned by the container's user, who connects to the socket."""
    run = poradca_sandbox.run_dir(token)
    socket_path = run / SOCKET_NAME
    if len(str(socket_path).encode()) > poradca_sandbox.MAX_SOCKET_PATH:
        raise AgentUnavailable(f"cesta socketu {socket_path} je dlhšia, než unixový socket dovolí")
    if not poradca_sandbox.data_dir().is_dir():
        raise AgentUnavailable(
            f"priečinok {poradca_sandbox.data_dir()} neexistuje — v PROD compose NEX Studio Visual chýba "
            "jeho pripojenie"
        )
    try:
        run.mkdir(parents=True, exist_ok=True)
        os.chown(run, 1000, 1000)
    except OSError as exc:
        raise AgentUnavailable(f"priečinok karty sa nedá pripraviť ({exc})") from exc
    return run


def claude_argv(call: CardCall) -> list[str]:
    """``claude`` flags (without the program — ``--entrypoint`` supplies it)."""
    mcp = {
        "mcpServers": {
            MCP_SERVER_NAME: {
                "type": "stdio",
                "command": "python3",
                "args": [poradca_sandbox.SHIM_PATH, f"{CONTAINER_RUN_DIR}/{SOCKET_NAME}"],
            }
        }
    }
    args = [
        "-p",
        "--output-format",
        "stream-json",
        "--verbose",
        "--restricted",
        "--tools",
        "",
        "--strict-mcp-config",
        "--mcp-config",
        json.dumps(mcp),
        "--allowedTools",
        f"mcp__{MCP_SERVER_NAME}",
        "--permission-mode",
        "dontAsk",
        "--session-id",
        str(call.session_id),
        "--append-system-prompt",
        call.charter,
    ]
    if call.model:
        args += ["--model", call.model]
    if call.effort:
        args += ["--effort", call.effort]
    args.append(call.prompt)
    return args


def run_argv(*, token: str, network: str, call: CardCall) -> list[str]:
    """The whole ``docker run`` of one card's session. What is not here, Skúšač does not have."""
    run_dir = str(poradca_sandbox.run_dir(token))
    argv = [
        "docker",
        "run",
        "--rm",
        "--name",
        container_name(token),
        "--label",
        f"{build_db.OWNER_LABEL}={OWNER}",
        "--user",
        _USER,
        "--network",
        network,
        "--no-healthcheck",
        "--cap-drop=ALL",
        "--security-opt",
        "no-new-privileges",
        "--read-only",
        "--memory",
        settings.skusac_agent_memory,
        "--pids-limit",
        str(settings.skusac_agent_pids),
        "--mount",
        f"type=tmpfs,destination={_HOME},tmpfs-mode=0777",
        "--mount",
        "type=tmpfs,destination=/tmp,tmpfs-mode=1777",
        "--mount",
        f"type=bind,source={_CLAUDE_BIN_DIR},target={_CLAUDE_BIN_DIR},readonly",
        "--mount",
        f"type=bind,source={run_dir},target={CONTAINER_RUN_DIR},readonly",
        "-e",
        f"HOME={_HOME}",
        "-e",
        f"CLAUDE_CONFIG_DIR={_CLAUDE_DIR}",
    ]
    for name in _PASSTHROUGH_ENV:
        argv += ["-e", name]
    argv += ["-w", CONTAINER_RUN_DIR, "--entrypoint", "claude", build_sandbox.sandbox_image(), *claude_argv(call)]
    return argv
