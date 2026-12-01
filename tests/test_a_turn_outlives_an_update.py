"""DEV-577 — a Staviteľ's turn outlives an update of NEX Studio Visual, and the build goes on by itself.

Director 01.12.2026: „Keď robíme úpravu v kokpite vždy čakáme na to aby nebežala žiadná živá komunikácia agenta.
Chcel by som to zmeniť tak, aby som nemusel čakať pokiaľ niekto pracuje, môže byť spustená aj nejaká dlhšia operácia
ako napríklad Programovanie.“ — to the proposal: „Súhlasím“.

Until now the restart of an update killed the sandboxed turn (the cancelled dispatch reaped its container, the new
backend swept its database and network) and the build waited for the Manažér's „Pokračovať“, which ran the cut-off
work again over whatever half of it had reached the files.
"""

from __future__ import annotations

import asyncio
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from backend.db import session as session_module
from backend.services import action_labels, build_db, claude_agent, orchestrator, pipeline_runner, turn_survival
from backend.services.orchestrator import OrchestratorError
from tests.test_build_sandbox import _pin_projects_root, _sandbox_on, _scan, _streaming_proc, docker_calls  # noqa: F401
from tests.test_orchestrator_v2_dispatch_lifecycle import _arm_dispatch_state, _make_version, _msgs


@pytest.fixture
def git_quiet(monkeypatch, db_session):
    monkeypatch.setattr(orchestrator, "_repo_head", lambda root: "h" * 40)
    monkeypatch.setattr(orchestrator, "_rev_list_count", lambda root, baseline: 2)
    monkeypatch.setattr(db_session, "commit", db_session.flush)  # the startup bookkeeping commits; keep the savepoint


@pytest.fixture
def dispatched(monkeypatch) -> list[uuid.UUID]:
    """The turns NEX Studio Visual schedules — recorded, never started (a real one would start an agent)."""
    seen: list[uuid.UUID] = []
    monkeypatch.setattr(
        pipeline_runner, "schedule_dispatch", lambda version_id, directive=None: seen.append(version_id)
    )
    return seen


@pytest.fixture
def same_session(monkeypatch, db_session):
    """:mod:`turn_survival` opens its own sessions; here they are the test's."""
    monkeypatch.setattr(session_module, "SessionLocal", lambda: _Same(db_session))


class _Same:
    """The test's session, handed out as a new one: closing it, or leaving its ``with``, does nothing."""

    def __init__(self, db):
        self._db = db

    def __getattr__(self, name):
        return getattr(self._db, name)

    def close(self) -> None:
        return None

    def __enter__(self):
        return self

    def __exit__(self, *_exc) -> None:
        return None


def _working(db_session, stage: str = "programovanie", actor: str = "ai_agent"):
    version, _ = _make_version(db_session)
    _arm_dispatch_state(db_session, version, stage=stage, actor=actor)
    return version


# ── the turn carries what the next backend needs to find it ─────────────────────────────────────────────────────────


async def test_a_sandboxed_turn_is_labelled_with_its_build_and_token_and_keeps_signals_to_itself(monkeypatch):
    version_id = uuid.uuid4()
    mock_exec = AsyncMock(return_value=_streaming_proc([{"type": "result", "result": "ok"}]))
    monkeypatch.setattr(claude_agent.asyncio, "create_subprocess_exec", mock_exec)

    async def _on_event(_evt: dict) -> None:
        return None

    await claude_agent.invoke_claude(
        project_slug="acme",
        claude_session_id=uuid.uuid4(),
        prompt="zadanie",
        stage="programovanie",
        on_event=_on_event,
        version_id=version_id,
    )
    opts, _ = _scan(list(mock_exec.call_args.args))

    labels = dict(value.split("=", 1) for flag, value in opts if flag == "--label")
    name = dict(opts)["--name"]
    assert labels == {
        build_db.OWNER_LABEL: "acme",
        turn_survival.TOKEN_LABEL: name.rsplit("-", 1)[1],
        turn_survival.VERSION_LABEL: str(version_id),
    }
    assert ("--sig-proxy=false", None) in opts


