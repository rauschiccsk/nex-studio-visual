"""Run of a Poradca question from saving to the answer (ICCINT-167, design §4.1).

Instead of ``docker run … claude`` a substitute script runs that behaves like Claude Code: it calls a Poradca tool
through the socket (like the intermediary in the container), prints the ``stream-json`` progress and finally a result
with usage. Everything else — saving, progress, filter, concurrency, stopping — is real.
"""

from __future__ import annotations

import asyncio
import json
import sys
import textwrap
import uuid
from pathlib import Path

import pytest
from sqlalchemy import event

from backend.db.models.foundation import User
from backend.db.models.poradca import PoradcaConversation, PoradcaMessage
from backend.db.models.projects import Project
from backend.services import build_db, build_sandbox
from backend.services.poradca import runner, sandbox, tools
from backend.services.poradca.mcp_server import Tool

FAKE_SECRET = "fake-oauth-token-for-tests-0001"

FAKE_CLAUDE = textwrap.dedent(
    """
    import datetime, json, os, socket, sys, time
    sock_path, mode, transcript = sys.argv[1], sys.argv[2], sys.argv[3]
    def out(o): print(json.dumps(o), flush=True)
    # Ako Claude Code: dokončená správa ide do záznamu sedenia s konečnou spotrebou, súčet sedenia
    # (cost-state) až na konci DOKONČENÉHO behu — zastavený beh ho nezapíše.
    USAGE = {"input_tokens": 120, "output_tokens": 30,
             "cache_read_input_tokens": 5000, "cache_creation_input_tokens": 200}
    def note(o):
        with open(transcript, "a") as t:
            t.write(json.dumps(o) + "\\n")
    note({"type": "assistant", "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
          "message": {"id": "msg-%f" % time.time(), "model": "claude-opus-test", "usage": USAGE}})
    s = socket.socket(socket.AF_UNIX); s.connect(sock_path); f = s.makefile("rw")
    f.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                        "params": {"name": "stavba", "arguments": {"verzia": "1.0.0"}}}) + "\\n"); f.flush()
    reply = json.loads(f.readline())
    out({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": "a", "name": "Read", "input": {"file_path": "/opt/projects/demo/app.py"}},
        {"type": "tool_use", "id": "b", "name": "mcp__poradca__stavba", "input": {}}]}})
    if mode == "slow":
        time.sleep(60)
    text = "Agent stojí na teste. " + reply["result"]["content"][0]["text"]
    total = {"inputTokens": 0, "outputTokens": 0, "cacheReadInputTokens": 0,
             "cacheCreationInputTokens": 0, "costUSD": 0.0}
    if os.path.exists(transcript):
        for line in open(transcript):
            row = json.loads(line)
            if row.get("type") == "cost-state":
                total = row["modelUsage"]["claude-opus-test"]
    total = {"inputTokens": total["inputTokens"] + 120, "outputTokens": total["outputTokens"] + 30,
             "cacheReadInputTokens": total["cacheReadInputTokens"] + 5000,
             "cacheCreationInputTokens": total["cacheCreationInputTokens"] + 200,
             "costUSD": round(total["costUSD"] + 0.0123, 9)}
    note({"type": "cost-state", "totalCostUSD": total["costUSD"], "modelUsage": {"claude-opus-test": total}})
    out({"type": "result", "result": text, "is_error": False,
         "usage": {"input_tokens": 120, "output_tokens": 30},
         "modelUsage": {"claude-opus-test": {"inputTokens": 120, "outputTokens": 30}}})
    """
)


class _Ctx:
    """``SessionLocal()`` for the test: returns the same isolated session and does not close it."""

    def __init__(self, session):
        self._s = session

    def __enter__(self):
        return self._s

    def __exit__(self, *exc):
        return False


