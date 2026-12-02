"""DEV-610 — a task the Staviteľ gets again after an update or a restart of NEX Studio Visual comes with the reason.

02.12.2026 NEX Inbox 2.0.0, task #67.1.1: the turn that outlived the update to 5.12.0 finished the task; the loop then
reclaimed the task it had left in progress and sent it as a new one. The Staviteľ said „Úlohu mi poslali znova bez
udania dôvodu. Najpravdepodobnejšia príčina je slovenský text v kóde…“ and acted on his guess. Director: „Nepáči sa mi
že dôvod sa neposiela a agent vymýšla bez podkladov.“ — on the fix: „Súhlasím“.
"""

from __future__ import annotations

from sqlalchemy import select

from backend.db.models.tasks import Epic, Feat, Task
from backend.services import claude_agent, orchestrator
from tests.test_slovak_without_diacritics_is_caught_in_the_task import ENGLISH_TEST, _agent, _build, _git

WHY = "PREČO TÚTO ÚLOHU DOSTÁVAŠ ZNOVA"


def _the_task(db, version):
    return db.execute(
        select(Task)
        .join(Feat, Feat.id == Task.feat_id)
        .join(Epic, Epic.id == Feat.epic_id)
        .where(Epic.version_id == version.id)
    ).scalar_one()


async def test_a_task_left_in_progress_by_an_update_is_sent_with_the_reason(db_session, monkeypatch, tmp_path):
    projects = tmp_path / "projects"
    monkeypatch.setattr(claude_agent, "PROJECTS_ROOT", projects)
    version, work = _build(db_session, projects)
    task = _the_task(db_session, version)
    started = _git(work, "rev-parse", "HEAD").strip()
    task.status, task.baseline_sha = "in_progress", started  # the turn that worked on it ended with the update
    db_session.flush()
    prompts = _agent(monkeypatch, work, [ENGLISH_TEST])

    await orchestrator.run_dispatch(db_session, version.id)

    assert prompts, "the build ran no turn — the guard would guard nothing"
    assert WHY in prompts[0]
    assert (
        "ťah, v ktorom si na nej pracoval, skončil počas aktualizácie alebo reštartu NEX Studio Visual a jeho výsledok "
        "sa nezapísal" in prompts[0]
    )
    assert f"git log {started[:12]}..HEAD" in prompts[0]
    assert prompts[0].index(WHY) < prompts[0].index("Implementuj úlohu")


async def test_a_fresh_task_carries_no_reason(db_session, monkeypatch, tmp_path):
    projects = tmp_path / "projects"
    monkeypatch.setattr(claude_agent, "PROJECTS_ROOT", projects)
    version, work = _build(db_session, projects)
    prompts = _agent(monkeypatch, work, [ENGLISH_TEST])

    await orchestrator.run_dispatch(db_session, version.id)

    assert prompts and WHY not in prompts[0]
