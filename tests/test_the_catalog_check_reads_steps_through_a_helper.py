"""DEV-545 — the check of Sprievodca's catalog before Overenie reads steps written through a helper, and a failed check
of the sources is said as what it is, not as an app that did not start.

29.11.2026 Orthodox Hermenia 2.0.0: the check stopped Verifikácia with „katalóg krokov Sprievodcu … nemá ani jeden
krok“ although frontend/src/guide.ts had 127 steps — written as ``step("<id>", { path: (id) => `…`, isDone, … })``, a
helper that returns the GuideStep; the check knew only ``{ id: "…", … }``. The decision card then said „Aplikácia sa v
skúške kokpitu nespustila“ and sent the Staviteľ to docker-compose.yml and the Dockerfile. The Director: „je to BUG,
prosím opraviť.“
"""

from __future__ import annotations

from backend.services import failure_framing, orchestrator
from tests.test_sprievodca_in_the_cockpit import KIT, app, write

HELPER_GUIDE_TS = """\
import type { GuideCatalog, GuideStep } from "nex-app-kit";
import { api } from "./api";

/** A step whose texts are `app.guide.<id>.title|hint|screen` in the catalogs. */
function step(id: string, rest: Omit<GuideStep, "id" | "title" | "hint" | "screen">): GuideStep {
  const texts = { title: `app.guide.${id}.title`, hint: `app.guide.${id}.hint` };
  return { id, ...texts, screen: `app.guide.${id}.screen`, ...rest };
}

const AREA_STEPS: GuideStep[] = [
  step("area.upload", {
    subject: "area",
    requires: ["area.create"],
    target: "area.files",
    path: (id) => `/areas/${id}?tab=files`,
    isDone: async (id) => (await api.files(id!)).length > 0,
  }),
];

export const guide: GuideCatalog = {
  steps: [
    step("area.create", { path: () => "/areas", isDone: async () => (await api.areas()).length > 0 }),
    ...AREA_STEPS,
    step('report.open', {
      path: () => "/reports",
      isAvailable: async () => {
        const reports = await api.reports();
        return reports.length > 0;
      },
      isDone: () => true,
    }),
  ],
  subjects: { area: { list: async () => [{ id: "a1", label: "Prvá oblasť" }] } },
};
"""


def _helper_app(root):
    app(root)
    write(root, "frontend/src/guide.ts", HELPER_GUIDE_TS)
    return root


def test_a_catalog_written_through_a_helper_is_read_step_by_step(tmp_path):
    root = _helper_app(tmp_path)

    assert orchestrator.check_guide_catalog(root, KIT) == []
    steps = orchestrator._guide_steps(orchestrator._strip_ts_comments(HELPER_GUIDE_TS))
    assert [(s["id"], s["target"], s["path"]) for s in steps] == [
        ("area.upload", "area.files", "/areas/"),
        ("area.create", None, "/areas"),
        ("report.open", None, "/reports"),
    ]


def test_its_steps_are_checked_like_any_other(tmp_path):
    root = _helper_app(tmp_path)
    write(root, "frontend/src/pages/ReportsPage.tsx", "export const ReportsPage = () => <button>Otvoriť</button>;\n")

    assert orchestrator.check_guide_catalog(root, KIT) == [
        'krok Sprievodcu „report.open“ nemá tlačidlo — žiadny prvok s {...guideTarget("report.open")} vo frontend/src'
    ]


def test_a_step_whose_name_is_made_while_the_app_runs_is_named_by_its_line_never_no_step_at_all(tmp_path):
    root = app(tmp_path)
    made = '    ...KINDS.map((kind) => step(`${kind}.create`, { path: () => "/areas", isDone: () => true })),'
    source = HELPER_GUIDE_TS.replace(
        '    step("area.create", { path: () => "/areas", isDone: async () => (await api.areas()).length > 0 }),',
        made,
    ).replace(
        "export const guide", "/**\n * The catalog of steps —\n * a comment of three lines.\n */\nexport const guide"
    )
    write(root, "frontend/src/guide.ts", source)

    problems = orchestrator.check_guide_catalog(root, KIT)

    assert orchestrator.UNNAMED_STEP.format(line=source.splitlines().index(made) + 1) in problems
    assert not any("nemá ani jeden krok" in p for p in problems)


def test_a_catalog_of_only_such_steps_is_not_called_empty(tmp_path):
    root = app(tmp_path)
    write(
        root,
        "frontend/src/guide.ts",
        "export const guide: GuideCatalog = {\n  steps: KINDS.map((kind) =>\n"
        '    step(`${kind}.open`, { path: () => "/areas", isDone: () => true }),\n  ),\n};\n',
    )

    assert orchestrator.check_guide_catalog(root, KIT) == [orchestrator.UNNAMED_STEP.format(line=3)]


def test_what_the_apps_tests_look_for_is_no_button(tmp_path):
    """Orthodox Hermenia's tests search the sources for ``guideTarget("${mark}")`` — two stray buttons that were not."""
    root = _helper_app(tmp_path)
    for rel in (
        "frontend/src/test/guideSteps.test.ts",
        "frontend/src/__tests__/marks.test.tsx",
        "frontend/src/a.spec.ts",
    ):
        write(root, rel, 'expect(text.includes(`guideTarget("${mark}")`)).toBe(true);\n<i data-guide="ghost.step" />\n')

    assert orchestrator.check_guide_catalog(root, KIT) == []
    write(root, "frontend/src/pages/Ghost.tsx", 'export const Ghost = () => <i {...guideTarget("ghost.step")} />;\n')
    assert orchestrator.check_guide_catalog(root, KIT) == [
        'tlačidlo s guideTarget("ghost.step") ukazuje na krok, ktorý katalóg nemá'
    ]