@pytest.fixture()
def world(db_session, tmp_path, short_dir, monkeypatch):
    user = User(
        username=f"u_{uuid.uuid4().hex[:8]}",
        email=f"{uuid.uuid4().hex[:8]}@example.com",
        password_hash="x",
        role="ri",
        first_name="Tibor",
    )
    db_session.add(user)
    db_session.flush()
    project = Project(
        name=f"Demo {uuid.uuid4().hex[:8]}",
        slug=f"demo-{uuid.uuid4().hex[:6]}",
        type="standard",
        auth_mode="password",
        description="d",
        created_by=user.id,
    )
    db_session.add(project)
    db_session.flush()

    monkeypatch.setattr(runner, "SessionLocal", lambda: _Ctx(db_session))
    monkeypatch.setattr(tools, "SessionLocal", lambda: _Ctx(db_session))
    monkeypatch.setattr(runner, "known_secret_values", lambda db, p: [FAKE_SECRET])
    monkeypatch.setattr(runner, "max_concurrent", lambda db: 3)

    data = short_dir / "poradca"
    data.mkdir()
    monkeypatch.setattr(sandbox.settings, "poradca_data_dir", str(data))
    monkeypatch.setattr(sandbox, "project_dirs", lambda slug: ("/opt/projects/demo", str(tmp_path)))
    monkeypatch.setattr(sandbox, "prepare", lambda cid, tok: (data / "s", _mk(data / "run" / tok)))
    monkeypatch.setattr(sandbox, "overlay_paths", lambda d: [])

    async def _noop(*a, **k):
        return "10.77.0.0/24"

    monkeypatch.setattr(build_db, "create_fenced_network", _noop)
    monkeypatch.setattr(build_db, "remove_network", _noop)
    monkeypatch.setattr(build_sandbox, "reap_container", _noop)
    monkeypatch.setattr(runner, "_charter_text", lambda project_type, template=None, languages=(): "charta")

    script = tmp_path / "fake_claude.py"
    script.write_text(FAKE_CLAUDE)
    mode = {"value": "fast"}

    def _argv(**kw):
        sock = str(sandbox.run_dir(kw["token"]) / sandbox.SOCKET_NAME)
        sessions = _mk(sandbox.session_dir(kw["conversation_id"]))
        transcript = sessions / f"{kw['call'].claude_session_id}.jsonl"
        return [sys.executable, str(script), sock, mode["value"], str(transcript)]

    monkeypatch.setattr(sandbox, "run_argv", _argv)

    async def _stavba(args):
        return f"fáza programovanie; token {FAKE_SECRET}"

    monkeypatch.setattr(
        tools,
        "build_tools",
        lambda **kw: [Tool("stavba", "Stav", {"type": "object"}, _stavba, lambda a: "verzia 1.0.0")],
    )
    conversation = runner.new_conversation(db_session, project=project, author=user, version_id=None, title="t")
    db_session.commit()
    return {"user": user, "conversation": conversation, "db": db_session, "mode": mode}


