"""OS-isolated container for the BUILD turns of Príprava, Návrh, Vizuál and Programovanie (ICCINT-16 STEP 2, ICCINT-20).

THE PROBLEM. A build turn is ``claude`` with an unrestricted Bash/Write/Edit profile, and today it runs as
a subprocess OF THE BACKEND — inside a container that bind-mounts ``/opt/customers`` read-write, ``/opt/uat``
read-write, ``/opt/infra``, ``/home/icc/knowledge`` read-write and ``/var/run/docker.sock``, all as root. So
a build for one customer can read and overwrite another customer's PRODUCTION files, and nothing but the
agent's own judgement stands in the way. The threat model is NOT an attacker: a container holding the docker
socket is reachable by a determined one no matter what we mount, and pretending otherwise would be theatre.
The threat model is the MISTAKE of an unsupervised agent — the same class of mistake that, during a manual
tidy-up of ``/opt``, moved directories without checking what referenced them and took down every backup.

THE GUARANTEE IS THE MOUNT LIST — AND THE MOUNT LIST IS NOT ONLY ABOUT ``/opt``. The former Konzultácia sidecar
stated the lesson this module inherits: *"a deny-list cannot be completed … only OS isolation is robust."*
A container that has never been shown ``/opt/customers`` cannot write to ``/opt/customers``. The first
version of this module stopped there and was WRONG, because a sandbox does not need a path to a victim if it
can write a file that a LATER, PRIVILEGED turn executes. Two such files were demonstrated by audit:

  * ``/home/andros/.claude`` was mounted WRITABLE and shared with the root backend container. It holds
    ``settings.json`` (``defaultMode: bypassPermissions`` + ``UserPromptSubmit`` / ``PostToolUse`` / ``Stop``
    hooks) and ``hooks/wip-recorder.sh``, all owned by uid 1000 — the sandbox's own uid. Poison a hook in a
    Návrh turn, and the next Programovanie turn (root, docker socket, ``/opt/customers`` rw) runs it. So did
    every interactive session on the host. The same mount also exposed 22 other projects' session
    transcripts and a 1.9 MB ``history.jsonl`` — i.e. it handed back through the config dir exactly the
    customer content the ``/opt`` mount list had just withheld.
  * ``/opt/projects/<slug>/.claude/settings.json`` — the *project* setting source — carries ``PostToolUse``
    hooks whose commands live in ``<slug>/scripts/``, and ``.claude/agents/<role>/settings.json`` is the
    deny profile that is the only thing surviving ``bypassPermissions``. All of it sat in the deliberately
    read-write project mount, so a sandboxed turn could rewrite what a later privileged turn would execute,
    or delete its own restraints.

BOTH ARE CLOSED HERE, structurally, by the two mechanisms the audit named — take the file out of the mount,
or re-deploy it from a trusted source on every dispatch:

  * HOME is an EPHEMERAL ``tmpfs``. The shared ``~/.claude`` is gone from the sandbox entirely; auth is the
    ``CLAUDE_CODE_OAUTH_TOKEN`` env (Claude MAX subscription — never the direct Anthropic API), and the only
    thing bind-mounted back into it is THIS project's own transcript directory, so ``--resume`` works and no
    other project's history is reachable. Permission auto-approval no longer rides on a writable user
    ``settings.json`` at all: it is the ``--permission-mode bypassPermissions`` FLAG, which lives in the
    argv and cannot be edited from inside the container.
  * every project file that decides what a later turn EXECUTES — ``.claude/settings.json``,
    ``.claude/settings.local.json``, ``.claude/agents/``, ``.claude/skills/``, ``.mcp.json``, and every hook
    command those settings point at inside the project — is re-mounted READ-ONLY on top of the read-write
    project bind. The kernel then refuses both the write ("Read-only file system") and the delete-and-recreate
    ("Device or resource busy"). What the sandbox may still create is the two source files it cannot make
    LOAD: ``settings.local.json`` is excluded by ``--setting-sources user,project`` and ``.mcp.json`` by
    ``--strict-mcp-config``, both passed on EVERY turn, sandboxed or not (:func:`claude_agent.build_claude_argv`).

WHAT REMAINS TRUE AND MUST NOT BE OVERSTATED. A sandboxed turn can still write ordinary project source, and
a later Programovanie turn runs project source as root — but that turn WRITES that source as root anyway, so
the sandbox grants no capability there; the pipeline's trust in its own repository is a property of the
pipeline, not a hole this module opened. The network is NOT restricted (see :data:`NETWORK_RESIDUAL`).

AND THE MOUNT LIST BOUNDS PATHS, NOT INODES. A HARD LINK inside the project tree is a second name for a file that may
live anywhere on the same filesystem — ``/opt/projects``, ``/opt/customers``, ``/opt/uat`` and ``/opt/infra`` are one
device on this host — so mounting the project directory exposes it, read AND write, with nothing in the mount list to
say so. Planting one needs a namespace where ``/opt`` is a single mount, i.e. the docker socket, i.e. a Verifikácia
turn (a Vizuál turn too, until ICCINT-20): the same STEP 1 pattern of a file placed for a later privileged turn to
honour, which is why ``.claude`` was frozen. Audit also found this module's own preparation step made it worse —
:func:`_chown_tree_sync` would ``lchown`` such an entry and thereby GRANT the sandbox uid a foreign, root-only inode —
so multiply-linked regular files are now skipped and reported at ERROR (:func:`prepare_turn`). Detecting them is not
the same as preventing them: the honest statement is that the mount list bounds every PATH the sandbox can name, and a
hard link is how something outside gets a path inside.

STEP 2 BRINGS IN PROGRAMOVANIE — THE PHASE THAT CAN ACTUALLY HURT SOMEBODY. Príprava and Návrh write
documents; Programovanie writes code, moves files and runs processes, and until now it ran as a backend
SUBPROCESS: root, docker socket, ``/opt/customers`` read-write. It is the phase the isolation was worth
building for, and it stayed outside for one stated reason — the charter has it test against a real
PostgreSQL, so it needed Docker.

That premise was checked rather than believed, and it is narrower than the charter's wording: the generated
project's own ``conftest.py`` asks for *"a reachable Postgres: the compose db service in CI, or a local
docker compose up -d db"* and nothing else (verified on ``/opt/projects/nex-websites``). So the engine hands
the turn a database — a per-build PostgreSQL on a per-build network (:mod:`build_db`) — and the turn needs
no daemon at all. **There is no docker socket here and no broker to one.** A broker would have been a new
security-critical component of our own making, built to reduce the attack surface; the whole point is to
have less of that, not more. Building and running the WHOLE app is genuinely a Docker job, and it belongs
to the engine — Vizuál's dev server (:func:`vizual_sandbox.spin_up`) — and to Verifikácia.

WHAT THIS IS STILL NOT — SAY IT OUT LOUD. **Verifikácia keeps running as a backend subprocess, with the
docker socket and every one of those host mounts**: it brings the real compose stack up and probes it, which
is exactly what the socket is for. Vizuál ran so too until ICCINT-20 (:data:`SANDBOXED_PHASES` says why it
needs not). So the exposure is removed for FOUR phases out of five, and for no others. Anyone reading a
summary that says "the build is now isolated" is still reading something untrue.

THE KNOWLEDGE BASE IS READABLE, NOT WRITABLE (Director decision, 23.08.2026). The AI Agent charter §3 gives
the agent three knowledge levels. An earlier version of this sandbox took two of them away; the Director's
decision was *"pripoj znalostnú bázu read-only"*, and BOTH halves of "read" are implemented — a half-working
§3 would be the same trap in a smaller size:

  1. **§3(1) direct reads** — ``/home/icc/knowledge`` is bind-mounted ``readonly``. ``Read``/``Grep`` work;
     a write is kernel-refused (EROFS).
  2. **§3(1) the RAG path** (*"Prístup: RAG (Qdrant + Ollama embeddings) + priame čítanie súborov"*) — the
     project's own ``scripts/rag_query.py`` talks to Qdrant directly, so mounting files alone would NOT have
     revived it. ``QDRANT_URL`` and ``OLLAMA_URL`` are therefore in :data:`_PASSTHROUGH_ENV`; both point at
     a docker bridge gateway, which the sandbox reaches from the default bridge (Príprava/Návrh) and from
     the per-build network a Programovanie turn joins alike — measured on this host from both.
  3. **§3(3) deliberate writes into the shared KB + reindex** — DELIBERATELY still unavailable: read-only is
     what was decided. The agent must not discover this by having a write fail mid-build, so the charter
     §3 says outright that in every SANDBOXED phase — Príprava, Návrh, Vizuál (ICCINT-20) and, since
     STEP 2, Programovanie — the shared KB is read-only and a contribution waits for a later one. Verifikácia
     is the one phase left outside. A rule the agent cannot see is a
     trap, not a rule, which is why widening :data:`SANDBOXED_PHASES` means editing the charter in the same
     change.

§3(2), the per-project ``MEMORY.md``, is in the project tree and was never affected.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shlex
import shutil
import stat
import subprocess
from collections import Counter
from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional, Sequence
from uuid import uuid4

from backend.config.settings import settings
from backend.services import sandbox_paths
from backend.services.claude_agent import ClaudeAgentError

if TYPE_CHECKING:  # runtime import is local, per call — ``build_db`` imports ``claude_agent`` (a cycle)
    from backend.services import build_db

logger = logging.getLogger(__name__)

#: This module's label in the shared path guards' error messages.
_SANDBOX_LABEL = "build sandbox"

#: The phases whose build turns run in here. Príprava and Návrh produce DOCUMENTS (the Zadanie/Špecifikácia
#: dialogue, the design doc, the task plan) — nothing that needs the host — which is why they moved first
#: (STEP 1). **Programovanie** joined them in STEP 2: it needs a real PostgreSQL, and the engine now hands
#: it one (:mod:`build_db`) instead of handing it a docker socket.
#:
#: **Vizuál** joined in ICCINT-20, and it cost nothing — the premise that kept it out was simply wrong. The
#: phase does run the whole frontend, but the ENGINE runs it: :func:`vizual_sandbox.spin_up` starts the
#: ``vizual-<slug>`` dev-server container, idempotently, bind-mounting the very same host directory the
#: sandbox writes to, so an edit made inside here reaches the preview through HMR like any other. The agent's
#: own turn is file editing, and its brief says so three times over ("REÁLNY backend teraz NErobíš", "NEROB
#: backendovú logiku ani dátové modely", "Zmenu iba ZAPÍŠ do FE zdrojov"). Nothing in it ever needed a docker
#: socket; the phase was excluded because the phase LOOKS like it runs containers.
#:
#: **Verifikácia** is deliberately still out, and that is a decision rather than an oversight. The independent
#: Auditor is READ + RUN-ONLY and is told to check the app "oproti bežiacej aplikácii, nie oproti slovu AI Agenta"
#: — being able to boot the thing it is judging is the entire point of the phase (§2.5 behavioural release
#: verification). The engine's own smoke leg (:func:`orchestrator._run_release_smoke`) covers the scripted
#: part, but taking the socket away would leave the last independent check unable to look for itself. It is
#: also the phase that carries the LEAST accident risk of the five: the Auditor never writes and never commits.
#:
#: The routing keys on THIS value, i.e. on the phase the engine is already in, so nothing has to be
#: remembered or configured per dispatch: a phase cannot be forgotten the way a per-call ``sandbox=True``
#: flag can. Adding a phase here is never only a code change — see the charter obligation in the KB section
#: of this module's docstring, and :data:`build_db.DATABASE_PHASES` for what a phase is GIVEN once it is in.
SANDBOXED_PHASES: tuple[str, ...] = ("priprava", "navrh", "vizual", "programovanie")

#: Every phase a build turn can run in — the denominator behind "N of M phases are isolated". Here so the
#: readiness line can DERIVE that count instead of carrying a hand-written one, which is what let it announce
#: "three phases of five" throughout the release that made it four.
ALL_BUILD_PHASES: tuple[str, ...] = ("priprava", "navrh", "vizual", "programovanie", "verifikacia")

#: ``HOME`` inside the sandbox — an EPHEMERAL tmpfs, not a bind. Set explicitly because the container runs
#: under a NUMERIC uid with no ``/etc/passwd`` entry, so ``HOME`` would otherwise be unset or inherited from
#: the backend (``/root``, which the unprivileged user cannot write).
_SANDBOX_HOME = "/home/andros"

#: The Claude config dir INSIDE the sandbox. Same path as on the host, so ``--resume``, the transcript
#: layout and every log line read identically — but it lives on the tmpfs, so everything the CLI writes
#: there (``.claude.json``, caches, shell snapshots) dies with the container. The audited version bind-
#: mounted the HOST's ``/home/andros/.claude`` here, writable: that single mount carried the user
#: ``settings.json`` with its hooks, the hook scripts themselves, 22 other projects' transcripts and
#: ``history.jsonl``. Only ONE thing from it is genuinely needed by a turn and it is mounted back
#: individually — see :func:`session_dir_name`.
_SANDBOX_CLAUDE_DIR = f"{_SANDBOX_HOME}/.claude"

#: tmpfs mode for HOME. World-writable because the container has exactly one (numeric, unprivileged) user
#: and no ``/etc/passwd`` entry for it; docker cannot set the tmpfs OWNER, only its mode.
_HOME_TMPFS_MODE = "0777"

#: HOST location of the shared Claude config dir. NOT mounted into the sandbox — it is read/written by the
#: BACKEND (which does mount it) so that :func:`prepare_turn` can create and chown the one per-project
#: transcript directory the sandbox gets. Kept as a module global (not a literal) so tests can point it at a
#: tmp dir and never touch the real one.
_CLAUDE_HOME_DIR = "/home/andros/.claude"

#: The host's ``claude`` binary, mounted READ-ONLY. The backend image deliberately does not bundle claude
#: (see the root ``Dockerfile``): the host build is mounted from here and symlinked onto ``PATH`` as
#: ``/usr/local/bin/claude``, so the deployed agent is byte-identical to the team's. A sibling of that image
#: without this mount has a dangling symlink and ``--entrypoint claude`` fails instantly. Read-only: the
#: sandbox must run the binary, never replace it.
_CLAUDE_BIN_DIR = "/home/andros/.local"

#: Unprivileged, and equal to the host owner of ``/opt/projects`` (``andros`` = uid/gid 1000), so files the
#: build writes are owned by the same user that owns the tree — never root-owned artefacts left behind.
#: NUMERIC on purpose: this backend image has no ``andros`` account (its Dockerfile documents the choice to
#: run as root), so ``--user andros`` would fail to start the container outright.
_SANDBOX_UID = 1000
_SANDBOX_GID = 1000
_SANDBOX_USER = f"{_SANDBOX_UID}:{_SANDBOX_GID}"

#: The permission mode the sandboxed build turn is launched with, as an ARGV FLAG. Until now auto-approval
#: came from ``defaultMode: bypassPermissions`` inside the mounted user ``settings.json`` — i.e. the turn's
#: own permission posture was a file the turn could rewrite. In argv it cannot be. Bypassing prompts is also
#: the correct posture *here* specifically, and only here: the CLI's own help recommends it for sandboxes,
#: and the role's ``deny`` profile still arrives via ``--settings`` (a deny survives ``bypassPermissions`` —
#: verified against the real CLI) from a directory this module mounts READ-ONLY.
SANDBOX_PERMISSION_MODE = "bypassPermissions"

#: In-container project dir → HOST path for the ``--mount`` source. A sibling ``docker run`` is resolved by
#: the daemon on the HOST, so the source must be a host path. On this deployment ``/opt/projects`` is bind-
#: mounted IDENTICALLY into the backend (verified via ``docker inspect`` on the running prod backend:
#: ``bind /opt/projects -> /opt/projects``), so the translation is the identity — the same fact
#: :mod:`vizual_sandbox` records. It is written as a table rather than assumed, so the day the deployment
#: changes there is one line to change and a containment assert that still holds.
_CONTAINER_TO_HOST_PREFIX: sandbox_paths.HostPrefixes = (("/opt/projects", "/opt/projects"),)

#: Project-relative paths that decide what a LATER, PRIVILEGED turn executes, and are therefore re-mounted
#: READ-ONLY on top of the read-write project bind (each only when it actually exists). This is the
#: "re-deploy from a trusted source at every dispatch" half of the audit's remedy: the file stays where the
#: CLI expects it, but the sandbox gets the kernel's answer instead of a write.
#:
#:   * ``.claude/settings.json`` — the *project* setting source; Create Project writes ``PostToolUse`` hooks
#:     into it (RAG reindex, Telegram notify) that run as SHELL COMMANDS in every later, root turn;
#:   * ``.claude/settings.local.json`` — the *local* source, same power (also excluded by
#:     ``--setting-sources user,project``, so this is belt AND suspenders);
#:   * ``.claude/agents/`` — both role charters AND the ``deny`` profiles passed via ``--settings``. The
#:     charter forbids the agent to rewrite its own charter; this makes the prohibition enforceable;
#:   * ``.claude/skills/`` — project skills are loaded by name into a later turn;
#:   * ``.mcp.json`` — MCP servers are SPAWNED PROCESSES (also neutralised by ``--strict-mcp-config``).
#:
#: Hook command scripts live outside this list (they are ordinary files under ``scripts/``) and are
#: discovered from the settings themselves — see :func:`_hook_command_paths`.
_FROZEN_PROJECT_CONFIG: tuple[str, ...] = (
    ".claude/settings.json",
    ".claude/settings.local.json",
    ".claude/agents",
    ".claude/skills",
    ".mcp.json",
)

#: The settings files whose ``hooks`` blocks are parsed for in-project command paths to freeze.
_HOOK_SETTINGS_FILES: tuple[str, ...] = (".claude/settings.json", ".claude/settings.local.json")

#: Environment variables handed to the sandboxed turn BY NAME (``-e NAME``, no value). docker then copies
#: the value from the CLI process's own environment, so a secret never appears in the ``docker run`` argv —
#: which any process on the host can read out of ``ps``. This is an ALLOW-LIST, not a filter: everything the
#: in-process turn used to inherit — ``DATABASE_URL``, ``SECRET_KEY``, ``TEST_DATABASE_URL``, the credential
#: store path, the Dedo channel, Qdrant/Ollama — is simply not passed. A document-writing turn needs none of
#: it, and what is not passed cannot be printed by an agent with a Bash tool.
#:
#: ``CLAUDE_CODE_OAUTH_TOKEN`` is now the ONLY way the sandbox authenticates: the ``~/.claude`` bind that
#: used to carry ``.credentials.json`` is gone. :func:`preflight` therefore fails readiness when it is
#: unset, rather than letting every Príprava turn discover it one at a time.
_PASSTHROUGH_ENV: tuple[str, ...] = (
    "CLAUDE_CODE_OAUTH_TOKEN",  # Claude MAX subscription auth (ICC never uses the direct Anthropic API)
    "IS_SANDBOX",  # parity with the backend container: how the CLI already runs today
    "DISABLE_AUTOUPDATER",  # parity: the CLI must not self-update mid-turn
    # DEV-179: by name, so docker copies them from the agent's environment (core.agent_env) — the token made to READ
    # GitHub, never the cockpit's; the cockpit sends to GitHub itself (DEV-96, DEV-173).
    "GITHUB_TOKEN",
    "GH_TOKEN",
    "LANG",
    # Charter §3(1) reaches the KB two ways and the file mount only revives one of them: the project's own
    # ``scripts/rag_query.py`` talks to Qdrant directly. Both URLs point at the docker bridge gateway, which
    # the sandbox reaches on the default bridge. Not secrets — plain service addresses.
    "QDRANT_URL",
    "OLLAMA_URL",
)

#: The shared ICC knowledge base, mounted read-only (charter §3(1)). Same path inside and out.
_KB_DIR = "/home/icc/knowledge"

#: Git identity for the sandbox, passed BY VALUE (it is not a secret) as the env vars git itself honours.
#:
#: WHY NOT MOUNT A ``.gitconfig``. Today's in-process turn takes its identity from ``/root/.gitconfig``
#: baked into the backend image (``NEX Studio Visual <studio@isnex.eu>``, ``safe.directory=*``); the sandbox sets
#: ``HOME=/home/andros``, where that file does not exist, so ``git config --global --list`` failed with
#: *"unable to read config file"* and every ``git commit`` the agent made itself died on *"Author identity
#: unknown"* — while ``GITHUB_TOKEN``/``GH_TOKEN`` were being passed in with the comment "the agent commits
#: and pushes its own work". Mounting the HOST's ``/home/andros/.gitconfig`` would fix the symptom but is
#: the wrong source twice over: the backend container does not mount it, so this module could neither stat
#: nor verify what it was about to hand over, and that file carries the host user's ``gh`` credential
#: helpers — host identity leaking into the sandbox is the direction we are closing, not opening. The env
#: vars are self-contained, need no host file to exist, and reproduce the in-process identity exactly.
#: ``safe.directory=*`` is carried through git's own ``GIT_CONFIG_*`` env protocol for parity with the
#: image's gitconfig (:func:`prepare_turn` chowns the tree to the sandbox uid, so it should never be needed
#: — it is here so a tree the chown could not reach fails on permissions, honestly, and not on a confusing
#: "dubious ownership" error).
_GIT_IDENTITY_ENV: tuple[tuple[str, str], ...] = (
    ("GIT_AUTHOR_NAME", "NEX Studio Visual"),
    ("GIT_AUTHOR_EMAIL", "studio@isnex.eu"),
    ("GIT_COMMITTER_NAME", "NEX Studio Visual"),
    ("GIT_COMMITTER_EMAIL", "studio@isnex.eu"),
    ("GIT_CONFIG_COUNT", "1"),
    ("GIT_CONFIG_KEY_0", "safe.directory"),
    ("GIT_CONFIG_VALUE_0", "*"),
)

#: Default image repository for the sandbox. It is a sibling of THIS backend image (it needs the same git /
#: gh / node tooling and the same ``claude`` symlink), tagged with the running ``APP_VERSION``. Deriving the
#: default from the version rather than pinning a literal is the fix for the failure the former Konzultácia
#: sidecar was audited for: its default named a tag that did not exist on this host, so every consult silently
#: lost its guarantee. ``BUILD_SANDBOX_IMAGE`` overrides.
_DEFAULT_IMAGE_REPO = "nex-studio-visual-backend"

#: HONEST RECORD OF WHAT IS **NOT** ISOLATED — the network. This constant is the ONE statement anybody reads
#: to learn what a build turn can still reach, so it must not read like a short, reassuring list.
#:
#: An earlier version named "the Studio API (9217), the v3 API (9207) and Traefik (80/443)" and added that
#: "Postgres, Ollama and Qdrant were NOT reachable". Audit re-measured from a container on a freshly created
#: user-defined network — the exact shape :func:`build_db.create_fenced_network` makes — and the truth is
#: categorical rather than enumerable: the bridge gateway answers on EVERY port published to ``0.0.0.0`` on
#: this host. On this machine that included SIX PostgreSQL instances (this Studio's own production database,
#: the v3 production one, UAT, two development ones and the shared platform ``nex-postgres``), Vaultwarden,
#: the NEX Manager API, Prometheus, Alertmanager and Grafana, alongside the three that used to be named.
#: None of it is a breach on its own — the sandbox is given no credential to any of them, and this was
#: equally true in STEP 1 on the default bridge, so it is not a regression — but a constant that names three
#: services and omits the databases turns an admitted limit into a reassurance, which is the failure mode
#: this module exists to avoid. It therefore states the RULE, not a sample.
#:
#: Measured in the sandbox's favour at the same time: other stacks' own networks are NOT reachable by IP
#: (``mager-inbox-postgres``, ``uat-andros-shopify-postgres`` both refused) — docker's inter-network
#: isolation holds, so what is exposed is the HOST's published surface and nothing behind it.
#:
#: There is no docker-native way to say "internet yes, host no": ``--network none`` cuts the Anthropic API
#: too (measured — the turn hangs until its timeout and produces nothing), ``--internal`` cuts all egress,
#: and a user-defined bridge still has a gateway to the host. Restricting this needs a host firewall rule in
#: the ``DOCKER-USER`` chain (drop new connections from the sandbox subnets to the host), which is an
#: infrastructure change outside this module and outside STEP 2. Until it exists, "the sandbox sees its own
#: project and its own login" is true of the FILESYSTEM only, and this constant is logged once per process
#: so nobody has to infer that from silence.
NETWORK_RESIDUAL = (
    "build sandbox network is FENCED (ICCINT-21) but not silent: outbound internet stays open because the "
    "turn cannot work without it (the Claude MAX endpoint; --network none was measured to kill the turn). "
    "Every sandboxed turn now joins its OWN docker network inside a reserved range, and a host firewall "
    "fences that range: this host's own services (ssh, mail, the rest) are dropped in INPUT, and the "
    "services docker PUBLISHES (the Studio API, Grafana, Prometheus, the PostgreSQL instances, Traefik) are "
    "dropped in DOCKER-USER — two chains, because a published port is address-translated and only the "
    "second chain ever sees it. Open on purpose: the open internet, the build's OWN network (its throwaway "
    "PostgreSQL) and two host services the turn legitimately uses, the search index (9130) and the local "
    "model (9132), matched on the port the sandbox ASKED for since publishing rewrites it. Measured here on "
    "24.08.2026 from a container on such a network: the Studio API, ssh and the host PostgreSQL time out; "
    "Qdrant and Ollama answer 200; api.anthropic.com answers; the build's own database answers. "
    "WHAT IS STILL NOT GUARANTEED FROM IN HERE: the engine does NOT verify the fence at runtime — it cannot "
    "read the host's firewall from inside a container. The rule is re-applied by a host timer every minute "
    "(nex-sandbox-firewall.timer), because docker rewrites its chains on every daemon restart and a "
    "protection that vanishes quietly is worse than none. Verify with: docker run --rm --network <a "
    "sandbox network> … and try a blocked port."
)
_network_residual_logged = False

#: stderr signatures meaning the SANDBOX itself could not run (docker CLI/daemon/image/mount problem) — as
#: opposed to ``claude`` running inside a healthy sandbox and failing. The distinction decides which error
#: type the turn raises, and therefore what the operator is told.
_UNAVAILABLE_RE = re.compile(
    r"(cannot connect to the docker daemon"
    r"|is the docker daemon running"
    r"|permission denied while trying to connect to the docker daemon"
    r"|/var/run/docker\.sock"
    r"|unable to find image"
    r"|no such image"
    r"|pull access denied"
    r"|bind source path does not exist"
    r"|invalid mount config)",
    re.IGNORECASE,
)

#: Appended to every unavailability error. An operator who cannot start the sandbox has exactly two correct
#: moves, and the message names both rather than leaving them to be guessed.
_REMEDIATION = (
    "Build the sandbox image (or point BUILD_SANDBOX_IMAGE at an existing tag). If builds must not wait, "
    "set BUILD_SANDBOX=0 — that is a DELIBERATE choice to run Príprava/Návrh/Programovanie as backend "
    "subprocesses again, "
    "with /opt/customers, /opt/uat, /opt/infra and the docker socket in reach."
)

#: Values of ``BUILD_SANDBOX`` that switch the isolation OFF. The empty string is deliberately NOT among
#: them: ``BUILD_SANDBOX=`` means "mentioned but not set", which the compose idioms ``BUILD_SANDBOX=${BUILD_SANDBOX}``
#: (unexported variable) and ``environment: - BUILD_SANDBOX`` both produce, and a variable somebody ADDS to a
#: config and leaves blank must never be the one that disables a security boundary. Unset and empty are the
#: same statement and both mean ON.
_OFF_VALUES: tuple[str, ...] = ("0", "false", "no", "off")


class BuildSandboxUnavailable(ClaudeAgentError):
    """The build sandbox could not be launched (no docker CLI, daemon unreachable, image or bind absent).

    THIS IS RAISED, NOT SWALLOWED — the deliberate difference from the former Konzultácia sidecar.
    A Konzultácia that lost its sidecar degraded to an in-process turn that is still read-only by tool
    profile, so the fallback costs defence-in-depth and nothing else. A BUILD turn that loses its sandbox
    degrades to an unrestricted Bash tool inside a container mounting every customer's production tree: the
    fallback IS the exposure this module exists to remove, so taking it automatically would quietly undo the
    change while every surface reported success. The turn therefore fails, loudly and with remediation, and
    :func:`sandbox_enabled` is the one way back to a subprocess — a switch somebody has to throw on purpose.

    A ``ClaudeAgentError`` subclass so the orchestrator's existing failure handling reports it as a failed
    turn rather than an uncaught exception. Its message does not match the transient-retry pattern, so the
    turn fails fast instead of retrying a precondition that cannot fix itself.
    """


def sandbox_enabled() -> bool:
    """Whether the sandboxed phases' turns route through the sandbox. Default ON — and EMPTY still means ON.

    ``BUILD_SANDBOX=0``/``false``/``no``/``off`` sends them back to the in-process subprocess. Read from the
    environment at TURN time, not cached at import, so the switch takes effect without restarting the
    backend — when a build must not wait for a fix, that is the lever, and throwing it is a visible act
    rather than a silent fallback. See :data:`_OFF_VALUES` for why an empty value is not a switch-off.
    """
    return os.environ.get("BUILD_SANDBOX", "1").strip().lower() not in _OFF_VALUES


def phase_uses_sandbox(stage: Optional[str]) -> bool:
    """Whether ``stage`` is one of the phases whose build turns are isolated (:data:`SANDBOXED_PHASES`).

    Unknown / missing phase → ``False``: an unrecognised caller keeps today's behaviour instead of being
    silently routed somewhere it was never tested. Verifikácia answers ``False`` by construction — the one phase
    that genuinely needs Docker (Vizuál joined the sandbox in ICCINT-20, :data:`SANDBOXED_PHASES` says why).

    A ``False`` here is only ever safe when every dispatch actually PASSES its phase. It did not: the audit
    found ``_plan_pass_once`` — the turn behind every task-plan pass in BOTH Príprava and Návrh — omitting
    ``stage=``, so this function answered ``False`` for a phase that is in the list and the whole generation
    ran unisolated with nothing logged. ``tests/test_build_sandbox.py`` now walks the orchestrator's AST and
    fails if any ``invoke_claude`` call site omits the argument, because a default that means "keep the
    dangerous behaviour" needs the call sites checked by a machine, not by reading.
    """
    return isinstance(stage, str) and stage.strip().lower() in SANDBOXED_PHASES


def sandbox_image() -> str:
    """The image the sandbox runs — ``BUILD_SANDBOX_IMAGE`` if set, else this backend's own version tag."""
    return settings.build_sandbox_image or f"{_DEFAULT_IMAGE_REPO}:v{settings.app_version}"


