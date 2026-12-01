"""DEV-580 — Projektant hears with every question which existing project the talk changes.

Until 01.12.2026 every talk of Projektant heard „projekt zatiaľ neexistuje“, also a change of NEX Inbox started on the
Sprievodca journey „Úprava existujúceho projektu“. Director: „na tejto obrazovke nie je na prvý pohľad (intuitívne)
vidno, že ktorou aplikáciou pracujem“ — the proposal that the talk carries its project from its start: „Súhlasím“.
"""

from __future__ import annotations

from backend.db.models.idea import Idea
from backend.db.models.projects import Project
from backend.services.poradca import idea_tools, ideas, runner, sandbox
from tests.test_poradca_runner import _finish, _mk, world  # noqa: F401


def _idea_prompts(world, monkeypatch, project_id) -> tuple[Idea, list[str]]:  # noqa: F811
    db = world["db"]
    idea = Idea(author_id=world["user"].id, project_id=project_id)
    db.add(idea)
    db.flush()
    runner.new_conversation(db, idea_id=idea.id, author=world["user"], version_id=None, title="VERTECO")
    db.commit()
    data = sandbox.data_dir()
    monkeypatch.setattr(sandbox, "prepare", lambda cid, tok, idea_id=None: (data / "s", _mk(data / "run" / tok)))
    monkeypatch.setattr(runner, "_idea_charter_text", lambda: "charta návrhov")
    monkeypatch.setattr(idea_tools, "build_idea_tools", lambda **kw: [])
    prompts: list[str] = []
    patched = sandbox.run_argv

    def _capture(**kw):
        prompts.append(kw["call"].prompt)
        return patched(**kw)

    monkeypatch.setattr(sandbox, "run_argv", _capture)
    return idea, prompts


async def _ask(world, idea: Idea, question: str) -> None:  # noqa: F811
    db = world["db"]
    talk = ideas.conversation_of(db, idea)
    _, answer = runner.ask(db, talk, question, world["user"])
    await _finish(answer.id)
    db.expire_all()


async def test_a_change_names_its_project_to_projektant_and_a_project_named_later_reaches_the_next_question(
    world,  # noqa: F811
    monkeypatch,
):
    db = world["db"]
    project = db.get(Project, world["conversation"].project_id)
    idea, prompts = _idea_prompts(world, monkeypatch, None)

    await _ask(world, idea, "Ideme vytvárať novú verziu.")
    idea = db.get(Idea, idea.id)
    idea.project_id = project.id
    db.commit()
    await _ask(world, idea, "Súhlasím")

    assert prompts[0].startswith("[Kontext z NEX Studio Visual]\nRozhovor „VERTECO“ — projekt zatiaľ neexistuje.")
    assert prompts[1].startswith(
        f"[Kontext z NEX Studio Visual]\nRozhovor „VERTECO“ — zmena existujúceho projektu {project.name} "
        f"({project.slug}). Zadanie, ktoré napíšeš, je pre tento projekt;"
    )
