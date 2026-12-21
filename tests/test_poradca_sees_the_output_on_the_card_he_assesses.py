"""DEV-828 — in the agreement Poradca assesses a card with everything the Manažér's card shows, its output included.

21.12.2026 NEX Archive 0.1.0: the card of Verifikácia carried Docker's refusal of a mount in its technical detail. The
agreement's question listed the card's question, explanation and options only, so Poradca read „Skúška po spustení
zlyhala“ and wrote that the finding had no output — while the screen showed it to the Manažér.
"""

from __future__ import annotations

from backend.db.models import agreement as rows
from backend.services import agreement

OUTPUT = (
    "Skúška nasadenia (nová inštalácia) zlyhala — inštalácia sa nepostavila alebo nespustila:\n"
    'Error response from daemon: invalid mount config for type "volume": invalid mount path: '
    "'-archive-unprepared}' mount path must be absolute"
)
RATIONALE = "Nález je v kóde aplikácie a Staviteľ ho opraví sám."


def _card(**extra) -> dict:
    return {
        "key": "verifikacia_fix_next",
        "question": "Verifikácia našla blokujúcu chybu. Ako chceš pokračovať?",
        "explanation": "Skúška po spustení zlyhala",
        "options": [{"id": "fix", "label": "Nechaj to opraviť", "recommended": True}],
        **extra,
    }


def _question(card: dict) -> list[str]:
    subject = agreement.Subject(kind=rows.KIND_CARDS, seq=1, consultation={"decisions": [card]})
    return agreement.question_for(subject, 3, 5).split("\n")


def test_poradca_reads_the_output_the_card_carries():
    lines = _question(_card(technical_detail=OUTPUT, rationale=RATIONALE))

    detail = lines.index("Technický detail: " + OUTPUT.split("\n")[0])
    assert lines[detail + 1] == OUTPUT.split("\n")[1]
    assert "Zdôvodnenie odporúčania: " + RATIONALE in lines


def test_a_card_without_a_detail_adds_no_empty_line():
    lines = _question(_card(technical_detail="  ", rationale=""))

    assert not [line for line in lines if line.startswith(("Technický detail:", "Zdôvodnenie odporúčania:"))]