def turn_token() -> str:
    """The random suffix EVERY docker object of one turn shares — container, database, network.

    One token per turn rather than one per object, so a leak is traceable: everything stamped with it was
    created by the same dispatch, and two builds running at the same moment cannot collide on any of the
    three names (:func:`container_name`, :func:`build_db.container_name`, :func:`build_db.network_name`).
    """
    return uuid4().hex[:12]


def container_name(project_slug: str, token: str) -> str:
    """A unique, greppable name per turn, so a container left behind by a timeout can be found and reaped.

    The slug is IN the name on purpose: ``docker ps | grep <slug>`` is how an operator answers "is anything
    still running for this project", and a name made only of hex answers nothing.
    """
    return f"nex-build-{project_slug}-{token}"


def looks_unavailable(stderr_text: str) -> bool:
    """Whether ``stderr`` says the SANDBOX could not start (vs. ``claude`` failing inside a healthy one)."""
    return bool(_UNAVAILABLE_RE.search(stderr_text or ""))


def unavailable(detail: str) -> BuildSandboxUnavailable:
    """Build the loud, actionable unavailability error (never a quiet downgrade)."""
    return BuildSandboxUnavailable(f"{_SANDBOX_LABEL} could not start: {detail} — {_REMEDIATION}")


# --------------------------------------------------------------------------------------------------------
# The one piece of ``~/.claude`` a turn genuinely needs: its own session transcript
# --------------------------------------------------------------------------------------------------------


