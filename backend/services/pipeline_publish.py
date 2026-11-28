"""The one path an action takes to the engine and out to the screens — for the Manažér's click and for the agreement.

Extracted from the pipeline route (ICCINT-24 gave the action a second caller and kept ONE path: apply, commit,
broadcast the new state and every message the action wrote, schedule the background dispatch with the action's own
directive). DEV-540 adds a third caller: the agreement of the Staviteľ and Poradca applies Poradca's answer the same
way the Manažér's click does — a caller that skipped any step would be a button that half-works.
"""

from __future__ import annotations

import uuid
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db.models.foundation import User
from backend.db.models.pipeline import PipelineMessage, PipelineState

#: ICCINT-163: what an action meets while the runner still works on the version.
RUNNER_BUSY = "Staviteľ ešte pracuje — počkaj, kým dokončí rozrobenú úlohu a zastane. Nič sa neodoslalo."


class RunnerBusy(Exception):
    """The runner still works on this version — the action would lose its words (ICCINT-163)."""


def message_ids(db: Session, version_id: uuid.UUID) -> set[uuid.UUID]:
    """The messages the version has now — what an action writes is told apart by them."""
    return set(db.execute(select(PipelineMessage.id).where(PipelineMessage.version_id == version_id)).scalars())


async def announce(db: Session, version_id: uuid.UUID, before: set[uuid.UUID]) -> None:
    """The messages written since ``before`` to the screens of the version (DEV-540: Poradca in the agreement)."""
    from backend.schemas.pipeline import PipelineMessageRead
    from backend.services.pipeline_ws import registry

    rows = (
        db.execute(
            select(PipelineMessage)
            .where(PipelineMessage.version_id == version_id)
            .order_by(PipelineMessage.seq.desc())
            .limit(200)
        )
        .scalars()
        .all()
    )
    for message in [m for m in reversed(rows) if m.id not in before]:
        await registry.broadcast(
            version_id,
            {"type": "message_added", "message": PipelineMessageRead.model_validate(message).model_dump(mode="json")},
        )


async def publish(
    db: Session,
    version_id: uuid.UUID,
    state: PipelineState,
    before: set[uuid.UUID],
    action: str,
    payload: Optional[dict[str, Any]],
) -> None:
    """After a committed action: the new state and every message it wrote to the screens, and the agent's next turn
    with the action's own directive when the action left him working (a pause waits for the loop's boundary)."""
    from backend.services import action_labels, orchestrator, pipeline_runner
    from backend.services.pipeline_ws import registry

    await registry.broadcast(
        version_id, {"type": "state_changed", "state": action_labels.read_state(db, state).model_dump(mode="json")}
    )
    await announce(db, version_id, before)
    if state.status == "agent_working" and action != "pause":
        directive = orchestrator.dispatch_directive(db, version_id, action, payload or {}, state.current_stage)
        pipeline_runner.schedule_dispatch(version_id, directive)


async def apply_and_publish(
    db: Session,
    version_id: uuid.UUID,
    action: str,
    payload: Optional[dict[str, Any]],
    *,
    acting_user: Optional[User] = None,
) -> PipelineState:
    """Apply one action, commit, publish. Raises :class:`RunnerBusy` while the runner works and the engine's own
    ``OrchestratorError`` (after a rollback) when the action does not fit the state."""
    from backend.services import orchestrator, pipeline_runner

    if action != "pause" and not await pipeline_runner.idle_within(version_id, pipeline_runner.SETTLE_GRACE_SECONDS):
        raise RunnerBusy(RUNNER_BUSY)
    before = message_ids(db, version_id)
    try:
        state = await orchestrator.apply_action(
            db, version_id=version_id, action=action, payload=payload, acting_user=acting_user
        )
    except orchestrator.OrchestratorError:
        db.rollback()
        raise
    db.commit()
    db.refresh(state)
    await publish(db, version_id, state, before, action, payload)
    return state
