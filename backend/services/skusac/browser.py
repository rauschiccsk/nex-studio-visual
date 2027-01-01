"""The fenced browser of Tester UAT (DEV-978), driven step by step from the backend.

One run is three docker objects that share a random suffix and a label (:data:`LABEL`):

* an **internal network** — no gateway, so nothing on it reaches the internet or this machine;
* the **proxy** (:func:`fence.proxy_config`) — on that network under the allowed names, and on the UAT Traefik's
  network; unprivileged, read-only, its configuration and throwaway certificate passed in the environment;
* the **browser** — the official Playwright image running :mod:`.browser_worker`, on the internal network only, as an
  unprivileged user with a read-only root, a capped ``/tmp`` for HOME, memory, CPUs and processes. It needs no mount:
  the script comes as ``python3 -c``, the steps over stdin, the answers (screenshots too) over stdout.

Before the first step the run asks the browser to reach what the fence must keep out (:func:`forbidden_urls`) and is
given up when any of it answers — a fence that quietly stopped holding is worse than none. Whatever happens, closing
removes all three objects; :func:`sweep` removes what a stopped backend left behind.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import re
import secrets
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from backend.config.settings import settings
from backend.services.skusac import fence

logger = logging.getLogger(__name__)

#: The label every docker object of a run carries, with the run's suffix as its value.
LABEL = "nex-studio-visual.skusac"
#: The browser image scripts/deploy-prod.sh builds beside the backend's, tagged with the same version.
BROWSER_IMAGE_REPO = "nex-studio-visual-skusac-browser"
#: The unprivileged user of the official Playwright image, and of the nginx image.
BROWSER_USER = "pwuser"
PROXY_USER = "101:101"
#: The window a run starts with — the width most cards are written for.
START_VIEWPORT = (1440, 900)
#: An answer carries a screenshot in base64 — far beyond asyncio's default line limit of 64 KiB.
_LINE_LIMIT = 32 * 1024 * 1024
_DOCKER_TIMEOUT = 60.0
#: How much of the browser's stderr is kept for the reason of a failure.
_STDERR_KEPT = 8192
_WORKER_SOURCE = Path(__file__).with_name("browser_worker.py")
#: DEV-1071 — the browsers of the image a card runs in (Playwright's names); Chromium unless the card names another.
CHROMIUM = "chromium"
FIREFOX = "firefox"
#: A card that names a browser in its words runs in it. 29.12.2026, Chat Desk at Tibor's: the card „Prehliadač bez
#: priečinkov ponúkne stiahnutie“ wants Firefox — a browser that cannot write to a folder —, Tester had Chromium only.
#: The name as the start of a word: a card in Slovak says „vo Firefoxe“, „Firefoxu“, „Firefoxom“.
ENGINE_NAMED = ((FIREFOX, re.compile(r"\bfirefox", re.IGNORECASE)),)
#: The browser as the card's brief names it to the agent.
ENGINE_WORDS = {CHROMIUM: "Chromium (ako Chrome)", FIREFOX: "Firefox"}


def engine_for(words: str) -> str:
    """The browser a card runs in, from its words: the first of :data:`ENGINE_NAMED` it names, else Chromium."""
    return next((engine for engine, named in ENGINE_NAMED if named.search(words)), CHROMIUM)


class BrowserUnavailable(RuntimeError):
    """The fenced browser could not be started or stopped answering — said to the Manažér as it is."""


class FenceBroken(BrowserUnavailable):
    """The browser reached an address the fence must keep out; the run is given up before its first step."""


async def _docker(*args: str, timeout: float = _DOCKER_TIMEOUT) -> tuple[int, str]:
    """One docker control command: ``(returncode, output)``. Never raises — a missing docker is a failed command."""
    try:
        proc = await asyncio.create_subprocess_exec(
            "docker", *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
        out, err = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except (asyncio.TimeoutError, OSError) as exc:
        return 1, f"docker {' '.join(args[:2])}: {exc}"
    text = (err or b"").decode("utf-8", errors="replace").strip() or (out or b"").decode("utf-8", errors="replace")
    return proc.returncode or 0, text.strip()


#: The internet by a name and by an address — the address answers even when a broken fence leaves the name unresolved.
INTERNET_PROBES = ("https://www.google.com/", "http://1.1.1.1/")


def forbidden_urls() -> list[str]:
    """What the fence must keep out, asked before the first step: the internet, the UAT Traefik directly (it routes
    every installation of this machine by name), this machine by its address, and NEX Studio Visual."""
    found = [
        *INTERNET_PROBES,
        f"http://{settings.uat_traefik_host}:{settings.uat_traefik_port}/",
        f"https://{settings.this_machine.address}/",
    ]
    if settings.app_public_url:
        found.append(settings.app_public_url)
    return found


def proxy_argv(name: str, run: str, cert: str, key: str, config: str) -> list[str]:
    """``docker run`` of the fence's proxy — detached, on the UAT Traefik's network; joined to the internal network
    afterwards under the allowed names (an alias is given when connecting)."""
    start = (
        'printf "%s" "$FENCE_CONF" > /tmp/nginx.conf && printf "%s" "$FENCE_CERT" > /tmp/fence.crt && '
        'printf "%s" "$FENCE_KEY" > /tmp/fence.key && exec nginx -c /tmp/nginx.conf -g "daemon off;"'
    )
    return [
        "run", "-d", "--rm", "--name", name, "--label", f"{LABEL}={run}",
        "--network", settings.this_machine.network,
        "--user", PROXY_USER, "--read-only", "--tmpfs", "/tmp:size=64m",
        "--cap-drop=ALL", "--security-opt", "no-new-privileges", "--memory", "128m", "--pids-limit", "64",
        "-e", f"FENCE_CONF={config}", "-e", f"FENCE_CERT={cert}", "-e", f"FENCE_KEY={key}",
        "--entrypoint", "sh", settings.skusac_proxy_image, "-c", start,
    ]  # fmt: skip


def browser_image() -> str:
    """The image the browser runs in: ``SKUSAC_BROWSER_IMAGE`` when set, else the one the deploy built for the running
    version — a tag that exists on this machine whenever this version runs."""
    return settings.skusac_browser_image or f"{BROWSER_IMAGE_REPO}:v{settings.app_version}"


@dataclass(frozen=True)
class Guard:
    """DEV-1002 — the customer's NEX Manager, which Tester trying another app reads but does not change, and the ids of
    its own two accounts there, which it may prepare (the worker's ``guard_allows``)."""

    host: str
    own: tuple[str, ...] = ()


def browser_argv(
    name: str, run: str, network: str, hosts: Sequence[str], guard: Optional[Guard] = None, engine: str = CHROMIUM
) -> list[str]:
    """``docker run -i`` of the browser — on the internal network only, unprivileged, nothing mounted."""
    config: dict[str, Any] = {
        "engine": engine,
        "allowed": list(hosts),
        "width": START_VIEWPORT[0],
        "height": START_VIEWPORT[1],
        "step_ms": settings.skusac_browser_step_seconds * 1000,
        "action_ms": settings.skusac_browser_action_seconds * 1000,
        "text_limit": settings.skusac_text_limit,
        "download_limit": settings.skusac_download_read_kb * 1024,
    }
    if guard is not None:
        config["guard"] = {"host": guard.host, "own": list(guard.own)}
    return [
        "run", "-i", "--rm", "--name", name, "--label", f"{LABEL}={run}", "--sig-proxy=false",
        "--network", network, "--user", BROWSER_USER, "-e", "HOME=/tmp", "--read-only",
        "--tmpfs", f"/tmp:size={settings.skusac_browser_tmp_mb}m,exec",
        "--memory", settings.skusac_browser_memory, "--cpus", settings.skusac_browser_cpus,
        "--pids-limit", str(settings.skusac_browser_pids),
        "--cap-drop=ALL", "--security-opt", "no-new-privileges", "--no-healthcheck",
        browser_image(), "python3", "-c", _WORKER_SOURCE.read_text(encoding="utf-8"), json.dumps(config),
    ]  # fmt: skip


#: What a hidden value becomes in an answer — the same mark the browser itself uses.
MASK = "••••••"
#: DEV-1299 — the part of an answer where the worker says a step switched the language of Tester's own account.
LANGUAGE_CHANGES = "language_changes"
#: DEV-1331 — the part of an answer where the worker names the writes its guard refused (``"PUT /api/…"``).
REFUSED_WRITES = "refused_writes"


def masked(value: Any, hidden: set[str]) -> Any:
    """``value`` with every hidden string replaced, through lists and objects."""
    if isinstance(value, str):
        for secret in hidden:
            value = value.replace(secret, MASK)
        return value
    if isinstance(value, list):
        return [masked(item, hidden) for item in value]
    if isinstance(value, dict):
        return {key: masked(item, hidden) for key, item in value.items()}
    return value


class FencedBrowser:
    """One run of the fenced browser for a set of allowed names (:func:`fence.allowed_hosts`)::

    async with FencedBrowser(hosts) as browser:
        page = await browser.step("open", url="https://uat-…/")
    """

    def __init__(
        self, hosts: Sequence[str], run: Optional[str] = None, guard: Optional[Guard] = None, engine: str = CHROMIUM
    ) -> None:
        self.hosts = fence.checked_hosts(hosts)
        self.run = run or secrets.token_hex(4)
        self.guard = guard
        self.engine = engine
        self.network = f"skusac-{self.run}"
        self.proxy = f"skusac-{self.run}-proxy"
        self.browser = f"skusac-{self.run}-browser"
        self.version = ""
        self._proc: Optional[asyncio.subprocess.Process] = None
        self._lock = asyncio.Lock()
        self._stderr = bytearray()
        self._hidden: set[str] = set()
        #: DEV-1299 — a step of this browser switched the language of Tester's own account (the worker's
        #: ``language_changes``): the card's end switches it back.
        self.language_changed = False
        #: DEV-1331 — the writes the guard refused in this browser, in order (the worker's ``refused_writes``): kept
        #: with the card's result — a step the cockpit forbade is the cockpit's to answer.
        self.refused_writes: list[str] = []
        self._stderr_task: Optional[asyncio.Task[None]] = None

    async def __aenter__(self) -> "FencedBrowser":
        await self.start()
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.close()

    async def start(self) -> None:
        """Build the fence, start the browser and prove the fence holds; on any failure everything is removed again."""
        try:
            await self._start()
        except BaseException:
            await self.close()
            raise

    async def _start(self) -> None:
        cert, key = fence.throwaway_certificate()
        config = fence.proxy_config(self.hosts, settings.uat_traefik_host, settings.uat_traefik_port)
        await self._must("network", "create", "--internal", "--label", f"{LABEL}={self.run}", self.network)
        await self._must(*proxy_argv(self.proxy, self.run, cert, key, config))
        aliases = [arg for host in self.hosts for arg in ("--alias", host)]
        await self._must("network", "connect", *aliases, self.network, self.proxy)
        try:
            self._proc = await asyncio.create_subprocess_exec(
                "docker", *browser_argv(self.browser, self.run, self.network, self.hosts, self.guard, self.engine),
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                limit=_LINE_LIMIT,
            )  # fmt: skip
        except OSError as exc:
            raise BrowserUnavailable(f"Prehliadač Testera sa nespustil: {exc}") from exc
        self._stderr_task = asyncio.create_task(self._drain_stderr(self._proc))
        ready = await self._answer(settings.skusac_browser_start_seconds, "spustenie prehliadača")
        if not ready.get("ready"):
            raise BrowserUnavailable(f"Prehliadač Testera sa nepripravil: {ready.get('error') or ready}")
        self.version = str(ready.get("browser") or "")
        check = await self.step("fence_check", urls=forbidden_urls())
        if check.get("reached") or not check.get("ok"):
            raise FenceBroken(
                "Oplotenie prehliadača Testera nedrží — prehliadač dosiahol "
                f"{', '.join(r['url'] for r in check.get('reached') or []) or check.get('error')}; skúška sa nezačne."
            )

    async def _must(self, *args: str) -> None:
        code, out = await _docker(*args)
        if code != 0:
            raise BrowserUnavailable(f"Oplotenie prehliadača Testera sa nepostavilo (docker {args[0]}): {out[:500]}")

    async def _answer(self, timeout: float, what: str) -> dict[str, Any]:
        proc = self._proc
        if proc is None or proc.stdout is None:
            raise BrowserUnavailable("Prehliadač Testera nebeží.")
        try:
            line = await asyncio.wait_for(proc.stdout.readline(), timeout=timeout)
        except asyncio.TimeoutError as exc:
            raise BrowserUnavailable(f"Prehliadač Testera neodpovedal na {what} do {int(timeout)} s.") from exc
        if not line:
            raise BrowserUnavailable(f"Prehliadač Testera skončil počas kroku {what}: {await self._stderr_tail()}")
        try:
            answer = json.loads(line)
        except ValueError as exc:
            raise BrowserUnavailable(f"Prehliadač Testera odpovedal nezrozumiteľne na {what}.") from exc
        if not isinstance(answer, dict):
            raise BrowserUnavailable(f"Prehliadač Testera odpovedal nezrozumiteľne na {what}.")
        return answer

    async def _drain_stderr(self, proc: asyncio.subprocess.Process) -> None:
        """Read the browser's stderr all the time, keeping its tail: a pipe nobody reads fills up and stops the browser
        mid-step (Chromium writes warnings there)."""
        if proc.stderr is None:
            return
        while chunk := await proc.stderr.read(4096):
            self._stderr += chunk
            del self._stderr[:-_STDERR_KEPT]

    async def _stderr_tail(self) -> str:
        task = self._stderr_task
        if task is not None and not task.done():
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(asyncio.shield(task), timeout=3)
        return self._stderr.decode("utf-8", errors="replace").strip()[-800:]

    def hide(self, *values: str) -> None:
        """Never let ``values`` out of this run's answers — the passwords of its accounts. The browser hides what is
        typed into a password field by itself; this is the second wall, for what the backend knows is secret."""
        self._hidden.update(v for v in values if v)

    def mask(self, value: Any) -> Any:
        """``value`` with this run's hidden values masked — for what reaches the agent other than as a step's answer
        (DEV-1017: an e-mail)."""
        return masked(value, self._hidden)

    async def step(self, op: str, **params: Any) -> dict[str, Any]:
        """One step of the browser (:mod:`.browser_worker` names them); its answer as the browser gave it, hidden
        values masked. A step the page refuses comes back with ``ok`` false and the reason; a browser that stopped
        answering raises."""
        async with self._lock:
            proc = self._proc
            if proc is None or proc.stdin is None or proc.returncode is not None:
                raise BrowserUnavailable("Prehliadač Testera nebeží.")
            proc.stdin.write((json.dumps({"op": op, **params}, ensure_ascii=False) + "\n").encode("utf-8"))
            try:
                await proc.stdin.drain()
            except (BrokenPipeError, ConnectionResetError) as exc:
                raise BrowserUnavailable(f"Prehliadač Testera skončil: {await self._stderr_tail()}") from exc
            answer = masked(await self._answer(settings.skusac_browser_step_seconds + 15, op), self._hidden)
        # DEV-1299 — the backend's to know, not the agent's: the card's end switches the language back.
        if answer.pop(LANGUAGE_CHANGES, None):
            self.language_changed = True
        self.refused_writes += [str(write) for write in answer.get(REFUSED_WRITES) or ()]
        return answer

    async def close(self) -> None:
        """Stop the browser and remove the run's three docker objects. Never raises; safe to call twice."""
        proc, self._proc = self._proc, None
        if proc is not None and proc.returncode is None:
            with contextlib.suppress(Exception):
                if proc.stdin is not None:
                    proc.stdin.write(b'{"op": "close"}\n')
                    await proc.stdin.drain()
                    proc.stdin.close()
                await asyncio.wait_for(proc.wait(), timeout=10)
            if proc.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    proc.kill()
        task, self._stderr_task = self._stderr_task, None
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        await _docker("rm", "-f", self.browser, self.proxy)
        await _remove_network(self.network)


async def _remove_network(name: str) -> None:
    for attempt in range(3):
        code, out = await _docker("network", "rm", name)
        if code == 0 or "not found" in out.lower():
            return
        await asyncio.sleep(1 + attempt)
    logger.warning("skusac: network %s could not be removed: %s", name, out[:200])


async def sweep() -> int:
    """Remove what runs of a stopped backend left behind — containers first, then their networks. Returns how many
    objects went; never raises."""
    removed = 0
    code, out = await _docker("ps", "-aq", "--filter", f"label={LABEL}")
    ids = out.split() if code == 0 else []
    if ids and (await _docker("rm", "-f", *ids))[0] == 0:
        removed += len(ids)
    code, out = await _docker("network", "ls", "-q", "--filter", f"label={LABEL}")
    for network in out.split() if code == 0 else []:
        await _remove_network(network)
        removed += 1
    return removed