def test_a_screen_of_the_left_panel_is_named_as_a_person_sees_it(tmp_path):
    """Orthodox Hermenia's left panel names its screens by keys of its catalogs (``app.nav.manual``)."""
    import json

    from tests.test_sprievodca_in_the_cockpit import MANIFEST

    manifest = {**MANIFEST, "nav": [*MANIFEST["nav"], {"label": "app.nav.manual", "path": "/manual", "icon": "📖"}]}
    root = app(tmp_path, manifest)
    write(root, "frontend/app.manifest.json", json.dumps(manifest, ensure_ascii=False))
    write(root, "frontend/src/locales/sk.ts", 'export const sk = {\n  "app.nav.manual": "Príručka",\n};\n')

    assert orchestrator.check_guide_catalog(root, KIT) == [
        "obrazovka „Príručka“ (/manual) z ľavého panela nemá v katalógu Sprievodcu ani jeden krok"
    ]


# --- DEV-546: an address with a query or a fragment ---------------------------------------------------------------


def _manual_app(tmp_path, path: str):
    """Orthodox Hermenia's Príručka: its only step opens a tab — ``/manual?tab=convention``."""
    import json

    from tests.test_sprievodca_in_the_cockpit import MANIFEST

    manifest = {**MANIFEST, "nav": [*MANIFEST["nav"], {"label": "Príručka", "path": "/manual", "icon": "📖"}]}
    root = _helper_app(tmp_path)
    write(root, "frontend/app.manifest.json", json.dumps(manifest, ensure_ascii=False))
    edit_from = "  ],\n  subjects:"
    source = (root / "frontend/src/guide.ts").read_text(encoding="utf-8")
    assert source.count(edit_from) == 1
    write(
        root,
        "frontend/src/guide.ts",
        source.replace(
            edit_from, f'    step("manual.convention", {{ path: () => "{path}", isDone: () => true }}),\n{edit_from}'
        ),
    )
    write(
        root,
        "frontend/src/pages/ManualPage.tsx",
        'export const M = () => <i {...guideTarget("manual.convention")} />;\n',
    )
    return root


def test_a_step_that_opens_a_tab_of_a_screen_covers_the_screen(tmp_path):
    """29.11.2026 Hermenia: „Príručka (/manual) nemá ani jeden krok“ — its step was ``/manual?tab=convention``."""
    assert orchestrator.check_guide_catalog(_manual_app(tmp_path / "query", "/manual?tab=convention"), KIT) == []
    assert orchestrator.check_guide_catalog(_manual_app(tmp_path / "fragment", "/manual#convention"), KIT) == []
    assert orchestrator._screen_of("/manual/?tab=convention#x") == "/manual"
    assert orchestrator._screen_of("/?tab=x") == "/"


def test_a_screen_that_only_shares_the_beginning_is_still_no_step_of_it(tmp_path):
    assert orchestrator.check_guide_catalog(_manual_app(tmp_path, "/manuals?tab=convention"), KIT) == [
        "obrazovka „Príručka“ (/manual) z ľavého panela nemá v katalógu Sprievodcu ani jeden krok"
    ]


# --- the decision card ------------------------------------------------------------------------------------------------


def test_a_failed_check_of_the_sources_is_said_as_itself_with_a_brief_to_the_files_it_names():
    detail = (
        f"{failure_framing.GUIDE_CATALOG_INCOMPLETE}krok Sprievodcu „report.open“ nemá tlačidlo. Pri špeciálnej "
        "aplikácii sa Sprievodca dá vypnúť na stránke projektu."
    )

    assert failure_framing.is_source_check(detail)
    assert failure_framing.release_failure_headline(detail) == detail
    assert orchestrator.release_fix_brief(detail) == orchestrator.SOURCE_CHECK_FIX_BRIEF
    assert "docker-compose.yml" not in orchestrator.SOURCE_CHECK_FIX_BRIEF.replace("docker-compose.yml ani", "")
    assert orchestrator._recheck_headline(detail) == "kontrola zdrojov pred spustením stále nájde chybu"


def test_the_frame_of_the_template_is_a_check_of_the_sources_too_and_a_real_start_failure_stays_one():
    frame = f"{failure_framing.TEMPLATE_FRAME_INCOMPLETE}frontend/src/App.tsx nekreslí TemplateApp."

    assert failure_framing.is_source_check(frame)
    assert orchestrator.release_fix_brief(frame) == orchestrator.SOURCE_CHECK_FIX_BRIEF
    assert not failure_framing.is_source_check("did not boot within 300s")
    assert orchestrator.release_fix_brief("did not boot within 300s") == orchestrator.BOOT_FAIL_FIX_BRIEF


def test_the_boot_check_composes_its_sentences_from_the_same_words(monkeypatch, tmp_path):
    from tests.test_sprievodca_in_the_cockpit import _on_disk, _screen_without_step

    root = _on_disk(monkeypatch, tmp_path)
    _screen_without_step(root)

    reason = orchestrator._smoke_compose_target("ukazka")[2][1]

    assert reason.startswith(failure_framing.GUIDE_CATALOG_INCOMPLETE) and failure_framing.is_source_check(reason)
