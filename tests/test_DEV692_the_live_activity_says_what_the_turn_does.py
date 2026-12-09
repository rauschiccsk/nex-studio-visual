"""DEV-692 — the live activity says what an agent's turn does and what it hands in, never a bare „pracuje…“.

09.12.2026 NEX DualBook 0.5.0 built its task plan in 11 turns (a skeleton and 10 features) between 10:33 and 10:39 UTC;
the live activity showed 11 times „pracuje…“ and „pripravuje výsledok úlohy“, while the cockpit knew which feature it
planned and how many tasks came of it. The Director: „…tieto informácie čo sú na obrazovke nehovoria o ničom, dalo by
sa tam doplniť aj nejaké relevantné informácie?“
"""

from __future__ import annotations

import inspect
import uuid
from types import SimpleNamespace

import pytest

from backend.services import orchestrator, pipeline_activity, pipeline_runner
from backend.services.pipeline_activity import activity_line, build_task_activity, plan_feat_activity, turn_line


def _handed_in(**inp) -> str:
    return activity_line(
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "StructuredOutput", "input": inp}]}}
    )[0]


@pytest.mark.parametrize(
    ("inp", "said"),
    [
        ({"tasks": [{}]}, "odovzdáva 1 úlohu"),
        ({"tasks": [{}, {}]}, "odovzdáva 2 úlohy"),
        ({"tasks": [{}] * 5}, "odovzdáva 5 úloh"),
        ({"epics": [{"feats": [{}, {}]}, {"feats": [{}]}]}, "odovzdáva kostru plánu: 2 epiky, 3 funkcie"),
        ({"kind": "gate_report"}, "odovzdáva výsledok fázy"),
        ({"result": {"kind": "verdict"}}, "odovzdáva posudok"),
        ({"kind": "question"}, "kladie otázku"),
        ({"kind": "done"}, "hlási hotovú úlohu"),
        ({"kind": "consultation"}, "pripravuje otázky na rozhodnutie"),
    ],
)
def test_what_a_turn_hands_in_is_said_by_what_it_carries(inp, said):
    assert _handed_in(**inp) == said


def test_a_turn_says_what_it_does_by_role_and_phase_never_a_bare_working():
    lines = {turn_line(role, stage) for role in ("ai_agent", "auditor") for stage in pipeline_activity.TURN_STAGES}

    assert "pracuje…" not in lines
    assert turn_line("ai_agent", "priprava") == "píše Špecifikáciu"
    assert turn_line("auditor", "verifikacia") == "overuje verziu"
    assert turn_line("ai_agent", "neznama") == "pracuje na fáze neznama"


def test_a_planned_feature_and_a_built_task_are_named():
    assert plan_feat_activity("Skúšobné údaje podľa dopytu", 4, 10) == (
        "plánuje úlohy funkcie „Skúšobné údaje podľa dopytu“ (4 z 10)"
    )
    task = SimpleNamespace(number="2.1.1", title="Stav spojení")
    assert build_task_activity(task) == "programuje úlohu 2.1.1 „Stav spojení“"


async def test_the_turn_s_line_reaches_the_screen_and_the_handing_in_names_it(monkeypatch):
    sent: list[dict] = []

    async def broadcast(version_id, frame):
        sent.append(frame)

    monkeypatch.setattr(pipeline_runner.registry, "broadcast", broadcast)
    on_event = pipeline_runner._activity_callback(uuid.uuid4(), "programovanie", "ai_agent")

    await on_event({"type": "active_role", "_role": "ai_agent", "line": "programuje úlohu 2.1.1 „Stav spojení“"})
    await on_event({"type": "active_role", "_role": "ai_agent"})
    await on_event(
        {
            "type": "assistant",
            "_role": "ai_agent",
            "message": {"content": [{"type": "tool_use", "name": "StructuredOutput", "input": {"x": 1}}]},
        }
    )

    assert [f["line"] for f in sent if f.get("type") == "agent_activity"] == [
        "programuje úlohu 2.1.1 „Stav spojení“",
        "programuje",
        "odovzdáva výsledok — programuje",
    ]


def test_every_turn_start_the_engine_announces_carries_its_line():
    """The guard: the engine announces a turn only through ``_turn_event`` — a bare ``active_role`` never leaves it."""
    source = inspect.getsource(orchestrator)

    assert source.count('{"type": "active_role"}') == 0
    assert source.count("_turn_event(") >= 3  # the definition and both announcements


async def test_the_turn_of_a_task_is_announced_with_the_task(monkeypatch):
    seen: dict = {}

    async def turn(db, **kw):
        seen.update(kw)
        return None

    monkeypatch.setattr(orchestrator, "invoke_agent_with_parse_retry", turn)
    task = SimpleNamespace(id=uuid.uuid4(), number="2.1.1", title="Stav spojení")

    await orchestrator._dispatch_build_turn(
        None,
        version_id=uuid.uuid4(),
        task=task,
        attempt=1,
        prompt="p",
        mode="conversation",
        on_event=None,
        on_message=None,
    )

    assert seen["activity"] == "programuje úlohu 2.1.1 „Stav spojení“"


def test_the_plan_announces_its_skeleton_and_each_feature():
    source = inspect.getsource(orchestrator)

    assert 'activity="zostavuje kostru plánu úloh"' in source
    assert "activity=pipeline_activity.plan_feat_activity(feat.title, number, len(feat_refs))" in source
