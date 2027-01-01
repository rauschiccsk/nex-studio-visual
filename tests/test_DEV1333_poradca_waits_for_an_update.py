"""DEV-1333 — while an update of NEX Studio Visual is under way no answer of Poradca starts; one running is waited for.

Director 01.01.2027: „…ak potrebuješ nasadiť novú verziu kokpitu, aby si vedel pozastaviť prácu a po nasadení znovu
pustiť.“ An answer's boundary is its end: the update waits for the answers that got a place (``poradca_answering``).
A question asked meanwhile waits before it gets one — and says why. Nothing of it started, so the restart asks it
after the update as it was asked — not as one the update interrupted (DEV-578) — and its step says it waited.
"""

from __future__ import annotations

import asyncio
import threading

import pytest

from backend.api.routes import health
from backend.config.settings import settings
from backend.db.models.poradca import PoradcaMessage
from backend.services import cockpit_update
from backend.services.poradca import runner, tools
from backend.services.poradca.mcp_server import Tool
from tests.test_poradca_runner import _finish, world  # noqa: F401 — the fixture is used by name

#: The step of an answer that waits for the update, and of one that has waited.
WAITS = {"tool": "rad", "target": runner.WAITS_FOR_UPDATE}
WAITED = {"tool": "rad", "target": runner.WAITED_FOR_UPDATE}


class _Locked:
    def __init__(self, session, lock):
        self._s, self._lock = session, lock

    def __enter__(self):
        self._lock.acquire()
        return self._s

    def __exit__(self, *exc):
        self._lock.release()
        return False


@pytest.fixture
def lock(world, monkeypatch):  # noqa: F811
    # One turn for every thread on the test's one session — the update's watch, the answer's own writes and the test:
    # the cockpit gives each thread its own session. With the update's watch alone in turn, the answer wrote its step
    # while the watch read, and the answer failed on "This session is provisioning a new connection" (CI, DEV-1331).
    held = threading.RLock()
    for module in (cockpit_update, runner, tools):
        monkeypatch.setattr(module, "SessionLocal", lambda: _Locked(world["db"], held))
    monkeypatch.setattr(settings, "update_pause_poll_seconds", 0.02)
    return held


async def _waits(answer_id) -> runner._Running:
    for _ in range(250):
        entry = runner._running.get(answer_id)
        if entry is not None and entry.steps:
            return entry
        await asyncio.sleep(0.02)
    raise AssertionError("the answer said nothing")


async def test_a_question_asked_while_an_update_is_under_way_waits_for_it_and_then_is_answered(world, lock):  # noqa: F811
    db = world["db"]
    with lock:
        cockpit_update.begin(db, 1200)

    _human, answer = runner.ask(db, world["conversation"], "Prečo agent stojí?", world["user"])
    entry = await _waits(answer.id)
    await asyncio.sleep(0.2)  # a while of the update

    assert entry.steps == [WAITS]
    assert runner._slots.active == 0, "it took no place — the update does not wait for it"
    with lock:
        assert health.busy(db)["poradca_answering"] == 0
        db.expire_all()
        held = db.get(PoradcaMessage, answer.id)
        assert (held.status, held.content, held.steps) == ("running", "", [WAITS]), "what a restart finds of it"
        cockpit_update.withdraw(db)
    await _finish(answer.id)

    db.expire_all()
    stored = db.get(PoradcaMessage, answer.id)
    assert stored.status == "done", stored.error
    assert "Agent stojí na teste" in stored.content
    assert stored.steps[0] == WAITED, "once it went on, its step says it waited for the update"


def _left_by_the_restart(db, conversation, steps: list[dict]) -> PoradcaMessage:
    """A question and its answer as the restart of the update left them: ``running``, nothing written, *steps*."""
    db.add(PoradcaMessage(conversation_id=conversation.id, author="human", content="Prečo agent stojí?", status="done"))
    db.flush()
    answer = PoradcaMessage(
        conversation_id=conversation.id, author="poradca", content="", steps=steps, status="running"
    )
    db.add(answer)
    db.commit()
    return answer


