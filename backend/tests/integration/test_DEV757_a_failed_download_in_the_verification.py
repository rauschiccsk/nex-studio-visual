"""DEV-757 — a download that fails while the start check builds the app is built once more for every caller, and a
Verifikácia it stops twice says so, with one button that runs it again.

14.12.2026, NEX Inbox 2.3.0: in the Verifikácia the start check built the backend image and a download from the
Python package server timed out after 210 s („Read timed out“, „Cannot install pymupdf“); minutes later the same
server answered in 0.2 s. DEV-371 had taught the check after a fix to build once more — the Verifikácia, the other
caller of the same start check, had no second try and no sentence of its own. It recorded an Auditor FAIL „Aplikácia
sa nespustila“, opened a fix card, the Staviteľ found no bug (0,52 €) and the build ended blocked as a bug of the
cockpit, with only „Nahlásiť znova“ on the screen. Director: „Súhlasím, založ tiket a oprav kokpit.“

Pinned: the second try lives in the start check both callers share; a Verifikácia stopped by a download twice gives
no verdict, no card and no fix round — one sentence and „Znova spustiť overenie“, which the engine takes; a broken
build stays the Staviteľ's FAIL as before.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from backend.api.routes.pipeline import _board
from backend.db.models.pipeline import PipelineMessage
from backend.services import orchestrator
from backend.tests.integration.test_a_failed_download_is_retried_and_named import DOWNLOAD, TYPO
from backend.tests.integration.test_verifikacia_boot_fail import _seed_state_at_verifikacia

DOWNLOAD_OUTPUT = DOWNLOAD[len("up exit 1: ") :]
TYPO_OUTPUT = TYPO[len("up exit 1: ") :]


# ── the second try is in the start check both callers share ─────────────────────────────────────────────────────────


class _Compose:
    """``docker compose`` of the start check: each ``up`` answers the next result; ``down`` always succeeds."""

    def __init__(self, *ups: tuple[int, str]) -> None:
        self.ups = list(ups)
        self.up_calls = 0

    async def __call__(self, cmd, timeout, env=None):  # noqa: ARG002 — _compose_smoke_step's signature
        if "up" in cmd:
            self.up_calls += 1
            return self.ups.pop(0)
        return 0, ""


@pytest.fixture
def start_check(monkeypatch, tmp_path):
    compose = tmp_path / "docker-compose.yml"
    compose.write_text("services:\n  backend:\n    build: .\n")
    roles = {"backend": "backend", "frontend": None, "db": None}

    async def _provenance(_compose):
        return {}

    async def _boot_leg(stack):
        if stack.up_ok:
            return True, "aplikácia sa spustila"
        return False, f"up exit {stack.up_rc}: {orchestrator._build_failure_excerpt(stack.up_detail)}"

    async def _passes(*_a, **_k):
        return True, "prešla", False

    async def _rehearsed(*_a, **_k):
        return True, "nasadenie vyskúšané"

    async def _updates(*_a, **_k):
        return True, ""

    monkeypatch.setattr(orchestrator, "_smoke_compose_target", lambda slug: (compose, roles, None))
    monkeypatch.setattr(orchestrator, "_build_provenance_env", _provenance)
    monkeypatch.setattr(orchestrator, "_boot_leg", _boot_leg)
    monkeypatch.setattr(orchestrator, "_run_aktualizacie_gate", _updates)
    monkeypatch.setattr(orchestrator, "_run_release_acceptance", _passes)
    monkeypatch.setattr(orchestrator.deploy_rehearsal, "rehearse", _rehearsed)

    def _with(*ups: tuple[int, str]) -> _Compose:
        fake = _Compose(*ups)
        monkeypatch.setattr(orchestrator, "_compose_smoke_step", fake)
        return fake

    return _with


async def _after_a_fix(slug: str) -> tuple[bool, str]:
    return await orchestrator._app_starts_after_fix(slug)


async def _in_the_verification(slug: str) -> tuple[bool, str]:
    (ok, detail), _acceptance = await orchestrator._run_release_smoke(slug, "1.0.0", (0, 0))
    return ok, detail


CALLERS = pytest.mark.parametrize("caller", [_after_a_fix, _in_the_verification], ids=["after a fix", "verification"])


@CALLERS
async def test_a_failed_download_is_built_once_more_and_a_good_second_try_passes(start_check, caller):
    compose = start_check((1, DOWNLOAD_OUTPUT), (0, ""))

    ok, _detail = await caller("nex-inbox")

    assert ok is True
    assert compose.up_calls == 2


@CALLERS
async def test_a_download_failing_twice_is_reported_once_as_a_download(start_check, caller):
    compose = start_check((1, DOWNLOAD_OUTPUT), (1, DOWNLOAD_OUTPUT))

    ok, detail = await caller("nex-inbox")

    assert ok is False
    assert orchestrator.is_download_failure(detail)
    assert compose.up_calls == 2


@CALLERS
async def test_a_broken_build_is_built_once(start_check, caller):
    compose = start_check((1, TYPO_OUTPUT))

    ok, detail = await caller("nex-inbox")

    assert ok is False
    assert not orchestrator.is_download_failure(detail)
    assert compose.up_calls == 1


# ── a Verifikácia a download stopped twice ──────────────────────────────────────────────────────────────────────────


def _verification_measures(monkeypatch, detail: str) -> dict[str, bool]:
    async def _smoke(*_a, **_k):
        return (False, detail), None

    auditor = {"called": False}

    async def _auditor(*_a, **_k):
        auditor["called"] = True
        raise AssertionError("the Auditor has nothing to judge — the app was never built")

    monkeypatch.setattr(orchestrator, "_run_release_smoke", _smoke)
    monkeypatch.setattr(orchestrator, "_write_release_note_to_disk", lambda *a, **k: None)
    monkeypatch.setattr(orchestrator, "invoke_agent_with_parse_retry", _auditor)
    return auditor


def _messages(db, version_id, **where) -> list[PipelineMessage]:
    query = select(PipelineMessage).where(PipelineMessage.version_id == version_id)
    for column, value in where.items():
        query = query.where(getattr(PipelineMessage, column) == value)
    return list(db.execute(query.order_by(PipelineMessage.seq)).scalars())


async def test_a_verification_stopped_by_a_download_says_so_with_one_button(db_session, monkeypatch):
    state = _seed_state_at_verifikacia(db_session)
    auditor = _verification_measures(monkeypatch, DOWNLOAD)

    settled = await orchestrator._run_verifikacia_round(db_session, state)

    assert auditor["called"] is False
    assert (settled.current_stage, settled.status, settled.block_reason) == ("verifikacia", "blocked", "check_failed")
    assert _messages(db_session, state.version_id, kind="verdict") == []  # no FAIL, so no fix card and no fix round
    assert orchestrator._latest_verifikacia_fix_scope(db_session, state.version_id) is None
    assert orchestrator.determine_available_actions(settled) == {"overit_bez_opravy"}
    last = _messages(db_session, state.version_id)[-1]
    assert last.content.startswith("Overenie sa nedalo dokončiť — pri stavbe aplikácie na skúšku spustenia")
    assert "Temporary failure in name resolution" in last.payload["technical_detail"]
    board = _board(db_session, state.version_id)
    assert board.check_failed_on_download is True
    assert "Stlač „Znova spustiť overenie“, nič netreba písať." in board.state.next_action
    assert "Skús znova" not in board.state.next_action


async def test_its_one_button_runs_the_verification_again(db_session, monkeypatch):
    state = _seed_state_at_verifikacia(db_session, iteration=1)
    _verification_measures(monkeypatch, DOWNLOAD)
    await orchestrator._run_verifikacia_round(db_session, state)
    dispatched = []
    monkeypatch.setattr(orchestrator, "_begin_dispatch", lambda db, st: dispatched.append(st.current_stage))

    new = await orchestrator.apply_action(
        db_session, version_id=state.version_id, action="overit_bez_opravy", payload={}
    )

    assert (new.current_stage, new.block_reason, new.iteration) == ("verifikacia", None, 1)  # no round spent
    assert dispatched == ["verifikacia"]


async def test_a_broken_build_in_the_verification_is_still_the_stavitels_fail(db_session, monkeypatch):
    state = _seed_state_at_verifikacia(db_session)
    _verification_measures(monkeypatch, TYPO)

    settled = await orchestrator._run_verifikacia_round(db_session, state)

    (verdict,) = _messages(db_session, state.version_id, kind="verdict")
    assert verdict.payload["verdict"] == "FAIL"
    assert verdict.payload["engine_override"] == "boot_fail"
    assert settled.block_reason != "check_failed"


def test_the_text_for_people_names_no_code_words():
    for text in (
        orchestrator.RELEASE_DOWNLOAD_FAILED_SMOKE,
        orchestrator.RELEASE_DOWNLOAD_FAILED_CONTENT,
        orchestrator.RELEASE_DOWNLOAD_FAILED_NEXT_ACTION,
    ):
        assert "pip" not in text and "docker" not in text.lower() and "Uprav" not in text
