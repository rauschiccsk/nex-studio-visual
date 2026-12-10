"""Translate raw claude ``stream-json`` events into Director-facing Slovak
activity lines for the cockpit live feed (CR-NS-018).

Presentation logic lives on the runner side (the board is Director-facing, and
charter §7.2 makes agents' human-facing fields Slovak). The orchestrator engine
stays free of this — it only forwards raw events.

CR-V2-018 adds the **Helpers feed**: the AI Agent dynamically spawns ephemeral
helper agents (via the ``claude`` session's own sub-agent / ``Task`` tool —
CLI-internal, NOT a backend helper orchestrator) for parallel/bulk sub-tasks.
:class:`HelperTracker` reads those sub-agent events out of the same stream-json
feed and produces the Slovak ``"+ N pomocníci"`` panel line (with each helper's
one-line description), hidden when none are active. The Auditor is EXCLUDED from
helpers (independence — no agent fully audits itself); enforcement lives in the
runner, which only feeds the tracker the AI Agent's events (see
``pipeline_runner._activity_callback``).
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Optional

# Live-activity caps. The FE feed WRAPS + scrolls (no one-row clip), so these only guard against a
# pathologically huge single line flooding the feed — they used to cut a normal agent line mid-sentence
# (Director 2026-07-11: "stále orezáva riadok"). Generous enough that a real line is shown whole, still bounded.
_MAX_TEXT = 400

# DEV-609 — a step of the Staviteľ said in human words, never the command itself. DEV-606 hid the tools altogether and
# the panel stood on „Staviteľ pracuje…“ for whole turns: he rarely writes a sentence (NEX Inbox 2.0.0, 02.12.2026: 4 of
# 16 shown lines, the last coding turn 0 of 6), nearly every step is a command. Director: „…nič nevypisuje.“
TESTS = "spúšťa skúšky"
CHECKS = "kontroluje kód"
BUILDS = "stavia aplikáciu"
COMMITS = "zapisuje zmeny do repozitára"
HISTORY = "pozerá históriu zmien"
DATABASE = "pracuje s databázou"
INSTALLS = "inštaluje knižnice"
EDITS = "upravuje súbory"
VIEWS = "prezerá kód"
COMMAND = "spúšťa príkaz"
SEARCHES = "hľadá v kóde"
#: DEV-692 — a hand-in whose content says nothing known; the runner adds what the turn does („— programuje“).
RESULT = "odovzdáva výsledok"
HELPER = "zapája pomocníka"
WEB = "hľadá na webe"
PLAN = "aktualizuje svoj plán"
TOOL = "pracuje s nástrojom"
#: DEV-692 — what a turn hands in, by the kind of its result (``PipelineStatusBlock.kind``).
_HANDED_IN = {
    "question": "kladie otázku",
    "answer": "odovzdáva odpoveď",
    "gate_report": "odovzdáva výsledok fázy",
    "verdict": "odovzdáva posudok",
    "done": "hlási hotovú úlohu",
    "blocked": "hlási prekážku",
    "consultation": "pripravuje otázky na rozhodnutie",
    "framework_issue": "hlási chybu NEX Studio Visual",
}
#: DEV-692 — what a turn does, by role and phase, when its caller says nothing more precise (a plan's feature, a task).
_TURN_LINES = {
    "ai_agent": {
        "priprava": "píše Špecifikáciu",
        "navrh": "pripravuje Návrh",
        "vizual": "kreslí obrazovky Vizuálu",
        "programovanie": "programuje",
        "verifikacia": "opravuje nález Verifikácie",
    },
    "auditor": {
        "priprava": "posudzuje Špecifikáciu",
        "navrh": "posudzuje Návrh",
        "vizual": "posudzuje Vizuál",
        "programovanie": "posudzuje úlohu",
        "verifikacia": "overuje verziu",
    },
}
TURN_STAGES = ("priprava", "navrh", "vizual", "programovanie", "verifikacia")


def count_words(n: int, one: str, few: str, many: str) -> str:
    """A Slovak count — the form follows the number: „1 úloha“, „2–4 úlohy“, „0 a 5+ úloh“ (the caller gives the three
    forms in the case it needs: „1 úlohu“ as an object). The one counting helper of the cockpit (DEV-719)."""
    return f"{n} {one if n == 1 else few if 2 <= n <= 4 else many}"


def turn_line(role: str, stage: str) -> str:
    """DEV-692 — what a turn of *role* in *stage* does, in human words; never a bare „pracuje…“."""
    return _TURN_LINES.get(role, {}).get(stage) or f"pracuje na fáze {stage}"


def plan_feat_activity(title: str, number: int, of: int) -> str:
    """DEV-692 — the turn that plans the tasks of one feature: which one, and where in the plan."""
    return f"plánuje úlohy funkcie „{title}“ ({number} z {of})"


def build_task_activity(task: object) -> str:
    """DEV-692 — the Programovanie turn of one task: its number and title."""
    return f"programuje úlohu {getattr(task, 'number', '')} „{getattr(task, 'title', '')}“"


def _handed_in(tool_input: dict) -> str:
    """DEV-692 — what a turn hands in (``StructuredOutput``), by what it carries: tasks of a feature, a plan's skeleton,
    or a result of a kind; :data:`RESULT` when nothing known."""
    data = tool_input.get("result") if isinstance(tool_input.get("result"), dict) else tool_input
    tasks = data.get("tasks")
    if isinstance(tasks, list):
        return f"odovzdáva {count_words(len(tasks), 'úlohu', 'úlohy', 'úloh')}"
    epics = data.get("epics")
    if isinstance(epics, list):
        feats = sum(len(e.get("feats") or []) for e in epics if isinstance(e, dict))
        return (
            f"odovzdáva kostru plánu: {count_words(len(epics), 'epiku', 'epiky', 'epík')}, "
            f"{count_words(feats, 'funkciu', 'funkcie', 'funkcií')}"
        )
    return _HANDED_IN.get(str(data.get("kind") or ""), RESULT)


#: Every sentence a command or a tool without a file can become — the guard checks a line is one of them.
STEP_SENTENCES = frozenset(
    {TESTS, CHECKS, BUILDS, COMMITS, HISTORY, DATABASE, INSTALLS, EDITS, VIEWS, COMMAND, SEARCHES, RESULT, HELPER, WEB}
    | {PLAN, TOOL}
)

#: First match wins: what a command does, by the words it is made of.
_COMMAND_STEPS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(pytest|vitest|playwright|jest|backend_tests\.py)\b|npm (run )?test\b|test:e2e"), TESTS),
    (re.compile(r"\b(ruff|eslint|tsc|mypy|knip)\b|type-check|npm run (lint|deadcode)"), CHECKS),
    (re.compile(r"npm run build|vite build|docker (compose )?build"), BUILDS),
    (re.compile(r"\bgit (commit|push|tag)\b"), COMMITS),
    (re.compile(r"\bgit\b"), HISTORY),
    (re.compile(r"\b(alembic|psql)\b"), DATABASE),
    (re.compile(r"\b(npm (install|ci)|poetry (install|add|lock)|pip install)\b"), INSTALLS),
    (re.compile(r"\bsed -i\b|\bmv |\bcp |\brm "), EDITS),
)
#: The programs that only look: a command made of them alone is „prezerá kód“.
_VIEWERS = frozenset(
    {"cat", "sed", "head", "tail", "grep", "rg", "ls", "find", "wc", "nl", "less", "awk", "cd", "tree"}
)


def _command_step(command: str) -> str:
    """What a command does, in human words (DEV-609) — the command itself never reaches the screen."""
    for pattern, said in _COMMAND_STEPS:
        if pattern.search(command):
            return said
    programs = [seg.split()[0] for seg in re.split(r"&&|\|\||;|\||\n", command) if seg.split()]
    if programs and all(program in _VIEWERS for program in programs):
        return VIEWS
    return COMMAND


#: One-line helper description cap — the panel shows a terse "what each is doing".
_MAX_HELPER_DESC = 140
#: stream-json tool names that spawn an ephemeral sub-agent (helper). The CLI emits
#: ``Agent`` (Claude Code 2.x); ``Task`` is the historical/SDK name. We key on both so a
#: CLI rename can't silently stop helper capture.
_HELPER_SPAWN_TOOLS = frozenset({"Agent", "Task"})


def _short(path: str) -> str:
    """Last two path segments — enough to identify a file without the full tree."""
    path = path.rstrip("/")
    parts = path.split("/")
    return "/".join(parts[-2:]) if len(parts) > 1 else (os.path.basename(path) or path)


def _tool_line(name: str, tool_input: dict) -> Optional[str]:
    fp = tool_input.get("file_path") or tool_input.get("path") or ""
    if name == "Read":
        return f"číta {_short(fp)}" if fp else "číta súbor"
    if name == "Write":
        return f"píše {_short(fp)}" if fp else "píše súbor"
    if name in ("Edit", "MultiEdit", "NotebookEdit"):
        return f"upravuje {_short(fp)}" if fp else "upravuje súbor"
    if name == "Bash":
        return _command_step(str(tool_input.get("command", "")).strip())
    if name in ("Grep", "Glob"):
        return SEARCHES
    if name in ("Task", "Agent"):
        return HELPER
    if name in ("WebFetch", "WebSearch"):
        return WEB
    if name == "TodoWrite":
        return PLAN
    if name == "StructuredOutput":
        return _handed_in(tool_input)
    return TOOL  # DEV-609: an unknown tool — never its name


def activity_line(evt: dict) -> tuple[Optional[str], str]:
    """Map one stream-json event to ``(line, kind)``.

    ``line`` is ``None`` for events that aren't worth showing (init, rate-limit,
    tool results, the final result). ``kind`` ∈ {``"tool"``, ``"text"``, ``""``}.
    For an ``assistant`` event with multiple blocks, the first tool_use wins,
    else the first non-empty text.
    """
    if not isinstance(evt, dict) or evt.get("type") != "assistant":
        return None, ""
    message = evt.get("message") or {}
    content = message.get("content") or []
    if not isinstance(content, list):
        return None, ""

    text_fallback: Optional[str] = None
    for block in content:
        if not isinstance(block, dict):
            continue
        btype = block.get("type")
        if btype == "tool_use":
            line = _tool_line(str(block.get("name", "")), block.get("input") or {})
            if line:
                return line, "tool"
        elif btype == "text" and text_fallback is None:
            text = " ".join(str(block.get("text", "")).split())
            if text:
                text_fallback = text[:_MAX_TEXT]

    if text_fallback:
        return text_fallback, "text"
    return None, ""


def _slovak_helpercount_words(n: int) -> str:
    """Grammatically-correct Slovak noun for ``n`` helpers.

    SK count grammar: 1 → ``pomocník``; 2–4 → ``pomocníci``; 0 & 5+ → ``pomocníkov``
    (the genitive plural). The design doc's literal ``"+ N pomocníci"`` is the 2–4
    form; we keep that exact wording for 2–4 and grammar-correct the other cases
    (flagged for Manažér — see CR-V2-018 design note)."""
    if n == 1:
        return "1 pomocník"
    if 2 <= n <= 4:
        return f"{n} pomocníci"
    return f"{n} pomocníkov"


@dataclass(frozen=True)
class HelperFeed:
    """A snapshot of the currently-active ephemeral helpers, for the Helpers panel.

    ``line`` is the Slovak ``"+ N pomocníci"`` header; ``descriptions`` are the
    per-helper one-liners (insertion order). An empty feed (``count == 0``) carries
    ``line == ""`` and an empty list — the panel is HIDDEN when none are active."""

    count: int
    line: str
    descriptions: tuple[str, ...]


_EMPTY_FEED = HelperFeed(count=0, line="", descriptions=())


@dataclass
class HelperTracker:
    """Stateful capture of ephemeral helper (sub-agent) lifecycle from stream-json.

    Fed every event of ONE AI-Agent dispatch turn (the Auditor's events are never
    fed — independence, enforced by the runner). It tracks the set of in-flight
    helpers by their spawning ``tool_use`` id and exposes the current
    :class:`HelperFeed` whenever that set changes.

    Lifecycle (confirmed against the live CLI stream-json, Claude Code 2.x):
      * **spawn** — a parent-level ``assistant`` event (``parent_tool_use_id is
        None``) carrying a ``tool_use`` block whose ``name`` is ``Agent``/``Task``;
        ``input.description`` is the helper's one-line description.
      * **finish** — a parent-level ``user`` event carrying a ``tool_result`` block
        whose ``tool_use_id`` matches a spawned helper.
      * sub-agent-internal events (``parent_tool_use_id is not None``) are the
        helper's OWN inner activity — never a new helper, never counted (so a helper
        that itself uses a tool can't register a phantom helper, and the Auditor
        can never appear as a helper-of-a-helper)."""

    #: tool_use id → one-line description, in spawn order.
    _active: dict[str, str] = field(default_factory=dict)

    def feed(self) -> HelperFeed:
        """The current feed snapshot (``_EMPTY_FEED`` when no helpers active)."""
        if not self._active:
            return _EMPTY_FEED
        descs = tuple(self._active.values())
        return HelperFeed(count=len(descs), line=f"+ {_slovak_helpercount_words(len(descs))}", descriptions=descs)

    def observe(self, evt: dict) -> Optional[HelperFeed]:
        """Process one stream-json event; return the new :class:`HelperFeed` IFF the
        active-helper set changed, else ``None`` (no broadcast needed).

        Returns ``_EMPTY_FEED`` when the last helper finishes so the panel hides."""
        if not isinstance(evt, dict):
            return None
        # Sub-agent-internal events are the helper's own inner work — never a new helper.
        if evt.get("parent_tool_use_id") is not None:
            return None

        etype = evt.get("type")
        if etype not in ("assistant", "user"):
            return None
        content = ((evt.get("message") or {}).get("content")) or []
        if not isinstance(content, list):
            return None

        changed = False
        for block in content:
            if not isinstance(block, dict):
                continue
            btype = block.get("type")
            if etype == "assistant" and btype == "tool_use" and block.get("name") in _HELPER_SPAWN_TOOLS:
                tid = block.get("id")
                if not tid or tid in self._active:
                    continue
                desc = " ".join(str((block.get("input") or {}).get("description", "")).split())
                self._active[tid] = desc[:_MAX_HELPER_DESC] or "pracuje na podúlohe"
                changed = True
            elif etype == "user" and btype == "tool_result":
                tid = block.get("tool_use_id")
                if tid in self._active:
                    del self._active[tid]
                    changed = True

        return self.feed() if changed else None
