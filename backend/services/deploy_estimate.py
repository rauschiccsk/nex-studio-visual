"""How long a deploy usually takes, step by step, and where the running one stands against it (DEV-644).

06.12.2026, the PROD deploy of Orthodox Hermenia 2.1.0 to MAGER: the page said the same sentence for 45 minutes, until
the cockpit's limit stopped the build. The Director: „Nasadenie aplikácie na UAT alebo PROD trvá dosť dlho, a za ten čas
veľa z toho neukazuje obrazovka. Určite môžeme nejako odhadnúť objem práce a zobraziť prehľadne s indikátorom?“

The usual time of a step is the median of what it took in the last successful deploys of the same project to the same
machine, else of any project on that machine. A deploy with no such history gets its steps without a number — never a
made-up one.
"""

from __future__ import annotations

import statistics
import time
from dataclasses import dataclass
from typing import Literal, Optional
from uuid import UUID

from sqlalchemy.orm import Session

from backend.config.settings import settings
from backend.db.models.deploy import DeployEvent
from backend.services import deploy_progress
from backend.services.deploy_progress import BuildProgress, Priebeh

StepState = Literal["hotovy", "bezi", "caka"]


@dataclass(frozen=True)
class Usual:
    """The usual seconds of each step, and what they come from: this project's deploys, or the machine's."""

    seconds: dict[str, int]
    basis: Optional[Literal["projekt", "stroj"]]


def _recent(db: Session, machine: str, project_id: Optional[UUID], limit: int) -> list[DeployEvent]:
    query = db.query(DeployEvent).filter(
        DeployEvent.event_type == "deploy",
        DeployEvent.status == "ok",
        DeployEvent.machine == machine,
        DeployEvent.finished_at.isnot(None),
    )
    if project_id is not None:
        query = query.filter(DeployEvent.project_id == project_id)
    return [e for e in query.order_by(DeployEvent.seq.desc()).limit(limit).all() if e.steps]


def _medians(events: list[DeployEvent]) -> dict[str, int]:
    times: dict[str, list[int]] = {}
    for event in events:
        for step in event.steps:
            times.setdefault(str(step["key"]), []).append(int(step["seconds"]))
    return {key: int(statistics.median(values)) for key, values in times.items()}


def usual(db: Session, project_id: UUID, machine: str) -> Usual:
    """How long each step usually takes for this project on this machine (``""`` = the cockpit's own)."""
    limit = settings.deploy_estimate_history
    own = _recent(db, machine, project_id, limit)
    if own:
        return Usual(_medians(own), "projekt")
    others = _recent(db, machine, None, limit)
    if others:
        return Usual(_medians(others), "stroj")
    return Usual({}, None)


@dataclass(frozen=True)
class StepView:
    key: str
    text: str
    state: StepState
    #: How long it took (finished) or runs (running); ``None`` for a step still to come or one the deploy skipped.
    seconds: Optional[int]
    #: How long it usually takes; ``None`` without history.
    usual_seconds: Optional[int]


@dataclass(frozen=True)
class ProgressView:
    steps: list[StepView]
    #: How long the rest takes, by the usual times; ``None`` when a step still to run has none.
    remaining_seconds: Optional[int]
    #: The running step passed its usual time by the factor and the margin of the settings.
    longer_than_usual: bool
    #: In how many seconds the cockpit's limit stops the deploy; ``None`` before the limit runs.
    stops_in_seconds: Optional[int]
    build: Optional[BuildProgress]


def view(run: Priebeh, plan: list[str], typical: Usual, now: Optional[float] = None) -> ProgressView:
    """Where *run* stands: every step of *plan* (and any other the run went through), in the order of a deploy."""
    now = time.time() if now is None else now
    finished = dict(run.hotove)
    current = run.kluc
    order = [s.key for s in deploy_progress.STEPS]
    keys = [k for k in order if k in plan or k in finished or k == current]
    at = keys.index(current)
    steps: list[StepView] = []
    for index, key in enumerate(keys):
        usual_seconds = typical.seconds.get(key)
        if key == current:
            steps.append(StepView(key, run.krok, "bezi", run.krok_trva_sekund(now), usual_seconds))
        elif key in finished or index < at:
            steps.append(StepView(key, deploy_progress.TEXT_OF_KEY[key], "hotovy", finished.get(key), usual_seconds))
        else:
            steps.append(StepView(key, deploy_progress.TEXT_OF_KEY[key], "caka", None, usual_seconds))

    ahead = [s for s in steps if s.state == "caka"]
    running = steps[at]
    if running.usual_seconds is None or any(s.usual_seconds is None for s in ahead):
        remaining = None
    else:
        remaining = max(0, running.usual_seconds - (running.seconds or 0)) + sum(s.usual_seconds or 0 for s in ahead)
    longer = running.usual_seconds is not None and (running.seconds or 0) > max(
        running.usual_seconds * settings.deploy_step_longer_factor,
        running.usual_seconds + settings.deploy_step_longer_margin_seconds,
    )
    stops_in = None if run.zastavi_o is None else max(0, int(run.zastavi_o - now))
    return ProgressView(steps, remaining, longer, stops_in, run.stavba)
