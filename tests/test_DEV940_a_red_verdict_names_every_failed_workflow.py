"""DEV-940 — a red CI verdict names every failed workflow of the commit, not only the first one.

26.12.2026, Shopping Assistant 0.1.0, commit 43f24f8: the workflow CI (run 51987537568) and the workflow Release
acceptance (run 51987537593) both failed. The notification and the brief of „Vrátiť Staviteľovi na opravu“ named only
CI, so the Staviteľ fixed one failure and heard of the second only in the next round — one more return of the Manažér.
"""

from __future__ import annotations

from backend.services import ci_status
from backend.services.orchestrator import CI_RED_FIX_BRIEF


def _run(workflow: str, status: str, conclusion: str | None, number: int) -> dict:
    return {"workflowName": workflow, "status": status, "conclusion": conclusion, "databaseId": number}


CI_RED = _run("CI", "completed", "failure", 51987537568)
ACCEPTANCE_RED = _run("Release acceptance", "completed", "failure", 51987537593)
SECRETS_GREEN = _run("Secrets", "completed", "success", 51987537675)


def test_two_failed_workflows_are_both_named():
    state, detail = ci_status.verdikt([SECRETS_GREEN, ACCEPTANCE_RED, CI_RED])

    assert state == "red"
    assert detail == (
        "CI zlyhalo (postup Release acceptance, beh 51987537593, failure; postup CI, beh 51987537568, failure)"
    )


def test_one_failed_workflow_keeps_the_sentence_it_had():
    state, detail = ci_status.verdikt([SECRETS_GREEN, CI_RED])

    assert (state, detail) == ("red", "CI zlyhalo (postup CI, beh 51987537568, failure)")


def test_a_failure_a_newer_run_overtook_is_not_named():
    rerun_green = _run("CI", "completed", "success", 51987537999)

    state, detail = ci_status.verdikt([ACCEPTANCE_RED, CI_RED, rerun_green])

    assert (state, detail) == ("red", "CI zlyhalo (postup Release acceptance, beh 51987537593, failure)")


def test_the_brief_of_the_return_carries_every_failed_workflow():
    _, detail = ci_status.verdikt([ACCEPTANCE_RED, CI_RED])

    brief = CI_RED_FIX_BRIEF.format(detail=detail)

    assert "postup Release acceptance, beh 51987537593" in brief
    assert "postup CI, beh 51987537568" in brief