def session_dir_name(container_project_dir: str) -> str:
    """The ``~/.claude/projects/<name>`` directory ``claude`` keeps THIS project's transcripts in.

    The CLI derives it from the cwd by replacing every non-alphanumeric character with ``-``, so
    ``/opt/projects/acme`` → ``-opt-projects-acme``. Verified against the live host (``-opt-projects-nex-
    productcatalogs``, ``-opt-emcenter-web-src``, …) AND end-to-end in a real sandboxed turn: a first turn
    created its transcript inside exactly this directory and a second turn ``--resume``d it with nothing
    else from ``~/.claude`` mounted.

    Binding this ONE directory instead of the whole config dir is what makes the tmpfs HOME possible: the
    sandbox keeps ``--resume`` and loses 22 other projects' transcripts and ``history.jsonl`` with it.
    """
    return re.sub(r"[^A-Za-z0-9]", "-", container_project_dir)


def _host_session_dir(container_project_dir: str) -> str:
    """HOST path of this project's transcript directory (created/chowned by :func:`prepare_turn`)."""
    return os.path.join(_CLAUDE_HOME_DIR, "projects", session_dir_name(container_project_dir))


# --------------------------------------------------------------------------------------------------------
# Per-turn preparation — ownership. The sandbox is uid 1000; the in-process turns are root.
# --------------------------------------------------------------------------------------------------------