# ── the old backend lets its turns go ───────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("streaming", [True, False], ids=["streaming", "plain"])
@pytest.mark.parametrize("updating", [True, False], ids=["update", "cancel"])
async def test_a_turn_cancelled_by_an_update_is_let_go_and_keeps_what_it_holds(monkeypatch, updating, streaming):
    """Every live dispatch streams (``invoke_agent`` passes ``on_event``); the plain path has its own handler."""
    released: list[str] = []
    started = asyncio.Event()

    class _Silent:
        def __aiter__(self):
            return self

        async def __anext__(self):
            started.set()
            await asyncio.sleep(3600)

    class _Hanging:
        pid = 4242
        returncode = None
        stdout = _Silent()

        async def communicate(self):
            started.set()
            await asyncio.sleep(3600)

    async def _on_event(_evt: dict) -> None:
        return None

    monkeypatch.setattr(claude_agent.asyncio, "create_subprocess_exec", AsyncMock(return_value=_Hanging()))
    monkeypatch.setattr(claude_agent, "_kill_process_tree", AsyncMock(side_effect=lambda p: released.append("kill")))
    monkeypatch.setattr(claude_agent, "_reap_sandbox", AsyncMock(side_effect=lambda c: released.append("reap")))
    monkeypatch.setattr(build_db, "create_fenced_network", AsyncMock())
    monkeypatch.setattr(build_db, "remove_network", AsyncMock(side_effect=lambda n: released.append("network")))
    monkeypatch.setattr(turn_survival, "_detaching", False)

    turn = asyncio.ensure_future(
        claude_agent.invoke_claude(
            project_slug="acme",
            claude_session_id=uuid.uuid4(),
            prompt="zadanie",
            stage="navrh",
            version_id=uuid.uuid4(),
            on_event=_on_event if streaming else None,
        )
    )
    await asyncio.wait_for(started.wait(), timeout=5)
    if updating:
        turn_survival.detach()
    turn.cancel()
    with pytest.raises(asyncio.CancelledError):
        await turn

    assert released == ([] if updating else ["kill", "reap", "network"])


# ── the new backend finds them, keeps them and waits for them ───────────────────────────────────────────────────────


async def test_the_turns_still_running_are_found_by_their_labels(monkeypatch):
    version_id = uuid.uuid4()
    seen: list[tuple[str, ...]] = []

    async def _docker(*args: str) -> tuple[int, str]:
        seen.append(args)
        return 0, f"nex-build-acme-ab12cd\tacme\tab12cd\t{version_id}\nnex-build-old-ff00\told\tff00\tnot-a-build\n\n"

    monkeypatch.setattr(turn_survival, "_docker", _docker)

    found = await turn_survival.surviving_turns()

    assert found == [turn_survival.LiveTurn("nex-build-acme-ab12cd", "acme", "ab12cd", version_id)]
    assert seen[0][:5] == ("ps", "--filter", f"label={turn_survival.VERSION_LABEL}", "--filter", "status=running")
    assert found[0].docker_objects() == {
        "nex-build-acme-ab12cd",
        build_db.container_name("acme", "ab12cd"),
        build_db.network_name("acme", "ab12cd"),
    }


async def test_the_startup_sweep_leaves_a_surviving_turn_and_what_it_holds(monkeypatch):
    removed: list[str] = []

    async def _docker(*args: str, **_kwargs) -> tuple[int, str]:
        if args[:2] == ("docker", "ps"):
            return 0, "nex-build-acme-ab12cd\nnex-build-db-acme-ab12cd\nnex-build-db-dead-0000\n"
        if args[:3] == ("docker", "network", "ls"):
            return 0, "nex-build-net-acme-ab12cd\nnex-build-net-dead-0000\n"
        removed.append(args[-1])
        return 0, ""

    monkeypatch.setattr(build_db, "_docker", _docker)
    keep = turn_survival.LiveTurn("nex-build-acme-ab12cd", "acme", "ab12cd", uuid.uuid4()).docker_objects()

    assert await build_db.reap_orphans(keep=frozenset(keep)) == 2
    assert removed == ["nex-build-db-dead-0000", "nex-build-net-dead-0000"]


