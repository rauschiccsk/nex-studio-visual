"""DEV-45 — what a build agent reads at every turn must stay under the Director's ceiling.

Every turn the AI Agent of a build gets its role charter (the shared base + the role's template, written into the
project by :func:`create_project_postscaffold.provision_v2_agent_charters` and appended to the session) and the
project's root ``CLAUDE.md`` (the ``claude`` CLI loads it from the project directory). Long instructions are followed
worse, and the charter only ever grew: every fix added a paragraph and nothing watched the sum. Measured 09.10.2026:
the AI Agent would get 37 111 characters. Dedo's own workspace has the same guard for the same reason (ICCINT-173).

Director 09.10.2026: „Áno, súhlasím s hranicou 37 000, začni DEV-45“. The ceiling is his; when the text outgrows it,
the text is shortened — the ceiling is not moved to make this pass.

DEV-387: 37 000 was the size of the text that day, not a measured limit of quality — 14.11.2026 the AI Agent stood at
36 606 and every new rule of his would have had to shorten another first. Dedo's own ceiling was raised from 36 500 to
50 000 for the same reason (MAGER-58). Director 14.11.2026, on raising this one to 50 000 too: „Súlasím, zvýš.“

What is measured is what the cockpit itself writes — the files come from the real provisioning code on a scratch
project, not from adding up template sizes here, so a change in how the charter is assembled is measured too.

DEV-46 added skills: at start Claude Code shows the agent each project skill's name and description, and loads the
body only when the agent uses it. So the names and descriptions count for every agent; the bodies do not. Poradca
runs with a restricted tool set and may not be shown them at all — counted anyway, the ceiling is an upper bound.

DEV-1242: 30.12.2026 the Staviteľ stood at 49 985 and the paragraph about the marker ``@uat-mail`` (DEV-1128) did not
fit. Director: „Tých 50 tisíc som určil ja. … Nízky strop som určil z dôvodu opatrnosti. Nakoľko rezervu máme dosť
navrhujem zvýšenie stropu na 70 tisíc, a v žiadnom prípade nie skracovať pravidlá.“ The ceiling still guards the sum;
a rule is never shortened to fit it.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from backend.services import app_template, create_project_postscaffold
from backend.services.poradca import runner as poradca_runner

#: Director 09.10.2026 37 000 (DEV-45), 14.11.2026 50 000 (DEV-387), 30.12.2026 70 000 (DEV-1242). Changed only by
#: the Director.
CEILING = 70_000


def _scaffold(tmp_path: Path, project_type: str, template: str | None = None) -> Path:
    root = tmp_path / project_type / (template or "bez-sablony") / "projekt"
    (root / ".claude").mkdir(parents=True)
    create_project_postscaffold.provision_v2_agent_charters(
        root, "projekt", "Projekt", adopted=False, project_type=project_type, template=template
    )
    return root


def _skill_listing(root: Path) -> str:
    """What Claude Code shows of the project's skills at start: each skill's name and description."""
    lines = []
    for skill in sorted((root / ".claude" / "skills").glob(f"*/{create_project_postscaffold.SKILL_FILE}")):
        front = yaml.safe_load(skill.read_text(encoding="utf-8").split("\n---\n", 1)[0].removeprefix("---\n"))
        lines.append(f"{front['name']}: {front['description']}")
    return "\n".join(lines)


#: DEV-165: every kind of project the cockpit founds is measured — a Web project's agents read the Web addendum too.
PROJECT_TYPES = ("standard", "web")
#: DEV-253: and a Štandardný project on each app template the cockpit offers — its agents read the template's addendum
#: and skill (a Web project is founded without a template).
PROJECT_KINDS = [(t, None) for t in PROJECT_TYPES] + [("standard", tpl) for tpl in app_template.TEMPLATES]


def instruction_texts(
    tmp_path: Path, project_type: str = "standard", template: str | None = None
) -> dict[str, list[str]]:
    """Per agent, the texts it reads at every turn: its charter, the project's root ``CLAUDE.md`` and the listing
    of the project's skills."""
    root = _scaffold(tmp_path, project_type, template)
    project_md = (root / "CLAUDE.md").read_text(encoding="utf-8")
    skills = _skill_listing(root)
    texts = {
        role: [(root / ".claude" / "agents" / role / "CLAUDE.md").read_text(encoding="utf-8"), project_md, skills]
        for role in create_project_postscaffold._V2_AGENTS
    }
    texts["poradca"] = [poradca_runner._charter_text(project_type, template), project_md, skills]
    return texts


@pytest.mark.parametrize(("project_type", "template"), PROJECT_KINDS)
def test_every_agent_reads_less_than_the_ceiling(tmp_path, project_type, template):
    sizes = {
        agent: sum(len(t) for t in parts)
        for agent, parts in instruction_texts(tmp_path, project_type, template).items()
    }

    over = {agent: size for agent, size in sizes.items() if size > CEILING}
    assert over == {}, (
        f"agent instructions exceed {CEILING} characters: {over} — shorten (the Director's ceiling, DEV-45, DEV-387), "
        "do not raise the ceiling"
    )


def test_the_measure_covers_every_part_an_agent_reads(tmp_path):
    texts = instruction_texts(tmp_path)
    base = (create_project_postscaffold.NEX_STUDIO_TEMPLATES / "agent-shared-base.md").read_text(encoding="utf-8")
    first_line = base.strip().splitlines()[0]

    assert set(texts) == {"ai-agent", "auditor", "poradca"}
    for role in create_project_postscaffold._V2_AGENTS:
        charter, project_md, skills = texts[role]
        assert first_line in charter, f"{role}: the common base is missing from the measured charter"
        role_template, _settings = create_project_postscaffold._V2_AGENTS[role]
        role_first = (create_project_postscaffold.NEX_STUDIO_TEMPLATES / role_template).read_text(encoding="utf-8")
        assert role_first.strip().splitlines()[0] in charter, f"{role}: role charter is missing from the measured one"
        assert "Projekt" in project_md and len(project_md) > 1000, "the root CLAUDE.md is not in the measurement"
        shipped = create_project_postscaffold.cockpit_skills()
        assert shipped and all(f"{name}: " in skills for name in shipped), "skill descriptions not in the measurement"
