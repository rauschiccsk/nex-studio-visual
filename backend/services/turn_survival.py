"""DEV-577 — a Staviteľ's turn outlives an update of NEX Studio Visual, and the build goes on by itself.

Director 01.12.2026: „Keď robíme úpravu v kokpite vždy čakáme na to aby nebežala žiadná živá komunikácia agenta.
Chcel by som to zmeniť tak, aby som nemusel čakať pokiaľ niekto pracuje, môže byť spustená aj nejaká dlhšia operácia
ako napríklad Programovanie.“ — to the proposal: „Súhlasím“.

An update restarts the backend. A sandboxed turn (Príprava, Návrh, Vizuál, Programovanie) runs in its own container
that needs nothing from the backend while it works: it has no socket to it, and the Staviteľ's whole conversation is
written to the session transcript on disk. Until now the restart killed it anyway — the backend's cancellation reaped
the container, and the new backend swept its database and network — and the build waited for the Manažér's
„Pokračovať“, which ran the cut-off work again over whatever half of it had reached the files.

Now:

1. The old backend, shutting down, lets go of its turns instead of killing them (:func:`detach`): the container, its
   database, its network and its copy of the other projects' documentation stay.
2. The new backend finds the turns still running by their labels (:func:`surviving_turns`) and keeps them out of the
   startup sweep (:meth:`LiveTurn.docker_objects`).
3. It waits for each to finish (:func:`finish`), releases what the turn held, settles the build the way a restart
   always has, and lets it go on by itself — „Pokračovať“ pressed by NEX Studio Visual, not by a person. The Staviteľ
   resumes his session with everything the finished turn did in it, so nothing is done twice.
4. A build cut off with no turn left to wait for (between two turns, in Verifikácia, after a restart of the whole
   Docker) goes on by itself at once (:func:`go_on`). Once: a build an update already sent on and that was cut off
   again before its agent said a word keeps the button — a loop of restarts must not spin it for ever.

Nothing here imports the build machinery at module level: :mod:`claude_agent` asks :func:`detaching` on its hottest
path, and the machinery imports :mod:`claude_agent`.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable, Optional

logger = logging.getLogger(__name__)

#: The build a turn container works for — the version, so a project with two builds open finds the right one.
VERSION_LABEL = "nex-studio-visual.turn.version"
#: The token every docker object of one turn shares (:func:`build_sandbox.turn_token`) — its database and network.
TOKEN_LABEL = "nex-studio-visual.turn.token"

#: What the build says while the turn that outlived the update finishes.
STILL_WORKING = (
    "NEX Studio Visual sa aktualizovalo počas práce Staviteľa. Staviteľ pracuje ďalej; keď ťah dokončí, stavba "
    "pokračuje sama."
)
#: DEV-597 — …and while the Manažér's pause waits for the turn to end: the build stops after it, it does not go on.
STILL_PAUSING = (
    "NEX Studio Visual sa aktualizovalo počas práce Staviteľa. Pozastavujem — Staviteľ dokončí rozrobenú úlohu a "
    "potom zastane."
)
#: What „Pokračovať“ pressed by NEX Studio Visual itself says in the conversation.
WENT_ON = "NEX Studio Visual sa aktualizovalo — stavba pokračuje sama."
#: Why a build the update cut off waits for the Manažér after all — the button named as the screen draws it.
CANNOT_GO_ON = "NEX Studio Visual nemohlo po aktualizácii pokračovať samo ({why}) — stlač {button}."
#: …and the reason when an update already sent it on and it was cut off again before its agent said a word.
CUT_OFF_AGAIN = "stavbu prerušila aj predošlá aktualizácia a odvtedy sa agent neozval"

#: How long one ``docker`` control command may take.
_DOCKER_TIMEOUT = 30.0
#: How long settling a build after its surviving turn may take — it reads git in the project.
_SETTLE_CAP = 120.0

_detaching = False


def detach() -> None:
    """The backend is shutting down for an update: its turns are let go, not killed (called first in the lifespan's
    shutdown, before the event loop cancels the dispatches)."""
    global _detaching
    _detaching = True


def detaching() -> bool:
    """Whether a cancelled turn is being let go — its container, database, network and documents stay."""
    return _detaching


def labels(*, project_slug: str, token: str, version_id: Optional[uuid.UUID]) -> list[str]:
    """The ``docker run`` labels by which the next backend finds a turn that outlived this one."""
    from backend.services.build_db import OWNER_LABEL  # local — build_db imports claude_agent, which imports this

    found = ["--label", f"{OWNER_LABEL}={project_slug}", "--label", f"{TOKEN_LABEL}={token}"]
    if version_id is not None:
        found += ["--label", f"{VERSION_LABEL}={version_id}"]
    return found


@dataclass(frozen=True)
class LiveTurn:
    """A turn container still running when the backend started."""

    container: str
    slug: str
    token: str
    version_id: uuid.UUID

    def docker_objects(self) -> set[str]:
        """The names the startup sweep leaves alone: the container, its database and its network."""
        from backend.services import build_db

        return {
            self.container,
            build_db.container_name(self.slug, self.token),
            build_db.network_name(self.slug, self.token),
        }


async def _docker(*args: str) -> tuple[int, str]:
    """One docker control command; ``(returncode, stdout)``. Never raises."""
    try:
        proc = await asyncio.create_subprocess_exec(
            "docker", *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
        stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=_DOCKER_TIMEOUT)
    except (asyncio.TimeoutError, OSError) as exc:
        logger.warning("docker %s failed: %s", " ".join(args[:2]), exc)
        return 1, ""
    return proc.returncode or 0, stdout.decode("utf-8", errors="replace")


async def surviving_turns() -> list[LiveTurn]:
    """The turn containers still running — each a turn the previous backend let go. Empty when docker cannot say."""
    from backend.services.build_db import OWNER_LABEL

    fmt = "\t".join(
        [
            "{{.Names}}",
            f'{{{{.Label "{OWNER_LABEL}"}}}}',
            f'{{{{.Label "{TOKEN_LABEL}"}}}}',
            f'{{{{.Label "{VERSION_LABEL}"}}}}',
        ]
    )
    code, out = await _docker("ps", "--filter", f"label={VERSION_LABEL}", "--filter", "status=running", "--format", fmt)
    if code != 0:
        logger.warning("turns that outlived the restart could not be listed — none is kept")
        return []
    found: list[LiveTurn] = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) != 4 or not all(parts):
            continue
        try:
            found.append(LiveTurn(container=parts[0], slug=parts[1], token=parts[2], version_id=uuid.UUID(parts[3])))
        except ValueError:
            logger.warning("turn container %s carries no build — it is swept", parts[0])
    return found


#: Docker writes a container's start with nanoseconds; Python reads microseconds.
_NANOSECONDS = re.compile(r"(\.\d{6})\d+")


async def started_at(turn: LiveTurn) -> Optional[datetime]:
    """DEV-617 — when the turn's container started (the turn's own start), ``None`` when docker cannot say."""
    code, out = await _docker("inspect", "--format", "{{.State.StartedAt}}", turn.container)
    if code != 0:
        return None
    try:
        stamp = datetime.fromisoformat(_NANOSECONDS.sub(r"\1", out.strip()).replace("Z", "+00:00"))
    except ValueError:
        return None
    return stamp if stamp.tzinfo is not None else stamp.replace(tzinfo=timezone.utc)


async def _wait(turn: LiveTurn) -> None:
    """Until the container exits — ``docker wait`` returns at once for one already gone. Without a cap: a turn has
    its own (``--rm`` and the Staviteľ's turn limits), and a waiter that gave up would send the build on early."""
    while True:
        try:
            proc = await asyncio.create_subprocess_exec(
                "docker", "wait", turn.container, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
            )
            await proc.communicate()
            return
        except OSError as exc:  # no docker CLI for a moment — try again rather than send the build on mid-turn
            logger.warning("waiting for turn %s: %s", turn.container, exc)
            await asyncio.sleep(_DOCKER_TIMEOUT)


async def _follow(turn: LiveTurn, on_event) -> None:
    """The turn's live activity from its output — from now on, the way a dispatch streams it (the screens of the old
    backend showed what came before). Ends with the container."""
    from backend.services.claude_agent import _STREAM_LINE_LIMIT

    try:
        proc = await asyncio.create_subprocess_exec(
            "docker",
            "logs",
            "--follow",
            "--since",
            "1s",
            turn.container,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            limit=_STREAM_LINE_LIMIT,
        )
    except OSError as exc:
        logger.warning("the activity of turn %s cannot be followed: %s", turn.container, exc)
        return
    try:
        assert proc.stdout is not None
        async for raw in proc.stdout:
            try:
                event = json.loads(raw)
            except ValueError:
                continue
            if isinstance(event, dict):
                await on_event(event)
    finally:
        if proc.returncode is None:
            proc.kill()


async def release(turn: LiveTurn) -> None:
    """What the finished turn held: its database, its network, its copy of the other projects' documentation."""
    from backend.services import build_db, project_docs

    await _docker("rm", "-f", "-v", build_db.container_name(turn.slug, turn.token))
    await build_db.remove_network(build_db.network_name(turn.slug, turn.token))
    await asyncio.to_thread(project_docs.remove, str(project_docs.path_for(turn.token)))


async def _settle(turn: LiveTurn) -> bool:
    """Wait for the turn, release what it held and settle the build as cut off by the restart. ``True`` when the build
    was still waiting for this turn — then it goes on."""
    from backend.core.offload import run_blocking
    from backend.db.session import SessionLocal
    from backend.services import orchestrator, pipeline_publish, pipeline_runner

    follower = None
    db = SessionLocal()
    try:
        state = orchestrator.get_state(db, turn.version_id)
        if state is not None:
            on_event = pipeline_runner.activity_feed(turn.version_id, state.current_stage, state.current_actor)
            follower = asyncio.create_task(_follow(turn, on_event), name=f"turn-activity-{turn.container}")
    finally:
        db.close()
    began = await started_at(turn)
    try:
        await _wait(turn)
    finally:
        if follower is not None:
            follower.cancel()
    ran = (began, datetime.now(timezone.utc)) if began is not None else None
    await release(turn)
    db = SessionLocal()
    try:
        before = pipeline_publish.message_ids(db, turn.version_id)
    finally:
        db.close()
    # The settling reads git (what reached the repository) — off the main loop, like every wait for a process.
    if not await run_blocking(_settle_in_thread, turn.version_id, ran, cap=_SETTLE_CAP):
        return False
    db = SessionLocal()
    try:
        state = orchestrator.get_state(db, turn.version_id)
        if state is not None:
            await pipeline_publish.publish(db, turn.version_id, state, before, "", None)
        return True
    finally:
        db.close()


def _settle_in_thread(version_id: uuid.UUID, ran: Optional[tuple[datetime, datetime]] = None) -> bool:
    from backend.db.session import SessionLocal
    from backend.services import orchestrator

    with SessionLocal() as db:
        settled = orchestrator.settle_after_surviving_turn(db, version_id, ran=ran)
        db.commit()
        return settled is not None


async def finish(turn: LiveTurn, settling: "asyncio.Task[bool]") -> None:
    """Once the turn is settled, the build goes on — after the settling task, which holds the build busy meanwhile
    (:func:`pipeline_runner.hold`), has ended: „Pokračovať“ waits for an idle runner."""
    if await settling:
        await go_on([turn.version_id])


async def go_on(version_ids: Iterable[uuid.UUID]) -> None:
    """„Pokračovať“, pressed by NEX Studio Visual, for each build the update cut off; the Manažér keeps the button,
    with the reason, for a build that cannot go on by itself."""
    from backend.db.session import SessionLocal
    from backend.services import action_labels, orchestrator, pipeline_publish

    for version_id in version_ids:
        db = SessionLocal()
        try:
            why = orchestrator.why_not_go_on_after_update(db, version_id)
            if why is None:
                try:
                    await pipeline_publish.apply_and_publish(db, version_id, "pokracovat", orchestrator.AFTER_UPDATE)
                    continue
                except Exception as exc:  # noqa: BLE001 — the button stays, with the reason
                    logger.exception("version %s did not go on by itself after the update", version_id)
                    db.rollback()
                    why = str(exc)[:160] or type(exc).__name__
            if why == "":  # nothing to send on — the build has moved since
                continue
            before = pipeline_publish.message_ids(db, version_id)
            said = CANNOT_GO_ON.format(why=why, button=action_labels.press("pokracovat"))
            state = orchestrator.record_cannot_go_on(db, version_id, said)
            db.commit()
            if state is not None:
                await pipeline_publish.publish(db, version_id, state, before, "", None)
        finally:
            db.close()


def start(surviving: Iterable[LiveTurn], cut_off: Iterable[uuid.UUID]) -> list[asyncio.Task]:
    """At startup: each surviving turn is waited for while its build counts as busy, then the build goes on; the builds
    cut off with no turn to wait for go on at once."""
    from backend.services import pipeline_runner

    tasks: list[asyncio.Task] = []
    for turn in surviving:
        settling = asyncio.create_task(_settle(turn), name=f"turn-survival-{turn.container}")
        pipeline_runner.hold(turn.version_id, settling)
        tasks += [settling, asyncio.create_task(finish(turn, settling), name=f"go-on-{turn.container}")]
    cut = list(cut_off)
    if cut:
        tasks.append(asyncio.create_task(go_on(cut), name="go-on-after-update"))
    return tasks