def _chown_tree_sync(root: str, *, uid: int, gid: int) -> tuple[int, list[str], list[str]]:
    """``chown -R`` in pure Python; returns ``(changed, could_not_change, multiply_linked_files_skipped)``.

    Symlinks are chowned with ``lchown`` (never followed — following one would let a link inside the project
    redirect the chown at an arbitrary host path).

    A HARD LINK IS NOT A SYMLINK AND ``lchown`` DOES NOT SAVE US FROM IT. ``lchown`` closes the symlink case
    completely, and the third mount-list guarantee — "the sandbox sees its own project and nothing else" —
    is closed by the mount list for everything a path can express. A hard link is neither: it is a second
    directory entry for an inode that may live anywhere on the same filesystem, indistinguishable from an
    ordinary file by ``lstat`` except for ``st_nlink``. ``/opt/projects``, ``/opt/customers``, ``/opt/uat``
    and ``/opt/infra`` are all one device here (66306, verified), so a link planted in a project tree exposes
    a file outside the mount roots — and audit showed this step made it WORSE than passive: chowning that
    entry hands the sandbox uid ownership of a foreign, previously root-only inode, i.e. the preparation
    step grants the write it was meant to scope. (Planting it needs the docker socket, so it is a VIZUÁL /
    VERIFIKÁCIA turn's reach, not the sandbox's own — but that is precisely the STEP 1 pattern of a file
    placed for a later privileged turn, and the answer there was the same: refuse it structurally.)

    So a regular file with ``st_nlink > 1`` is SKIPPED and REPORTED, never chowned — UNLESS every one of its links
    lies in this same tree (DEV-923): then it names nothing the sandbox does not already reach, and it is handed over
    like any file. esbuild installs one binary under two names inside ``node_modules``; refusing that logged 565
    ERROR lines in ten days, among which a real link outward would drown. Directories always carry ``st_nlink > 1``
    (``.`` and every child's ``..``) and are unaffected; a project with a link outward (``git clone --local`` shares
    object files this way) loses only the re-owning of those files, which the caller says out loud so a later
    permission error has a name.

    A single failure never aborts the walk, but it is NOT swallowed either: the caller reports it. Changing
    the owner of somebody else's file needs ``CAP_CHOWN``, which the backend container has (it runs as root)
    — a deployment where it does not is one where the sandbox is about to fail on file permissions, and the
    operator has to hear that from the preparation step rather than from a confused agent.
    """
    changed = 0
    failed: list[str] = []
    linked: list[str] = []

    paths = [root]
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        paths.extend(os.path.join(dirpath, name) for name in dirnames + filenames)

    # DEV-923: how many names each multiply-linked file has in this tree — all of them here means none outside.
    names_here: Counter[tuple[int, int]] = Counter()
    for path in paths:
        try:
            st = os.lstat(path)
        except OSError:
            continue  # the pass below meets it again and reports it
        if stat.S_ISREG(st.st_mode) and st.st_nlink > 1:
            names_here[(st.st_dev, st.st_ino)] += 1

    def _one(path: str) -> None:
        nonlocal changed
        try:
            st = os.lstat(path)
            if stat.S_ISREG(st.st_mode) and st.st_nlink > 1 and st.st_nlink > names_here[(st.st_dev, st.st_ino)]:
                linked.append(path)
                return
            if st.st_uid == uid and st.st_gid == gid:
                return
            os.lchown(path, uid, gid)
            changed += 1
        except OSError as exc:  # a single unreachable path must not abort the whole preparation
            logger.debug("build sandbox: could not chown %s (%s)", path, exc)
            failed.append(path)

    for path in paths:
        _one(path)
    return changed, failed, linked