async def test_a_build_whose_turn_survived_keeps_working_and_says_so(db_session, git_quiet):
    survived, cut_off = _working(db_session), _working(db_session, "verifikacia", "auditor")

    recovered = orchestrator.recover_orphaned_builds_on_startup(db_session, surviving={survived.id})

    assert recovered == [cut_off.id]
    state = orchestrator._get_state(db_session, survived.id)
    assert (state.status, state.next_action) == ("agent_working", turn_survival.STILL_WORKING)
    assert _msgs(db_session, survived.id)[-1].content == turn_survival.STILL_WORKING
    assert orchestrator._get_state(db_session, cut_off.id).status == "awaiting_manazer"


async def test_when_the_surviving_turn_ends_the_build_is_settled_with_what_reached_git(db_session, git_quiet):
    version = _working(db_session)
    orchestrator.recover_orphaned_builds_on_startup(db_session, surviving={version.id})

    state = orchestrator.settle_after_surviving_turn(db_session, version.id)

    assert (state.status, state.resume_after_restart) == ("awaiting_manazer", True)
    assert _msgs(db_session, version.id)[-1].content == (
        "Staviteľ dokončil ťah, ktorý bežal počas aktualizácie NEX Studio Visual — môžu byť zapísané zmeny "
        "(2 commitov), over 'git log'. Stavba pokračuje tam, kde ťah skončil."
    )
    assert orchestrator.settle_after_surviving_turn(db_session, version.id) is None, "settled once"


async def test_while_the_surviving_turn_works_no_second_turn_can_start(monkeypatch):
    version_id = uuid.uuid4()
    started: list[uuid.UUID] = []
    monkeypatch.setattr(pipeline_runner, "_run", AsyncMock(side_effect=lambda v, d: started.append(v)))
    gate = asyncio.Event()
    waiting = asyncio.ensure_future(gate.wait())

    pipeline_runner.hold(version_id, waiting)
    pipeline_runner.schedule_dispatch(version_id)

    assert not await pipeline_runner.idle_within(version_id, 0.01)
    gate.set()
    await waiting
    await asyncio.sleep(0)
    assert await pipeline_runner.idle_within(version_id, 0.01)
    assert started == []


# ── the build goes on by itself ─────────────────────────────────────────────────────────────────────────────────────


async def test_a_build_the_update_cut_off_goes_on_by_itself(db_session, git_quiet, same_session, dispatched):
    version = _working(db_session, "verifikacia", "auditor")
    cut_off = orchestrator.recover_orphaned_builds_on_startup(db_session)

    await turn_survival.go_on(cut_off)

    state = orchestrator._get_state(db_session, version.id)
    assert (state.status, state.current_stage, state.resume_after_restart) == ("agent_working", "verifikacia", False)
    went_on = _msgs(db_session, version.id)[-1]
    assert (went_on.author, went_on.content) == ("system", turn_survival.WENT_ON)
    assert dispatched == [version.id]


async def test_a_build_cut_off_again_before_its_agent_spoke_keeps_the_button(
    db_session, git_quiet, same_session, dispatched
):
    version = _working(db_session)
    await turn_survival.go_on(orchestrator.recover_orphaned_builds_on_startup(db_session))
    await turn_survival.go_on(orchestrator.recover_orphaned_builds_on_startup(db_session))  # the next update, at once

    state = orchestrator._get_state(db_session, version.id)
    assert (state.status, state.resume_after_restart) == ("awaiting_manazer", True)
    said = turn_survival.CANNOT_GO_ON.format(why=turn_survival.CUT_OFF_AGAIN, button=action_labels.press("pokracovat"))
    assert state.next_action == said
    assert _msgs(db_session, version.id)[-1].content == (
        "NEX Studio Visual nemohlo po aktualizácii pokračovať samo (stavbu prerušila aj predošlá aktualizácia a "
        "odvtedy sa agent neozval) — stlač „Pokračovať“."
    )
    assert orchestrator.determine_available_actions(state) >= {"pokracovat"}
    assert dispatched == [version.id], "sent on once"