@pytest.fixture
def asked(monkeypatch) -> list[str]:
    """The questions Poradca is given, as they reach him."""
    seen: list[str] = []
    real = runner._prompt

    def _prompt(scope, asker, question, *rest):
        seen.append(question)
        return real(scope, asker, question, *rest)

    monkeypatch.setattr(runner, "_prompt", _prompt)
    return seen


async def test_an_answer_the_update_held_starts_after_the_restart_as_asked_and_says_it_waited(world, asked):  # noqa: F811
    db = world["db"]
    answer = _left_by_the_restart(db, world["conversation"], [WAITS])

    interrupted = runner.interrupted_answers(db)

    assert [i.question for i in interrupted] == ["Prečo agent stojí?"], "not asked as one the update interrupted"
    db.refresh(answer)
    assert (answer.status, answer.steps) == ("running", [WAITED])

    runner.ask_again(interrupted)
    await _finish(answer.id)
    db.expire_all()
    stored = db.get(PoradcaMessage, answer.id)
    assert stored.status == "done", stored.error
    assert stored.steps[0] == WAITED and len(stored.steps) > 1, "the step it waited with, then the answer's own"
    assert asked == ["Prečo agent stojí?"]


async def test_an_answer_cut_off_after_it_went_on_from_its_wait_is_asked_again_as_interrupted(world, asked):  # noqa: F811
    """Once past its wait it may have started — what its session holds is not known, so it is asked again whole."""
    db = world["db"]
    answer = _left_by_the_restart(db, world["conversation"], [WAITED])

    interrupted = runner.interrupted_answers(db)

    assert [i.question for i in interrupted] == [f"{runner.REASKED}\n\nPrečo agent stojí?"]
    db.refresh(answer)
    assert answer.steps == []


async def test_an_answer_that_runs_when_the_update_begins_runs_to_its_end(world, lock, monkeypatch):  # noqa: F811
    db = world["db"]
    seen: dict[str, int] = {}

    async def _stavba(args):
        """The update begins while the answer runs — in the middle of its tool call."""
        with lock:
            cockpit_update.begin(db, 1200)
        seen["answering"] = runner._slots.active
        return "fáza programovanie"

    monkeypatch.setattr(
        tools,
        "build_tools",
        lambda **kw: [Tool("stavba", "Stav", {"type": "object"}, _stavba, lambda a: "verzia 1.0.0")],
    )
    _human, answer = runner.ask(db, world["conversation"], "Prečo agent stojí?", world["user"])
    await _finish(answer.id)

    assert seen == {"answering": 1}, "it held its place while the update was under way — the update waits for it"
    db.expire_all()
    stored = db.get(PoradcaMessage, answer.id)
    assert stored.status == "done", stored.error
    assert "rad" not in [step["tool"] for step in stored.steps]
    with lock:
        assert cockpit_update.announced(db), "the update still stands; the answer was not cut off by it"
        cockpit_update.withdraw(db)


async def test_an_answer_the_update_meets_again_at_its_place_waits_again_and_says_it_once(world, monkeypatch):  # noqa: F811
    """The pause ended and began again before the answer took its place: it waits once more — one step, not two."""
    db = world["db"]
    #: The answer's looks at the update: it waits; at its place the update stands again; it waits once more; then none.
    looks: list[bool] = []

    def _announced(db=None):
        looks.append(len(looks) < 3)
        return looks[-1]

    async def _no_wait():
        return 0.0

    monkeypatch.setattr(cockpit_update, "announced", _announced)
    monkeypatch.setattr(cockpit_update, "wait_out", _no_wait)

    _human, answer = runner.ask(db, world["conversation"], "Prečo agent stojí?", world["user"])
    await _finish(answer.id)

    db.expire_all()
    stored = db.get(PoradcaMessage, answer.id)
    assert stored.status == "done", stored.error
    assert looks == [True, True, True, False]
    assert [step for step in stored.steps if step["tool"] == "rad"] == [WAITED]