async def prepare_turn(project_slug: str) -> None:
    """Make the project and its transcript directory OWNED BY the sandbox uid, before the container starts.

    WHY THIS EXISTS AT ALL. Every turn so far ran as ROOT inside the backend container, so the artefacts it
    left behind are root-owned: ``~/.claude/projects/-opt-projects-<slug>/*.jsonl`` (mode 0600, so uid 1000
    cannot even READ it) and, on live projects, files inside the project itself — audit found
    ``nex-productcatalogs/docs/specs/versions/v0.1.0/specification.md`` root:644 and
    ``.claude/wip-actions.log`` root:644. The sandbox runs as uid 1000. Without this step:

      * ``--resume`` of a warm session dies with *"No conversation found with session ID"* — reproduced
        live, and a fresh session in the same root-owned directory returned an answer while silently
        writing NO transcript, so the NEXT turn fails again;
      * the ``Write``/``Edit`` tools hit ``EACCES`` on exactly the Špecifikácia the phase exists to update
        (in-place ``open(path,"w")`` fails; only delete-and-recreate works, because the parent dir is
        writable) — so the agent either reports a framework issue or works around it with ``rm``.

    It is deliberately AUTOMATIC and per-turn rather than a deployment migration script: the mixed-ownership
    state does not only come from the past, it is RE-CREATED whenever something outside the sandbox writes into
    the same session directory or project: Verifikácia (still root, by design) and the engine itself — its own
    commits, e.g. the release notes it writes at a deploy (06.11.2026, NEX Manager v1.5.4).
    A migration would fix the projects that exist today and be wrong again by the next Programovanie turn.

    Creating the transcript directory is part of the job: ``--mount`` (correctly) REFUSES a source that does
    not exist, so a brand-new project would otherwise report the sandbox as unavailable on its very first
    turn.

    Raises:
        BuildSandboxUnavailable: the transcript directory could not be created — the sandbox cannot start
            without it, and a turn that cannot establish its boundary must fail loudly, never fall back.
    """
    from backend.services.claude_agent import PROJECTS_ROOT

    # The slug is validated HERE too, not only in :func:`build_run_argv`: preparation runs FIRST, and it
    # creates directories and changes ownership. A ``..`` reaching this far would compose a nonsense
    # transcript directory before the mount composer ever got the chance to refuse it.
    try:
        sandbox_paths.validate_project_slug(project_slug, sandbox=_SANDBOX_LABEL)
    except sandbox_paths.SandboxPathError as exc:
        raise BuildSandboxUnavailable(str(exc)) from exc

    # The chown targets are the BACKEND's own view of the paths (that is what this process can reach); the
    # host translation is only ever needed for a ``--mount`` source, which the daemon resolves.
    container_project_dir = str(PROJECTS_ROOT / project_slug)
    session_dir = _host_session_dir(container_project_dir)

    def _prepare() -> tuple[int, list[str], list[str]]:
        try:
            os.makedirs(session_dir, exist_ok=True)
        except OSError as exc:
            raise unavailable(f"cannot create the session transcript dir {session_dir} ({exc})") from exc
        sessions, session_failures, session_links = _chown_tree_sync(session_dir, uid=_SANDBOX_UID, gid=_SANDBOX_GID)
        # The project tree may legitimately be absent (a dry-run workspace); the mount then fails and is
        # classified as unavailable, which is the honest answer — do not invent a directory here.
        if os.path.isdir(container_project_dir):
            # DEV-573: the Staviteľ keeps its working copies in private/ (DEV-443) — out of git before it can write any.
            from backend.services import project_files  # local — project_files is a leaf the sandbox need not load

            project_files.keep_private_out(container_project_dir)
        project, project_failures, project_links = (
            _chown_tree_sync(container_project_dir, uid=_SANDBOX_UID, gid=_SANDBOX_GID)
            if os.path.isdir(container_project_dir)
            else (0, [], [])
        )
        return sessions + project, session_failures + project_failures, session_links + project_links

    # os.walk over a project tree is blocking I/O; keep it off the event loop.
    changed, failures, multiply_linked = await asyncio.to_thread(_prepare)
    if changed:
        logger.info(
            "build sandbox: re-owned %d path(s) to %s for %s — root-owned leftovers from the non-sandboxed "
            "phases are unreadable/unwritable to the sandbox uid",
            changed,
            _SANDBOX_USER,
            project_slug,
        )
    if failures:
        # Not fatal (the turn may never touch those files), but never silent: this is the exact shape of
        # the failure the step exists to prevent, and the agent's error message for it ("No conversation
        # found", "Permission denied") names none of the cause.
        logger.warning(
            "build sandbox: %d path(s) for %s could NOT be re-owned to %s (e.g. %s) — a sandboxed turn that "
            "touches them will fail on permissions, and --resume will fail if a transcript is among them. "
            "The backend needs CAP_CHOWN (it runs as root in the deployed container) for this to work.",
            len(failures),
            project_slug,
            _SANDBOX_USER,
            ", ".join(failures[:3]),
        )
    if multiply_linked:
        # A boundary event, not housekeeping: every one of these is a second name for an inode that may sit
        # outside the mount roots, on a tree the sandbox is not supposed to reach. Not chowned (that would
        # HAND it over), and named here because nothing else in the pipeline would ever mention it.
        logger.error(
            "build sandbox: %d file(s) in %s have more than one hard link (e.g. %s) — NOT re-owned. A hard "
            "link is a second directory entry for an inode that can live anywhere on the same filesystem "
            "(/opt/projects, /opt/customers, /opt/uat and /opt/infra share one here), so the mount list does "
            "not bound it and chowning it would give the sandbox uid a file outside its roots. Check where "
            "these point (ls -li) before the next turn; a legitimate cause is a local git clone sharing "
            "objects.",
            len(multiply_linked),
            project_slug,
            ", ".join(multiply_linked[:3]),
        )


