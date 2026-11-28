"""DEV-544 — the live activity of a build survives switching between builds: the server keeps the current run's lines
and hands them to every screen that connects.

28.11.2026, cockpit 5.0.0, the Director ran two builds side by side: „ak prepnem medzi vláknami, tak zmizne obsah živej
aktivity agenta a vypisuje "Agent sa štartuje"“. The activity went only to the screens watching at that moment and was
kept nowhere; the first frame a connecting screen got (the board) wiped what it had. On the proposal to keep the
current run's lines on the server: „Súhlasím“.
"""

from __future__ import annotations

import re
import uuid
from pathlib import Path

from backend.services.pipeline_ws import ACTIVITY_REPLAY, PipelineWsRegistry
from tests.test_pipeline_ws import _FakeWS

ROOT = Path(__file__).resolve().parents[1]


def _line(text: str) -> dict:
    return {"type": "agent_activity", "stage": "programovanie", "actor": "ai_agent", "kind": "status", "line": text}


async def test_the_current_runs_lines_are_kept_per_build_and_given_to_a_screen_that_connects():
    registry, a, b = PipelineWsRegistry(), uuid.uuid4(), uuid.uuid4()
    await registry.broadcast(a, _line("číta Špecifikáciu…"))
    await registry.broadcast(a, _line("píše skúšku…"))
    await registry.broadcast(b, _line("iná stavba"))

    frame = registry.snapshot_frame(a, {"state": None, "recent_messages": []})

    assert frame["type"] == "state_changed" and frame["board"] == {"state": None, "recent_messages": []}
    assert [x["line"] for x in frame["activity"]] == ["číta Špecifikáciu…", "píše skúšku…"]
    assert frame["activity"][0] == {
        "stage": "programovanie",
        "actor": "ai_agent",
        "kind": "status",
        "line": "číta Špecifikáciu…",
    }
    assert [x["line"] for x in registry.snapshot_frame(b, {})["activity"]] == ["iná stavba"]


async def test_nobody_watching_does_not_lose_the_lines():
    """The lines of the build you are not looking at — the case of the Director's switch."""
    registry, version = PipelineWsRegistry(), uuid.uuid4()
    watching = _FakeWS()
    await registry.connect(version, watching, uuid.uuid4())
    await registry.disconnect(version, watching)  # switched to the other build

    await registry.broadcast(version, _line("spúšťa skúšky…"))

    assert [x["line"] for x in registry.snapshot_frame(version, {})["activity"]] == ["spúšťa skúšky…"]


async def test_only_the_newest_lines_are_kept_as_many_as_the_screen_shows():
    registry, version = PipelineWsRegistry(), uuid.uuid4()
    for n in range(ACTIVITY_REPLAY + 7):
        await registry.broadcast(version, _line(f"riadok {n}"))

    lines = [x["line"] for x in registry.snapshot_frame(version, {})["activity"]]

    assert len(lines) == ACTIVITY_REPLAY and lines[0] == "riadok 7" and lines[-1] == f"riadok {ACTIVITY_REPLAY + 6}"
    screen = (ROOT / "frontend/src/hooks/usePipelineWs.ts").read_text(encoding="utf-8")
    assert re.search(rf"const _MAX_ACTIVITY = {ACTIVITY_REPLAY};", screen), "the screen shows as many lines as are kept"


async def test_a_state_change_ends_the_run_and_its_lines_and_helpers_go():
    registry, version = PipelineWsRegistry(), uuid.uuid4()
    helpers = {"type": "helpers", "stage": "programovanie", "count": 2, "line": "2 pomocníci", "helpers": ["a", "b"]}
    await registry.broadcast(version, _line("pracuje…"))
    await registry.broadcast(version, helpers)

    kept = registry.snapshot_frame(version, {})
    assert kept["helpers"] == {k: v for k, v in helpers.items() if k != "type"}

    for ending in (
        {"type": "state_changed", "state": {"status": "awaiting_manazer"}},
        {"type": "state_changed", "board": {}},
    ):
        await registry.broadcast(version, _line("pracuje…"))
        await registry.broadcast(version, helpers)
        await registry.broadcast(version, ending)
        ended = registry.snapshot_frame(version, {})
        assert (ended["activity"], ended["helpers"]) == ([], None)


async def test_a_message_or_a_screens_own_frame_leaves_the_lines_alone():
    registry, version = PipelineWsRegistry(), uuid.uuid4()
    await registry.broadcast(version, _line("pracuje…"))
    await registry.broadcast(version, {"type": "message_added", "message": {"id": "m1"}})

    assert [x["line"] for x in registry.snapshot_frame(version, {})["activity"]] == ["pracuje…"]


def test_the_socket_greets_a_connecting_screen_with_the_kept_lines():
    route = (ROOT / "backend/api/routes/pipeline.py").read_text(encoding="utf-8")

    assert "await websocket.send_json(registry.snapshot_frame(version_id, snapshot))" in route
    assert 'await websocket.send_json({"type": "state_changed", "board": snapshot})' not in route
