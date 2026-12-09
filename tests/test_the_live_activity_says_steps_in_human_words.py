"""DEV-609 — the live activity says each step of the Staviteľ in human words, never the command he runs.

DEV-606 hid every tool line, assuming the Staviteľ narrates his work. He rarely does: in the stored turns of NEX Inbox
2.0.0 (02.12.2026) 4 of 16 shown lines were his sentences, the last coding turn 0 of 6 — the tools were nearly all
commands (9× „spúšťa: …“, 3× „StructuredOutput“). The panel stood on „Staviteľ pracuje…“ for whole turns. Director:
„…už dlhšiu dobo pozerám živú aktivitu a nič nevypisuje.“ — on the fix: „Súhlasím“.

The guard is a rule, not a list: whatever the command, the line is one of the step sentences and carries no part of
the command.
"""

from __future__ import annotations

import pytest

from backend.services.pipeline_activity import STEP_SENTENCES, activity_line


def _bash(command: str) -> str:
    line, kind = activity_line(
        {
            "type": "assistant",
            "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {"command": command}}]},
        }
    )
    assert kind == "tool"
    return line


def _tool(name: str, **inp) -> str:
    return activity_line(
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": name, "input": inp}]}}
    )[0]


@pytest.mark.parametrize(
    ("command", "said"),
    [
        ("git status --short | head; git log --oneline -3", "pozerá históriu zmien"),
        ("git add -A && git commit -q -m 'feat: druh faktúry'", "zapisuje zmeny do repozitára"),
        ("cd backend && DOCKER_HOST=unix:///nonexistent poetry run pytest -q tests/test_states.py", "spúšťa skúšky"),
        ("cd frontend && npx vitest run src/__tests__/x.test.tsx", "spúšťa skúšky"),
        ("npm run test:e2e", "spúšťa skúšky"),
        ("cd frontend && npm run type-check", "kontroluje kód"),
        ("poetry run ruff check . && poetry run ruff format --check .", "kontroluje kód"),
        ("cd frontend && npm run build", "stavia aplikáciu"),
        ("cat pipeline/states.py; sed -n 35,60p config/constants.py", "prezerá kód"),
        ("cd backend && grep -rn 'TERMINAL_INVOICE_STATUSES' --include=*.py . | grep -v '\\.ve'", "prezerá kód"),
        ("ls -la apps/xml_exporter && wc -l apps/xml_exporter/*.py", "prezerá kód"),
        ("sed -i 's/Spracovaná/Exportovaná/' apps/pipeline/states.py", "upravuje súbory"),
        ("cd backend && poetry run alembic upgrade head", "pracuje s databázou"),
        ("npm install", "inštaluje knižnice"),
        ("echo ok > /tmp/x", "spúšťa príkaz"),
    ],
)
def test_a_command_is_said_as_the_step_it_is(command, said):
    assert _bash(command) == said


def test_the_other_tools_are_said_in_human_words():
    assert _tool("Read", file_path="/work/apps/pipeline/states.py") == "číta pipeline/states.py"
    assert _tool("Edit", file_path="/work/apps/pipeline/states.py") == "upravuje pipeline/states.py"
    assert _tool("Write", file_path="/work/docs/x.md") == "píše docs/x.md"
    assert _tool("Grep", pattern="TERMINAL_INVOICE_STATUSES|_ALLOWED") == "hľadá v kóde"
    assert _tool("Glob", pattern="**/*.py") == "hľadá v kóde"
    # DEV-692: the hand-in says what it carries.
    assert _tool("StructuredOutput", result={"kind": "gate_report"}) == "odovzdáva výsledok fázy"
    assert _tool("mcp__ide__getDiagnostics") == "pracuje s nástrojom"


@pytest.mark.parametrize(
    "command",
    [
        'git status --short | head; git log --oneline -3; cd backend && grep -rn "X\\|Y" --include=*.py . | head -40',
        "python3 - <<'EOF'\nimport json\nprint(json.dumps({'a': 1}))\nEOF",
        "DOCKER_HOST=unix:///nonexistent timeout 600 poetry run pytest -q -k 'states and not slow'",
        "curl -s http://127.0.0.1:8000/api/v1/health | jq .",
        "x" * 300,
        "",
    ],
)
def test_no_line_carries_a_command(command):
    said = _bash(command)

    assert said in STEP_SENTENCES
    for token in ("git ", "grep", "pytest", "python3", "curl", "xxxx", "|", ";", "EOF", "/"):
        assert token not in said, (command, said)