async def test_a_build_whose_agent_spoke_since_goes_on_again(db_session, git_quiet, same_session, dispatched):
    version = _working(db_session)
    await turn_survival.go_on(orchestrator.recover_orphaned_builds_on_startup(db_session))
    orchestrator._record_message(
        db_session,
        version_id=version.id,
        stage="programovanie",
        author="ai_agent",
        recipient="manazer",
        kind="notification",
        content="Úloha 1.1 hotová.",
    )  # fmt: skip — the build is working again since the first „Pokračovať“; now its agent has spoken

    await turn_survival.go_on(orchestrator.recover_orphaned_builds_on_startup(db_session))

    assert dispatched == [version.id, version.id]


async def test_no_request_can_claim_the_update_pressed_go_on(db_session, git_quiet):
    version = _working(db_session)
    orchestrator.recover_orphaned_builds_on_startup(db_session)

    with pytest.raises(OrchestratorError):
        await orchestrator.apply_action(
            db_session,
            version_id=version.id,
            action="pokracovat",
            payload=orchestrator.AFTER_UPDATE,
            acting_user=SimpleNamespace(id=uuid.uuid4()),
        )


async def test_a_turn_that_ended_while_nobody_waited_settles_and_sends_the_build_on(
    db_session, git_quiet, same_session, dispatched, monkeypatch
):
    version = _working(db_session)
    orchestrator.recover_orphaned_builds_on_startup(db_session, surviving={version.id})
    released: list[str] = []
    monkeypatch.setattr(turn_survival, "_wait", AsyncMock())
    monkeypatch.setattr(turn_survival, "_follow", AsyncMock())
    monkeypatch.setattr(turn_survival, "release", AsyncMock(side_effect=lambda t: released.append(t.container)))
    turn = turn_survival.LiveTurn("nex-build-acme-ab12cd", "acme", "ab12cd", version.id)

    await asyncio.gather(*turn_survival.start([turn], []))

    assert released == ["nex-build-acme-ab12cd"]
    assert [m.content for m in _msgs(db_session, version.id)][-1] == turn_survival.WENT_ON
    assert dispatched == [version.id]


async def test_the_activity_of_a_surviving_turn_reaches_the_screens(monkeypatch):
    """„Živá aktivita na chvíľu zastane a potom sa doplní“ — from the turn's own output, the frames a dispatch sends."""
    lines = [
        b'{"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Read"}]}}\n',
        b"not json\n",
        b'{"type": "result", "result": "ok"}\n',
    ]

    class _Output:
        def __init__(self):
            self._lines = iter(lines)

        def __aiter__(self):
            return self

        async def __anext__(self):
            try:
                return next(self._lines)
            except StopIteration:
                raise StopAsyncIteration from None

    proc = SimpleNamespace(stdout=_Output(), returncode=0, kill=lambda: None)
    launched = AsyncMock(return_value=proc)
    monkeypatch.setattr(turn_survival.asyncio, "create_subprocess_exec", launched)
    seen: list[dict] = []

    async def _on_event(evt: dict) -> None:
        seen.append(evt)

    await turn_survival._follow(
        turn_survival.LiveTurn("nex-build-acme-ab12cd", "acme", "ab12cd", uuid.uuid4()), _on_event
    )

    assert launched.call_args.args[:6] == ("docker", "logs", "--follow", "--since", "1s", "nex-build-acme-ab12cd")
    assert [evt["type"] for evt in seen] == ["assistant", "result"]
