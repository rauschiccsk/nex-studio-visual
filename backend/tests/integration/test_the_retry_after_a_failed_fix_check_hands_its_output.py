"""DEV-827 — „Skús znova“ after a failed check after a fix hands the Staviteľ the check's output.

19.12.2026, NEX Archive 0.1.0: the check after a fix failed, and the cockpit told the Manažér „Dôvod je nižšie
v technickom detaile — napíš agentovi, čo s tým, a stlač „Skús znova““. 20.12. he pressed it with nothing written; the
screen sent its own sentence „Kontrola po oprave neprešla — zisti príčinu z výpisu posledného behu a oprav ju.“ and the
Staviteľ answered „Kontrola po oprave vraj neprešla, ale jej výpis nemám“ — and stopped the build on a fault of the
cockpit. The output lay in the check's own message; the directive carried only the text the screen sent. Director, on
the finding and the proposal: „Súhlasím“.

Pinned: the directive of that „Skús znova“ carries the output, with the screen's sentence or the Manažér's own words; a
failed download stays a plain retry (DEV-371); a later „Uprav“ takes no old output along; the sentence for the Manažér
no longer asks him to hand the output over.
"""

from __future__ import annotations

from backend.services import orchestrator
from backend.tests.integration.test_a_failed_download_is_retried_and_named import DOWNLOAD, TYPO, _last, _measured
from backend.tests.integration.test_fix_round_is_remeasured import _seed

#: What the screen sends on „Skús znova“ with nothing written (frontend blockRecovery.ts, DEFAULT_CHECK_FIX).
SCREEN_SENTENCE = "Kontrola po oprave neprešla — zisti príčinu z výpisu posledného behu a oprav ju."


def _framed(comment: str) -> str:
    return f"Manažér ťa vrátil na úpravu fázy 'programovanie': {comment}"


async def _uprav(db, version, comment: str):
    payload = {"comment": comment}
    await orchestrator.apply_action(db, version_id=version.id, action="uprav", payload=payload)
    return orchestrator.dispatch_directive(db, version.id, "uprav", payload, "programovanie")


async def _failed_check(db, monkeypatch, output: str):
    version, state = _seed(db)
    _measured(monkeypatch, (False, output))
    assert await orchestrator._settle_fix_boot_recheck(db, state) is True
    assert (state.status, state.block_reason) == ("blocked", "check_failed")
    return version, state


async def test_the_retry_with_nothing_written_hands_the_staviteľ_the_checks_output(db_session, monkeypatch):
    version, _state = await _failed_check(db_session, monkeypatch, TYPO)

    directive = await _uprav(db_session, version, SCREEN_SENTENCE)

    assert directive is not None and TYPO in directive
    assert directive == f"{_framed(SCREEN_SENTENCE)}\n\n{orchestrator.FIX_CHECK_OUTPUT.format(output=TYPO)}"


async def test_the_managers_own_words_go_with_the_output(db_session, monkeypatch):
    version, _state = await _failed_check(db_session, monkeypatch, TYPO)

    directive = await _uprav(db_session, version, "Pozri sa na závislosti backendu.")

    assert directive == (
        f"{_framed('Pozri sa na závislosti backendu.')}\n\n{orchestrator.FIX_CHECK_OUTPUT.format(output=TYPO)}"
    )


async def test_a_failed_download_stays_a_plain_retry(db_session, monkeypatch):
    version, _state = await _failed_check(db_session, monkeypatch, DOWNLOAD)

    directive = await _uprav(db_session, version, "Skús to prosím znova.")

    assert directive == _framed("Skús to prosím znova.")


async def test_a_later_uprav_takes_no_old_output_along(db_session, monkeypatch):
    version, state = await _failed_check(db_session, monkeypatch, TYPO)
    await _uprav(db_session, version, SCREEN_SENTENCE)
    state.status, state.block_reason = "awaiting_manazer", None  # the round settled; the Manažér steers again
    db_session.flush()

    directive = await _uprav(db_session, version, "Ešte uprav popis tlačidla.")

    assert directive == _framed("Ešte uprav popis tlačidla.")


async def test_the_manazer_is_not_asked_to_hand_the_output_over(db_session, monkeypatch):
    version, state = await _failed_check(db_session, monkeypatch, TYPO)

    told = _last(db_session, version.id).content
    assert "napíš agentovi" not in told and "Staviteľ ho dostane sám" in told
    assert "Napíš, čo treba opraviť" not in state.next_action
    assert "Staviteľ dostane výpis kontroly sám" in state.next_action
