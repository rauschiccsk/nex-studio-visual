"""DEV-1333 — while an update of NEX Studio Visual is under way no answer of Poradca starts; one running is waited for.

Director 01.01.2027: „…ak potrebuješ nasadiť novú verziu kokpitu, aby si vedel pozastaviť prácu a po nasadení znovu
pustiť.“ An answer's boundary is its end: the update waits for the answers that got a place (``poradca_answering``).
A question asked meanwhile waits before it gets one — and says why; the restart asks it again (DEV-578), nothing of it
having started.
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
    held = threading.Lock()
    monkeypatch.setattr(cockpit_update, "SessionLocal", lambda: _Locked(world["db"], held))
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

    assert entry.steps == [{"tool": "rad", "target": runner.WAITS_FOR_UPDATE}]
    assert runner._slots.active == 0, "it took no place — the update does not wait for it"
    with lock:
        assert health.busy(db)["poradca_answering"] == 0
        cockpit_update.withdraw(db)
    await _finish(answer.id)

    db.expire_all()
    stored = db.get(PoradcaMessage, answer.id)
    assert stored.status == "done", stored.error
    assert "Agent stojí na teste" in stored.content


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