def _mk(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


async def _finish(answer_id: uuid.UUID) -> None:
    entry = runner._running.get(answer_id)
    if entry is not None and entry.task is not None:
        await asyncio.wait_for(entry.task, timeout=30)


async def test_question_runs_to_a_filtered_answer_with_steps_and_usage(world):
    db = world["db"]
    queue = runner.hub.subscribe(world["conversation"].id)
    human, answer = runner.ask(db, world["conversation"], "Prečo agent stojí?", world["user"])
    await _finish(answer.id)
    db.expire_all()
    stored = db.get(PoradcaMessage, answer.id)
    assert stored.status == "done", stored.error
    # Both the tool output and the answer passed through the filter: a known secret is stored nowhere.
    assert FAKE_SECRET not in stored.content and "‹skryté›" in stored.content
    assert "Agent stojí na teste" in stored.content
    # Steps: a built-in tool from the progress, a Poradca tool from the server (once, not twice), without content.
    assert stored.steps == [{"tool": "stavba", "target": "verzia 1.0.0"}, {"tool": "Read", "target": "app.py"}]
    # ICCINT-168: usage from the session transcript — difference of totals, incl. cache and the Claude Code price.
    assert stored.usage == {
        "input_tokens": 120,
        "output_tokens": 30,
        "model": "claude-opus-test",
        "parts": [
            {
                "model": "claude-opus-test",
                "input_tokens": 120,
                "output_tokens": 30,
                "cache_read_tokens": 5000,
                "cache_write_tokens": 200,
                "cost_usd": 0.0123,
                "web_search_requests": 0,
            }
        ],
    }
    assert stored.duration_seconds is not None and stored.finished_at is not None
    events = []
    while not queue.empty():
        events.append(queue.get_nowait())
    assert [e["type"] for e in events] == ["step", "step", "finished"]
    assert all(FAKE_SECRET not in json.dumps(e) for e in events)
    runner.hub.unsubscribe(world["conversation"].id, queue)


async def test_second_question_waits_for_the_first(world):
    db = world["db"]
    _human, answer = runner.ask(db, world["conversation"], "Prvá", world["user"])
    with pytest.raises(runner.PoradcaBusy):
        runner.ask(db, world["conversation"], "Druhá", world["user"])
    await _finish(answer.id)


async def test_stop_kills_the_run_and_records_stopped(world):
    db = world["db"]
    world["mode"]["value"] = "slow"
    _human, answer = runner.ask(db, world["conversation"], "Pomaly", world["user"])
    for _ in range(100):
        entry = runner._running.get(answer.id)
        if entry is not None and entry.process is not None and entry.steps:
            break
        await asyncio.sleep(0.05)
    assert await runner.stop(answer.id) is True
    await _finish(answer.id)
    db.expire_all()
    stopped = db.get(PoradcaMessage, answer.id)
    assert stopped.status == "stopped"
    # ICCINT-168: a stopped answer is not free — its finished messages from the session transcript, no Claude Code price
    # (it does not add it to the total); the price list prices it.
    assert stopped.usage["parts"] == [
        {
            "model": "claude-opus-test",
            "input_tokens": 120,
            "output_tokens": 30,
            "cache_read_tokens": 5000,
            "cache_write_tokens": 200,
            "cost_usd": None,
            "web_search_requests": 0,
        }
    ]
    assert await runner.stop(answer.id) is False


async def test_a_second_answer_costs_only_itself_not_the_whole_conversation(world):
    """ICCINT-168: on session resume Claude Code reports the sum FOR THE WHOLE CONVERSATION. The second answer must not
    pay for the first one too — its usage is the difference of totals before and after it."""
    db = world["db"]
    for question in ("Prvá", "Druhá"):
        _human, answer = runner.ask(db, world["conversation"], question, world["user"])
        await _finish(answer.id)
    db.expire_all()
    second = db.get(PoradcaMessage, answer.id)
    assert second.status == "done", second.error
    assert [(p["output_tokens"], p["cost_usd"]) for p in second.usage["parts"]] == [(30, 0.0123)]


async def test_timeout_records_a_sentence_not_a_hang(world, monkeypatch):
    db = world["db"]
    world["mode"]["value"] = "slow"
    monkeypatch.setattr(runner.settings, "poradca_question_timeout", 1)
    _human, answer = runner.ask(db, world["conversation"], "Pomaly", world["user"])
    await _finish(answer.id)
    db.expire_all()
    stored = db.get(PoradcaMessage, answer.id)
    assert stored.status == "failed" and "strop" in stored.error


async def test_unavailable_sandbox_fails_loudly_and_never_runs_without_it(world, monkeypatch):
    db = world["db"]

    def _boom(cid, tok):
        raise sandbox.PoradcaUnavailable("chýba priečinok Poradcu")

    monkeypatch.setattr(sandbox, "prepare", _boom)
    _human, answer = runner.ask(db, world["conversation"], "Ahoj", world["user"])
    await _finish(answer.id)
    db.expire_all()
    stored = db.get(PoradcaMessage, answer.id)
    assert stored.status == "failed" and "chýba priečinok Poradcu" in stored.error


async def test_concurrency_cap_queues_and_says_why(world, monkeypatch):
    db = world["db"]
    monkeypatch.setattr(runner, "max_concurrent", lambda db: 1)
    await runner._slots.acquire(1)  # somebody else is running right now
    try:
        _human, answer = runner.ask(db, world["conversation"], "Čakám?", world["user"])
        for _ in range(100):
            entry = runner._running.get(answer.id)
            if entry is not None and entry.steps:
                break
            await asyncio.sleep(0.02)
        assert entry.steps[0]["tool"] == "rad" and "najviac 1" in entry.steps[0]["target"]
    finally:
        await runner._slots.release()
    await _finish(answer.id)
    db.expire_all()
    assert db.get(PoradcaMessage, answer.id).status == "done"


def _interrupted(db, conversation, question: str | None) -> PoradcaMessage:
    """A question and its answer as an update left them: the answer ``running``, half written, with steps."""
    if question is not None:
        db.add(PoradcaMessage(conversation_id=conversation.id, author="human", content=question, status="done"))
        db.flush()
    answer = PoradcaMessage(
        conversation_id=conversation.id,
        author="poradca",
        content="Začiatok odpovede",
        steps=[{"tool": "Read", "target": "app.py"}],
        status="running",
    )
    db.add(answer)
    db.commit()
    return answer


async def test_an_answer_an_update_interrupted_is_asked_again_and_finished(world):
    """DEV-578 — the person who asked does not ask twice: the interrupted answer runs again and is saved."""
    db = world["db"]
    answer = _interrupted(db, world["conversation"], "Prečo agent stojí?")

    interrupted = runner.interrupted_answers(db)

    assert [(i.answer_id, i.user_id, i.first, i.on_done) for i in interrupted] == [
        (answer.id, world["user"].id, True, None)
    ]
    assert interrupted[0].question == f"{runner.REASKED}\n\nPrečo agent stojí?"
    db.refresh(answer)
    assert (answer.status, answer.content, answer.steps) == ("running", "", []), "the half answer is not shown"

    runner.ask_again(interrupted)
    await _finish(answer.id)
    db.expire_all()
    stored = db.get(PoradcaMessage, answer.id)
    assert stored.status == "done", stored.error
    assert "Agent stojí na teste" in stored.content


def test_an_answer_whose_question_is_gone_is_closed_with_the_reason(world):
    db = world["db"]
    answer = _interrupted(db, world["conversation"], None)

    assert runner.interrupted_answers(db) == []
    db.refresh(answer)
    assert (answer.status, answer.error) == (
        "failed",
        "Odpoveď prerušila aktualizácia NEX Studio Visual a otázku sa nepodarilo položiť znova (otázka ani rozhovor "
        "už nie sú). Opýtaj sa znova.",
    )


def test_an_answer_the_agreement_waits_for_goes_on_into_the_agreement(world):
    """The agreement of the Staviteľ and Poradca asked this question for a build — its answer must reach the build."""
    from backend.db.models.agreement import Agreement
    from backend.services import agreement
    from tests.test_orchestrator_v2_dispatch_lifecycle import _make_version

    db = world["db"]
    answer = _interrupted(db, world["conversation"], "Dohoda so Staviteľom (kolo 1 z 3)")
    version, _ = _make_version(db)
    db.add(
        Agreement(
            version_id=version.id, stage="programovanie", kind="question", subject_seq=1, answer_message_id=answer.id
        )
    )
    db.commit()

    assert [i.on_done for i in runner.interrupted_answers(db)] == [agreement.settle]


async def test_every_step_passes_the_secret_filter_before_db_and_websocket(world):
    """Finding of the 05.10.2026 review: the steps of built-in tools (Grep pattern, Read path) went to the database
    and the browser unfiltered. Now ``_record_step`` filters all steps in one place."""
    from backend.services.poradca.secrets_filter import SecretFilter

    db = world["db"]
    msg = PoradcaMessage(conversation_id=world["conversation"].id, author="poradca", content="", status="running")
    db.add(msg)
    db.commit()
    entry = runner._Running(conversation_id=world["conversation"].id, secret_filter=SecretFilter([FAKE_SECRET]))
    queue = runner.hub.subscribe(world["conversation"].id)
    await runner._record_step(entry, msg.id, "Grep", f"„{FAKE_SECRET}“ v celý projekt")
    db.refresh(msg)
    assert FAKE_SECRET not in json.dumps(msg.steps) and "‹skryté›" in msg.steps[0]["target"]
    assert FAKE_SECRET not in json.dumps(queue.get_nowait())
    runner.hub.unsubscribe(world["conversation"].id, queue)


async def test_a_question_into_a_deleted_conversation_never_starts(world):
    # Question and deletion both go through the conversation's row lock: nothing is saved or started in a deleted one.
    db = world["db"]
    await runner.delete_conversation(db, world["conversation"])
    with pytest.raises(runner.ConversationGone):
        runner.ask(db, world["conversation"], "Ešte jedna", world["user"])
    assert db.query(PoradcaMessage).filter(PoradcaMessage.conversation_id == world["conversation"].id).count() == 0
    assert not any(e.conversation_id == world["conversation"].id for e in runner._running.values())


async def test_delete_refuses_while_the_real_run_is_going_then_succeeds(world):
    db = world["db"]
    world["mode"]["value"] = "slow"
    _human, answer = runner.ask(db, world["conversation"], "Pomaly", world["user"])
    with pytest.raises(runner.PoradcaBusy):
        await runner.delete_conversation(db, world["conversation"])
    for _ in range(100):
        entry = runner._running.get(answer.id)
        if entry is not None and entry.process is not None and entry.steps:
            break
        await asyncio.sleep(0.05)
    assert await runner.stop(answer.id) is True
    await _finish(answer.id)
    db.expire_all()
    await runner.delete_conversation(db, world["conversation"])
    assert db.get(PoradcaMessage, answer.id).content == ""


def test_rename_after_a_delete_writes_nothing_back(world):
    # An edit that passed the access check before the deletion and writes only after it (it was waiting for the lock).
    db = world["db"]
    conversation = world["conversation"]
    asyncio.run(runner.delete_conversation(db, conversation))
    with pytest.raises(runner.ConversationGone):
        runner.edit_conversation(db, conversation, title="Heslo do UAT je …")
    db.expire_all()
    assert db.get(PoradcaConversation, conversation.id).title == runner.DELETED_TITLE


async def test_ask_and_delete_take_the_row_lock(world):
    """The row lock is what orders the question and the deletion; in a single test session it is visible only
    in the sent command."""
    db = world["db"]
    statements: list[str] = []

    def _seen(conn, cursor, statement, *a):
        statements.append(statement)

    engine = db.get_bind()
    event.listen(engine, "before_cursor_execute", _seen)
    try:
        _human, answer = runner.ask(db, world["conversation"], "Prvá", world["user"])
        await _finish(answer.id)
        asked = [st for st in statements if "FOR UPDATE" in st and "poradca_conversations" in st]
        statements.clear()
        db.expire_all()
        await runner.delete_conversation(db, world["conversation"])
        deleted = [st for st in statements if "FOR UPDATE" in st and "poradca_conversations" in st]
    finally:
        event.remove(engine, "before_cursor_execute", _seen)
    assert asked and deleted


async def test_a_failed_database_write_puts_the_transcript_back(world, monkeypatch):
    db = world["db"]
    conversation = world["conversation"]
    record = sandbox.session_dir(conversation.id)
    record.mkdir(parents=True)
    (record / "t.jsonl").write_text("{}")

    def _boom():
        raise RuntimeError("databáza spadla")

    with monkeypatch.context() as m:  # not ``undo()`` — it would also revert the redirect from the ``world`` fixture
        m.setattr(db, "commit", _boom)
        with pytest.raises(RuntimeError):
            await runner.delete_conversation(db, conversation)
    assert (record / "t.jsonl").read_text() == "{}"
    assert not sandbox.trash_dir().exists() or not any(sandbox.trash_dir().iterdir())
    db.expire_all()
    assert db.get(PoradcaConversation, conversation.id).deleted_at is None


async def test_delete_tells_open_tabs(world):
    queue = runner.hub.subscribe(world["conversation"].id)
    try:
        await runner.delete_conversation(world["db"], world["conversation"])
        assert queue.get_nowait() == {"type": "deleted"}
    finally:
        runner.hub.unsubscribe(world["conversation"].id, queue)


# ── DEV-30: a conversation started under an older charter gets the current one ────────────────────────────────
#
# Claude Code takes the charter (--append-system-prompt) only on a conversation's first question; on --resume it
# ignores a new one (measured 08.10.2026: a rule appended on resume — "start every answer with GAMA" — was not
# followed). The Director asked in a conversation from the morning, so the new rule never reached it.


def _capture_calls(monkeypatch) -> list:
    calls: list = []
    patched = sandbox.run_argv

    def _capture(**kw):
        calls.append(kw["call"])
        return patched(**kw)

    monkeypatch.setattr(sandbox, "run_argv", _capture)
    return calls


async def _ask(world, question: str) -> None:
    _, answer = runner.ask(world["db"], world["conversation"], question, world["user"])
    await _finish(answer.id)
    world["db"].expire_all()
    assert world["db"].get(PoradcaMessage, answer.id).status == "done"


async def test_a_changed_charter_reaches_a_running_conversation_once(world, monkeypatch):
    calls = _capture_calls(monkeypatch)
    await _ask(world, "Prvá otázka")
    assert calls[0].charter_text == "charta"  # the first question starts the session with the charter
    await _ask(world, "Druhá otázka")
    assert calls[1].charter_text is None and "charta" not in calls[1].prompt  # unchanged → nothing repeated

    monkeypatch.setattr(
        runner,
        "_charter_text",
        lambda project_type, template=None, languages=(): "charta v2 — pokyn len keď niečo chýba",
    )
    await _ask(world, "Tretia otázka")
    assert calls[2].charter_text is None  # on --resume an appended charter would be ignored
    assert "charta v2 — pokyn len keď niečo chýba" in calls[2].prompt
    assert calls[2].prompt.index("charta v2") < calls[2].prompt.index("Tretia otázka")
    await _ask(world, "Štvrtá otázka")
    assert "charta v2" not in calls[3].prompt  # once, not with every question


async def test_a_conversation_from_before_the_change_gets_the_charter_at_its_next_question(world, monkeypatch):
    calls = _capture_calls(monkeypatch)
    await _ask(world, "Prvá otázka")
    world["conversation"].charter_sha = None  # as every conversation started before DEV-30
    world["db"].commit()
    await _ask(world, "Druhá otázka")
    assert "charta" in calls[1].prompt


# ── DEV-318 Nápady: a question of a new idea ─────────────────────────────────────────────────────────────────────────


async def test_an_idea_question_runs_in_its_own_folder_with_the_idea_rules_and_tools(world, monkeypatch):
    """No project: the idea's folder, the rules of Nápady, the idea's tools and its title as the context line; the
    same conversation later moved to a project goes on there with the project's rules (DEV-30 refresh)."""
    from backend.db.models.idea import Idea
    from backend.services.poradca import idea_tools

    db = world["db"]
    idea = Idea(author_id=world["user"].id)
    db.add(idea)
    db.flush()
    conversation = runner.new_conversation(db, idea_id=idea.id, author=world["user"], version_id=None, title="Matrika")
    db.commit()
    seen: dict = {}
    data = sandbox.data_dir()
    monkeypatch.setattr(
        sandbox,
        "prepare",
        lambda cid, tok, idea_id=None: (seen.setdefault("prepared_for", idea_id), data / "s", _mk(data / "run" / tok))[
            1:
        ],
    )
    monkeypatch.setattr(runner, "_idea_charter_text", lambda: "charta návrhov")
    monkeypatch.setattr(idea_tools, "build_idea_tools", lambda **kw: seen.setdefault("tools_for", kw) and [])
    patched = sandbox.run_argv

    def _capture(**kw):
        seen.setdefault("calls", []).append(kw)
        return patched(**kw)

    monkeypatch.setattr(sandbox, "run_argv", _capture)

    _, answer = runner.ask(db, conversation, "Mám nápad na matriku.", world["user"])
    await _finish(answer.id)
    db.expire_all()

    assert db.get(PoradcaMessage, answer.id).status == "done"
    first = seen["calls"][0]
    assert (first["project_slug"], first["idea_id"], first["overlays"]) == (None, idea.id, [])
    assert first["call"].charter_text == "charta návrhov"
    assert first["call"].prompt.startswith(
        "[Kontext z NEX Studio Visual]\nRozhovor „Matrika“ — projekt zatiaľ neexistuje."
    )
    assert seen["prepared_for"] == idea.id
    # DEV-714: the Projektant's tools are bound to its conversation too — its question for Dedo lands there.
    assert seen["tools_for"] == {"user_id": world["user"].id, "conversation_id": conversation.id}

    # The idea ended in a project: the conversation goes on there, with the project's rules once (DEV-30).
    conversation = db.get(PoradcaConversation, conversation.id)
    conversation.project_id = world["conversation"].project_id
    db.commit()
    _, again = runner.ask(db, conversation, "A teraz v projekte?", world["user"])
    await _finish(again.id)
    second = seen["calls"][1]
    assert (second["project_slug"] is not None, second["idea_id"]) == (True, None)
    assert second["call"].charter_text is None  # resumed, not a new session
    assert second["call"].prompt.startswith("[Pravidlá Poradcu sa od začiatku tohto rozhovoru zmenili.")


async def test_a_turn_carrying_dedos_answer_from_another_conversation_says_so_and_delivers_it(world):
    """DEV-930 — the answer to a question Poradca asked in the Manažér's earlier conversation about the project goes
    into the turn of the new one, and the new one says that Poradca goes on with it."""
    from backend.services import dedo_questions

    db = world["db"]
    project = db.get(Project, world["conversation"].project_id)
    old = runner.new_conversation(db, project=project, author=world["user"], version_id=None, title="Siete")
    question = dedo_questions.ask(db, old.id, "poradca", "Na ktorej sieti beží Traefik?")
    dedo_questions.answer(db, question.id, "Na sieti nex-proxy-net.", "$ docker network ls → nex-proxy-net")
    db.commit()

    _human, answer = runner.ask(db, world["conversation"], "Ako to nasadíme?", world["user"])
    await _finish(answer.id)
    db.expire_all()

    stored = db.get(PoradcaMessage, answer.id)
    assert stored.status == "done", stored.error
    assert stored.steps[0] == {"tool": runner.DEDO_ANSWER_STEP, "target": "z rozhovoru „Siete“"}
    assert db.get(type(question), question.id).delivered_at is not None
