"""DEV-680 — Poradca's choice that carries the mark the cockpit shows him („(odporúča Staviteľ)“) is still the option.

08.12.2026, NEX Finance 0.2.0, Príprava: on card 4 the Staviteľ recommended „Áno, zaradiť do tejto verzie“ and Poradca
answered „Áno, zaradiť do tejto verzie (odporúča Staviteľ)“ — the option's text with the mark the question to him puts
beside the recommended option. The match was word for word, so his choice became his own wording, the agreement was not
seen, and the Manažér's card showed two purple buttons with the same answer. Director: „…na prvý pohľad nie je mi jasné
o čo sa rozhodujem. Fialové tlačídla obsahujú skoro tú istú informáciu.“ — „Súhlasím, implementuj DEV-678, DEV-679 a
DEV-680.“
"""

from __future__ import annotations

from backend.services import agreement

CARD = {
    "key": "overview-wrong-key",
    "options": [
        {"id": "include", "label": "Áno, zaradiť do tejto verzie", "recommended": True},
        {"id": "later", "label": "Nie, nechať na ďalšiu verziu"},
    ],
}


def _payload(choice: str) -> dict:
    return agreement.decision_payload(CARD, agreement.Assessment(choice, "dôvod"))


def test_the_choice_with_the_mark_of_the_recommended_option_is_that_option():
    assert _payload("Áno, zaradiť do tejto verzie (odporúča Staviteľ)")["option_id"] == "include"


def test_the_mark_is_the_one_the_question_to_poradca_puts_there():
    lines = agreement._card_lines([{"question": "Q", "options": CARD["options"]}])

    assert f"- Áno, zaradiť do tejto verzie{agreement.RECOMMENDED_MARK}" in lines


def test_the_plain_option_text_is_still_the_option():
    assert _payload("Áno, zaradiť do tejto verzie")["option_id"] == "include"
    assert _payload("Nie, nechať na ďalšiu verziu.")["option_id"] == "later"


def test_a_wording_of_his_own_stays_his_own():
    payload = _payload("Áno, ale len pre správcu (odporúča Staviteľ)")

    assert "option_id" not in payload
    assert payload["free_text"] == "Áno, ale len pre správcu (odporúča Staviteľ)"


def test_the_card_says_the_options_text_without_the_mark():
    choice = agreement.Assessment("Áno, zaradiť do tejto verzie (odporúča Staviteľ)", "dôvod")

    label = agreement.proposal_label(CARD, choice, agreement.decision_payload(CARD, choice))

    assert label == "Áno, zaradiť do tejto verzie"


def test_a_wording_of_his_own_is_said_as_he_wrote_it():
    choice = agreement.Assessment("Áno, ale len pre správcu", "dôvod")

    label = agreement.proposal_label(CARD, choice, agreement.decision_payload(CARD, choice))

    assert label == "Áno, ale len pre správcu"