# --------------------------------------------------------------------------------------------------------
# The argv — the mount list IS the guarantee
# --------------------------------------------------------------------------------------------------------


def _hook_command_paths(host_project_dir: str) -> list[str]:
    """Project-relative paths of every hook COMMAND the project settings point at inside the project.

    A frozen ``settings.json`` is worth nothing if the script it names stays writable: the agent would just
    edit ``scripts/hook_rag_reindex.sh`` instead, and the next root turn would run the edit. The command is
    a shell string (``/opt/projects/<slug>/scripts/hook_rag_reindex.sh``, possibly with arguments), so the
    first token is taken with :func:`shlex.split`; a command that resolves OUTSIDE the project is ignored,
    because the sandbox cannot reach it in the first place.

    Malformed or unreadable settings are ignored rather than fatal — a project with a broken settings file
    is a project problem, and refusing to start the sandbox over it would be the wrong trade.
    """
    found: list[str] = []
    for rel_settings in _HOOK_SETTINGS_FILES:
        path = os.path.join(host_project_dir, rel_settings)
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            continue
        hooks = data.get("hooks") if isinstance(data, dict) else None
        if not isinstance(hooks, dict):
            continue
        for matchers in hooks.values():
            if not isinstance(matchers, list):
                continue
            for matcher in matchers:
                entries = matcher.get("hooks") if isinstance(matcher, dict) else None
                if not isinstance(entries, list):
                    continue
                for entry in entries:
                    if not isinstance(entry, dict) or entry.get("type") != "command":
                        continue
                    command = entry.get("command")
                    if not isinstance(command, str) or not command.strip():
                        continue
                    try:
                        first = shlex.split(command)[0]
                    except (ValueError, IndexError):
                        continue
                    candidate = first if os.path.isabs(first) else os.path.join(host_project_dir, first)
                    real = os.path.realpath(candidate)
                    root = os.path.realpath(host_project_dir)
                    if not real.startswith(root + os.sep) or not os.path.isfile(real):
                        continue
                    rel = os.path.relpath(real, root)
                    if rel not in found:
                        found.append(rel)
    return found


def frozen_project_paths(host_project_dir: str) -> list[str]:
    """Every project-relative path re-mounted READ-ONLY over the read-write project bind, in a stable order.

    Only paths that EXIST are returned: ``--mount`` refuses an absent source, and inventing the file would
    write into the customer's repository. The two that can therefore be CREATED by a sandboxed turn —
    ``settings.local.json`` and ``.mcp.json`` — are neutralised on the loading side instead, by the
    ``--setting-sources user,project`` / ``--strict-mcp-config`` flags every turn carries.

    Entries already contained in a frozen DIRECTORY (e.g. a hook script under ``.claude/agents/``) are
    dropped: docker would accept the nested mount, but a mount list with redundant entries is a mount list
    nobody can check by eye.
    """
    present = [rel for rel in _FROZEN_PROJECT_CONFIG if os.path.exists(os.path.join(host_project_dir, rel))]
    dirs = [rel for rel in present if os.path.isdir(os.path.join(host_project_dir, rel))]
    for rel in _hook_command_paths(host_project_dir):
        if any(rel == d or rel.startswith(d + os.sep) for d in dirs):
            continue
        if rel not in present:
            present.append(rel)
    return present


def _host_project_dir(project_slug: str) -> tuple[str, str]:
    """``(in-container project dir, HOST project dir)`` — validated, translated and containment-asserted.

    The three guards run together and in this order at EVERY entry point that turns a slug into a path, so
    no caller can acquire a widened one by taking a different door (the mount composer and the database
    planner are two such doors today).

    Raises:
        BuildSandboxUnavailable: unsafe slug, or a host path that is unmappable or escapes the roots.
    """
    try:
        sandbox_paths.validate_project_slug(project_slug, sandbox=_SANDBOX_LABEL)
        # Import here rather than at module scope: ``claude_agent`` imports this module lazily for the same
        # reason (a cycle), and tests monkeypatch ``claude_agent.PROJECTS_ROOT``, which a module-level
        # ``from … import PROJECTS_ROOT`` would freeze at import time.
        from backend.services.claude_agent import PROJECTS_ROOT

        container_project_dir = str(PROJECTS_ROOT / project_slug)
        host_project_dir = sandbox_paths.container_to_host(
            container_project_dir, _CONTAINER_TO_HOST_PREFIX, sandbox=_SANDBOX_LABEL
        )
        sandbox_paths.assert_host_source_contained(host_project_dir, _CONTAINER_TO_HOST_PREFIX, sandbox=_SANDBOX_LABEL)
    except sandbox_paths.SandboxPathError as exc:
        raise BuildSandboxUnavailable(str(exc)) from exc
    return container_project_dir, host_project_dir


def plan_turn_database(*, project_slug: str, stage: Optional[str], token: str) -> Optional["build_db.BuildDatabase"]:
    """What database THIS turn gets, or ``None`` for a phase that needs none. Decides; starts nothing.

    Keyed on the phase for the same reason the sandbox itself is (:func:`phase_uses_sandbox`): only
    Programovanie runs a test suite, and a database nobody queries is a container nobody reaps.

    Raises:
        BuildSandboxUnavailable: the slug/path guards refused.
        build_db.UnsupportedProjectService: the project needs a supporting service the engine cannot supply.
    """
    from backend.services import build_db  # local import — cycle (build_db imports claude_agent)

    if not build_db.phase_needs_database(stage):
        return None
    _container_dir, host_project_dir = _host_project_dir(project_slug)
    return build_db.plan_database(slug=project_slug, host_project_dir=host_project_dir, token=token)


