"""DEV-824 — the check of Sprievodca's catalog before Overenie takes for steps what the catalog hands to its helper, not
the helper's own definition.

19.12.2026 NEX Knowledge 1.5.0: the check stopped Verifikácia with „krok Sprievodcu na riadku 178 (dvakrát), 180 a 182
katalógu nemá meno, ktoré kontrola prečíta“. On those lines of frontend/src/guide.ts stood no steps but the helper
``step(id, rest)`` itself — the type of its parameter (two object types with ``isDone``), its destructuring
``const { …, isDone, ...shown } = rest`` and the object it returns — and every one carries the word ``isDone``. The same
helper takes a prerequisite step with ``doneWhen`` instead of ``isDone``; the check saw 67 of its 73 steps.
"""

from __future__ import annotations

from backend.services import orchestrator
from tests.test_sprievodca_in_the_cockpit import KIT, app, write

#: NEX Knowledge 1.5.0's helper, word for word, and three steps through it — one done by the state (``doneWhen``).
RULE_HELPER_GUIDE_TS = """\
import type { GuideCatalog, GuideStep } from "nex-app-kit";
import { api } from "./api";

type Rule = { kind: string };
const RULES: Record<string, { available?: Rule; doneWhen?: Rule }> = {};
const measured = (rule: Rule) => async (area?: string) => (await api.holds(rule, area)) === true;

/** A step of the catalog; `available` is the rule of `isAvailable`. */
function step(
  id: string,
  rest: Omit<GuideStep, "id" | "isAvailable" | "isDone"> &
    ({ isDone: GuideStep["isDone"]; doneWhen?: never } | { doneWhen: Rule; isDone?: never }) & { available?: Rule },
): GuideStep {
  const { available, doneWhen, isDone, ...shown } = rest;
  RULES[id] = { available, doneWhen };
  return {
    id,
    ...shown,
    ...(available ? { isAvailable: measured(available) } : {}),
    isDone: doneWhen ? measured(doneWhen) : (isDone as GuideStep["isDone"]),
  };
}

export const guide: GuideCatalog = {
  steps: [
    step("area.create", { path: () => "/areas", isDone: async () => (await api.areas()).length > 0 }),
    step("area.upload", {
      subject: "area",
      requires: ["area.create"],
      target: "area.files",
      path: (id) => `/areas/${id}`,
      doneWhen: { kind: "files" },
    }),
    step("report.open", { path: () => "/reports", isDone: () => true, available: { kind: "reports" } }),
  ],
  subjects: { area: { list: async () => [{ id: "a1", label: "Prvá oblasť" }] } },
};
"""


def _rule_helper_app(root):
    app(root)
    write(root, "frontend/src/guide.ts", RULE_HELPER_GUIDE_TS)
    return root


def _steps(source: str) -> list[tuple]:
    return [
        (s["id"], s["target"], s["path"]) for s in orchestrator._guide_steps(orchestrator._strip_ts_comments(source))
    ]


def test_the_helper_that_builds_steps_is_no_step_and_every_step_handed_to_it_is_one():
    assert _steps(RULE_HELPER_GUIDE_TS) == [
        ("area.create", None, "/areas"),
        ("area.upload", "area.files", "/areas/"),
        ("report.open", None, "/reports"),
    ]


def test_such_a_catalog_passes_the_check_whole(tmp_path):
    assert orchestrator.check_guide_catalog(_rule_helper_app(tmp_path), KIT) == []


def test_a_step_done_by_the_state_is_checked_like_any_other(tmp_path):
    root = _rule_helper_app(tmp_path)
    write(
        root,
        "frontend/src/pages/AreasPage.tsx",
        'export const AreasPage = () => <button {...guideTarget("area.create")}>Nová oblasť</button>;\n',
    )

    assert orchestrator.check_guide_catalog(root, KIT) == [
        'krok Sprievodcu „area.upload“ nemá tlačidlo — žiadny prvok s {...guideTarget("area.files")} vo frontend/src'
    ]


def test_a_step_handed_to_the_helper_under_a_name_made_while_the_app_runs_is_still_named_by_its_line(tmp_path):
    root = app(tmp_path)
    made = '    ...KINDS.map((kind) => step(`${kind}.open`, { path: () => "/areas", doneWhen: { kind } })),'
    source = RULE_HELPER_GUIDE_TS.replace("  steps: [\n", f"  steps: [\n{made}\n")
    write(root, "frontend/src/guide.ts", source)

    assert orchestrator.check_guide_catalog(root, KIT) == [
        orchestrator.UNNAMED_STEP.format(line=source.splitlines().index(made) + 1)
    ]


def test_a_function_that_only_mentions_is_done_and_takes_no_step_leaves_the_objects_around_it_alone():
    """A catalog's own function whose definition speaks of ``isDone`` is a helper only when the catalog hands it steps
    (``f(<name>, { … })``) — a step written inside another function stays a step."""
    source = """\
export function lookStep(): GuideStep {
  return { id: "audit.look", path: () => "/reports", isDone: () => true };
}

export const guide: GuideCatalog = { steps: [lookStep()] };
"""
    assert _steps(source) == [("audit.look", None, "/reports")]