def build_run_argv(
    *,
    project_slug: str,
    container_name: str,
    claude_argv: list[str],
    database: Optional["build_db.BuildDatabase"] = None,
    network: Optional[str] = None,
    project_docs: Optional[str] = None,
    labels: Sequence[str] = (),
) -> list[str]:
    """Compose the EXACT ``docker run`` argv for a sandboxed build turn. The mount list IS the guarantee.

    ``claude_argv`` is the full ``["claude", …]`` from :func:`claude_agent.build_claude_argv`; the leading
    ``"claude"`` is dropped because ``--entrypoint claude`` supplies it, and the rest is appended after the
    image. The per-turn flags are therefore byte-identical to the in-process turn — sandbox and subprocess
    differ in transport and in nothing else, including streaming.

    PRESENT, and each for a reason:
      * ``--rm`` + ``--name`` — ephemeral, and findable so a hung container can be killed and reaped;
      * ``--user 1000:1000`` — unprivileged, never root, and the owner of the project tree;
      * ``--cap-drop=ALL`` + ``--security-opt no-new-privileges`` — an unprivileged uid needs no capability
        to run node/git/claude (measured: ``CapEff: 0000000000000000`` and the turn is unaffected), and a
        setuid binary inside the image must not become a way back up;
      * a **tmpfs HOME** — nothing the CLI writes to ``~`` survives the turn, and the shared host
        ``~/.claude`` (user settings, hooks, every other project's transcripts) is simply not there;
      * this project's transcript dir, **READ-WRITE**, at its normal path — the one piece of ``~/.claude``
        a turn needs, so ``--resume`` keeps working;
      * the project bind, **READ-WRITE** — the one deliberate difference from the read-only Konzultácia
        sidecar: a build has to write. It is mounted at the SAME in-container path the backend drives claude
        with (``/opt/projects/<slug>``), so ``--resume``, ``cwd`` and every relative path resolve exactly as
        they did as a subprocess. The slug is validated and the resolved source containment-asserted BEFORE
        any mount is composed, so a ``..`` can never widen it;
      * on top of it, **READ-ONLY re-mounts of every file that decides what a later privileged turn
        executes** (:func:`frozen_project_paths`) — settings, agent deny profiles, skills, MCP config and
        the hook scripts those settings name;
      * ``~/.local`` read-only (the ``claude`` binary itself, which this image does not bundle);
      * **only when ``project_docs`` is given (DEV-413)**: the turn's COPY of the other projects' documentation
        (:func:`project_docs.snapshot` — ``README.md`` and ``.md`` under ``docs/``, nothing else of them) READ-ONLY
        at :data:`project_docs.CONTAINER_DIR`, so a project that stands on another one reads it instead of asking
        the Manažér to attach it. A copy, not the projects: their code, configuration and attachments stay out;
      * ``-w`` the project — cwd = project, as in-process;
      * **only when a ``database`` is given (Programovanie, STEP 2)**: ``--network`` the per-build network
        and ``DATABASE_URL`` pointing at the throwaway PostgreSQL on it. That pair is the whole reason
        Programovanie can be in here at all — it replaces the docker socket the phase used to need, and
        it is what makes "no broker to the daemon" an option rather than a slogan.

    ABSENT, and this is the point — asserted by the tests so a future addition turns them red: NO
    ``/var/run/docker.sock``, NO ``/opt/customers``, NO ``/opt/uat``, NO ``/opt/infra``, NO
    ``/home/icc/knowledge``, NO credentials store, NO shared ``~/.claude``. The mount list is IDENTICAL for
    all three sandboxed phases: Programovanie gets a network and one environment variable more, and not one
    path more. On the FILESYSTEM the sandbox sees its own project, its own transcript and its own binary — and,
    read-only, the knowledge base and a copy of the other projects' documentation —
    the network is a different question and :data:`NETWORK_RESIDUAL` answers it honestly.

    WHY ``DATABASE_URL`` IS PASSED BY VALUE when every other variable is passed BY NAME. The by-name rule
    exists so a secret never lands in an argv that any process can read out of ``ps``. Here the rule would
    invert its own purpose: ``-e DATABASE_URL`` copies the value from the docker CLI's OWN environment,
    which is the backend's — and the backend's ``DATABASE_URL`` is the NEX Studio production database. The
    day an override stops being applied, by-name hands the agent that URL instead of failing; by-value can
    only ever hand it the string composed here. What is exposed in exchange is a random password to an empty
    database that lives on a private network for the length of one turn and is destroyed with it — and the
    agent is given that password anyway, in this very variable.

    Raises:
        BuildSandboxUnavailable: unsafe slug, unmappable/escaping host path, a ``project_docs`` that is not a turn's
            copy, or a malformed claude argv.
    """
    container_project_dir, host_project_dir = _host_project_dir(project_slug)
    from backend.services import conversation_images  # local — through Poradca's attachments it reaches claude_agent
    from backend.services import project_docs as project_docs_service  # local — it imports claude_agent lazily too

    if project_docs is not None and not project_docs_service.is_snapshot(project_docs):
        raise BuildSandboxUnavailable(f"{_SANDBOX_LABEL}: {project_docs!r} is not a turn's copy of project docs")

    if not claude_argv or not claude_argv[0]:
        raise BuildSandboxUnavailable(f"{_SANDBOX_LABEL}: unexpected claude argv (empty)")
    entrypoint_args = claude_argv[1:]

    session_dir = _host_session_dir(container_project_dir)
    container_session_dir = os.path.join(_SANDBOX_CLAUDE_DIR, "projects", session_dir_name(container_project_dir))

    argv = [
        "docker",
        "run",
        "--rm",
        "--name",
        container_name,
        # DEV-577: the turn outlives an update of NEX Studio Visual — the labels are how the next backend finds it
        # (:mod:`turn_survival`), and a signal the docker-run CLIENT gets as the backend stops is not passed on.
        *labels,
        "--sig-proxy=false",
        "--user",
        _SANDBOX_USER,
        # STEP 2: Programovanie joins the per-build network its throwaway PostgreSQL is alone on, so the
        # database resolves by the project's own compose service name through docker's embedded DNS. A
        # user-defined bridge keeps outbound internet (the Claude MAX endpoint, npm/pip, gh) and keeps the
        # Qdrant/Ollama gateway reachable — both measured on this host. Príprava/Návrh pass no database and
        # stay on the default bridge, byte-identical to STEP 1.
        # ICCINT-21: EVERY sandboxed turn joins a network inside the fenced range — the one the database
        # lives on when there is a database, its own otherwise. Before this, the three phases without a
        # database sat on docker's DEFAULT bridge, which also carries CI runners and other stacks' web
        # containers and therefore cannot be fenced as a whole.
        *(["--network", network] if network else []),
        # ICCINT-34: the sandbox runs on THIS backend's image (it needs the same git / gh / node tooling), and
        # an image carries its HEALTHCHECK with it. That check runs ``backend.scripts.healthcheck``, which does
        # not exist here — the working dir is the customer's project — so every build container spent its whole
        # life reporting "unhealthy" every few seconds. Nothing acted on it, but ``docker ps`` during a build
        # told anyone looking that the build was sick, and a future "unhealthy container" alert would have
        # fired on every turn. A liveness probe belongs to a long-running service, not to a one-shot turn that
        # dies with its work.
        "--no-healthcheck",
        # Nothing in a document-writing turn needs a capability, and no setuid binary may hand one back.
        "--cap-drop=ALL",
        "--security-opt",
        "no-new-privileges",
        # HOME is EPHEMERAL. The audited version bind-mounted the host's ~/.claude here, writable, which
        # gave a Návrh turn write access to the hooks a later ROOT turn executes and read access to every
        # other project's transcripts. tmpfs removes both without removing anything a turn uses.
        "--mount",
        f"type=tmpfs,destination={_SANDBOX_HOME},tmpfs-mode={_HOME_TMPFS_MODE}",
        # …and back into it, the ONE directory the turn genuinely needs from the config dir: its own
        # transcripts, so --resume of the warm (project, ai_agent) session still works. Created and chowned
        # to this uid by ``prepare_turn`` — the previous, root-owned state made --resume fail outright.
        "--mount",
        f"type=bind,source={session_dir},target={container_session_dir}",
        # The project — READ-WRITE (a build writes). ``--mount`` rather than ``-v`` on purpose: ``-v``
        # CREATES a missing source as an empty root-owned host dir, so a wrong path would mount an EMPTY
        # project and the agent would confidently build nothing. ``--mount`` refuses instead, and the
        # refusal is classified as unavailability — an honest failure rather than a silent lie.
        "--mount",
        f"type=bind,source={host_project_dir},target={container_project_dir}",
        # The shared ICC knowledge base — READ-ONLY (Director decision 23.08.2026). Charter §3(1) sends the
        # agent here for standards, decisions and past lessons; §3(3) would have it write back, and that
        # half stays refused by the kernel on purpose. Same in-container path as the backend uses, so a
        # path the agent read in an earlier phase still resolves.
        "--mount",
        f"type=bind,source={_KB_DIR},target={_KB_DIR},readonly",
    ]
    # …and the read-only re-deploy of everything in the project that governs a later, PRIVILEGED turn.
    # Kernel-refused both ways: writing gives EROFS, deleting-and-recreating gives EBUSY (both measured).
    for rel in frozen_project_paths(host_project_dir):
        frozen_source = os.path.join(host_project_dir, rel)
        frozen_target = os.path.join(container_project_dir, rel)
        argv += ["--mount", f"type=bind,source={frozen_source},target={frozen_target},readonly"]
    if project_docs is not None:
        # DEV-413: the other projects' documentation — a COPY of the files the Projektant's tool reads, READ-ONLY.
        argv += [
            "--mount",
            f"type=bind,source={project_docs},target={project_docs_service.CONTAINER_DIR},readonly",
        ]
    # DEV-534: the screenshots the Manažér pasted into the conversation — the project's own, READ-ONLY, at the path the
    # turn's note names. Only when there are any (``--mount`` refuses an absent source).
    argv += conversation_images.mount_args(project_slug)
    argv += [
        # The claude binary the image does not bundle — read-only: run it, never replace it.
        "--mount",
        f"type=bind,source={_CLAUDE_BIN_DIR},target={_CLAUDE_BIN_DIR},readonly",
        "-e",
        f"HOME={_SANDBOX_HOME}",
        "-e",
        f"CLAUDE_CONFIG_DIR={_SANDBOX_CLAUDE_DIR}",
    ]
    for name, value in _GIT_IDENTITY_ENV:
        argv += ["-e", f"{name}={value}"]
    for name in _PASSTHROUGH_ENV:
        # ``-e NAME`` with no ``=`` — docker copies the value from its own environment, so the value never
        # lands in the argv (and therefore never in ``ps``). An unset name is simply not passed.
        argv += ["-e", name]
    if database is not None:
        # BY VALUE, deliberately — the docstring argues why by-name would be the dangerous option here.
        argv += ["-e", f"DATABASE_URL={database.url}"]
        if database.test_url:
            # DEV-209: the same database, as the project's test runner asks for it — by value for the same reason.
            from backend.services.uat_provisioner import TEST_DATABASE_ENV_KEY

            argv += ["-e", f"{TEST_DATABASE_ENV_KEY}={database.test_url}"]
    argv += [
        "-w",
        container_project_dir,
        "--entrypoint",
        "claude",
        sandbox_image(),
        *entrypoint_args,
    ]
    return argv


def log_network_residual_once() -> None:
    """Say ONCE per process what the sandbox does NOT isolate. Called from the first sandboxed dispatch.

    Modelled on the former Konzultácia sidecar's egress note: a guarantee that is not implemented is
    stated out loud, not left to be discovered by whoever reads the argv closely enough.
    """
    global _network_residual_logged
    if not _network_residual_logged:
        logger.info(NETWORK_RESIDUAL)
        _network_residual_logged = True


async def reap_container(name: str) -> None:
    """Best-effort ``docker rm -f`` so a timed-out sandbox never leaks.

    ``--rm`` reaps a clean exit; after a timeout the docker-run CLIENT is killed while the container keeps
    running, so it has to be removed explicitly. Idempotent and never raises — cleanup must not mask the
    error that triggered it, nor hang the dispatch.
    """
    try:
        killer = await asyncio.create_subprocess_exec(
            "docker",
            "rm",
            "-f",
            "-v",  # DEV-172: with its unnamed volumes — an image that declares VOLUME leaves one otherwise
            name,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await asyncio.wait_for(killer.wait(), timeout=10)
    except (asyncio.TimeoutError, OSError):
        pass


# --------------------------------------------------------------------------------------------------------
# Readiness — enabled by default, so an unsatisfiable precondition must be visible BEFORE the first build
# --------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class SandboxStatus:
    """Whether a build sandbox could actually run right now, and if not, exactly which precondition is unmet.

    ``problems`` are operator-facing English strings naming the missing thing, never a vague "unhealthy".
    """

    enabled: bool
    ready: bool
    image: str
    problems: tuple[str, ...] = ()

    def as_dict(self) -> dict:
        return {
            "enabled": self.enabled,
            "ready": self.ready,
            "image": self.image,
            "problems": list(self.problems),
            "phases": list(SANDBOXED_PHASES),
            # Published, not asserted: a boundary that is NOT in effect must be readable from the health
            # payload rather than inferred from the absence of an alarm.
            "network_residual": NETWORK_RESIDUAL,
        }


#: DEV-179 — what readiness says when the agent would get no GitHub token at all.
NO_READING_TOKEN = (
    "AGENT_GITHUB_TOKEN is not set — the agent gets no GitHub token: it cannot read CI results or fetch from GitHub "
    "(the cockpit's own token is never handed to it, DEV-179)"
)


def preflight() -> SandboxStatus:
    """Probe the sandbox's hard preconditions (docker CLI, image, auth token, claude binary). Never raises.

    Cheap and synchronous; called once at startup. It is not a substitute for the per-turn failure — it
    exists so the operator learns the image is missing at boot rather than when the first Príprava turn
    stops, which is the difference between a five-minute fix and a stalled build.
    """
    enabled = sandbox_enabled()
    image = sandbox_image()
    if not enabled:
        return SandboxStatus(
            enabled=False,
            ready=False,
            image=image,
            problems=(
                "BUILD_SANDBOX is switched off — Príprava/Návrh/Programovanie run as backend subprocesses, "
                "with "
                "/opt/customers, /opt/uat, /opt/infra and the docker socket in reach",
            ),
        )
    problems: list[str] = []
    if shutil.which("docker") is None:
        return SandboxStatus(
            enabled=True,
            ready=False,
            image=image,
            problems=("docker CLI is not on PATH — the build sandbox cannot be launched at all",),
        )
    try:
        proc = subprocess.run(
            ["docker", "image", "inspect", "--format", "{{.Id}}", image],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return SandboxStatus(
            enabled=True,
            ready=False,
            image=image,
            problems=(f"docker image inspect {image} could not be run ({exc}) — readiness is unknown",),
        )
    if proc.returncode != 0:
        detail = (proc.stderr or "").strip().splitlines()
        problems.append(
            f"build sandbox image {image!r} is not available on this host "
            f"({detail[-1] if detail else 'no detail'}) — every sandboxed build turn will FAIL. {_REMEDIATION}"
        )
    # The tmpfs HOME means the sandbox no longer inherits ``~/.claude/.credentials.json``: the subscription
    # token in the environment is now the ONLY way it authenticates. Unset = every turn fails at the CLI,
    # so it is a readiness problem, not a surprise for the first Príprava turn to discover.
    if not os.environ.get("CLAUDE_CODE_OAUTH_TOKEN", "").strip():
        problems.append(
            "CLAUDE_CODE_OAUTH_TOKEN is not set — the sandbox has an ephemeral HOME and no mounted "
            "~/.claude/.credentials.json, so the Claude MAX subscription token in the environment is the "
            "only authentication it has; every sandboxed build turn would start unauthenticated"
        )
    if not os.environ.get("AGENT_GITHUB_TOKEN", "").strip():
        problems.append(NO_READING_TOKEN)
    if not os.path.isdir(_CLAUDE_BIN_DIR):
        problems.append(
            f"the claude binary dir {_CLAUDE_BIN_DIR} is missing — the sandbox would start without a usable claude"
        )
    if not os.path.isdir(_CLAUDE_HOME_DIR):
        problems.append(
            f"the Claude config dir {_CLAUDE_HOME_DIR} is missing — per-project session transcripts cannot "
            f"be created, so no turn could --resume its warm session"
        )
    return SandboxStatus(enabled=True, ready=not problems, image=image, problems=tuple(problems))


def log_startup_readiness() -> SandboxStatus:
    """Announce build-sandbox readiness once at boot; returns the status so a caller can act on it."""
    status = preflight()
    if status.ready:
        logger.info(
            # The count is DERIVED, never spelled out. It read "three phases of five" for the whole of the
            # deploy that made it four — in the same sentence that listed all four by name (ICCINT-20). A
            # hand-written number beside a generated list is a lie waiting for the next change.
            "Build sandbox READY (image=%s) — %s turns run OS-isolated (%d of %d phases); every other phase "
            "still runs in-process with the host mounts. %s",
            status.image,
            "/".join(SANDBOXED_PHASES),
            len(SANDBOXED_PHASES),
            len(ALL_BUILD_PHASES),
            NETWORK_RESIDUAL,
        )
    elif not status.enabled:
        logger.warning("Build sandbox OFF: %s", "; ".join(status.problems))
    else:
        logger.error(
            "Build sandbox ENABLED but NOT READY — every sandboxed build turn will fail until this is "
            "fixed. Problems: %s",
            "; ".join(status.problems),
        )
    return status
