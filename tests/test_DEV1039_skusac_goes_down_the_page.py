"""DEV-1039 — Skúšač UAT tries the cards in the order the UAT page numbers them.

29.12.2026 (NEX DualBook 0.8.2 at MÁGERSTAV) the Director: „testovací agent preskakuje niektoré testy - prečo sa to
deje, prečo neide v navrhnutom poradí?“ Skúšač did not skip: after the version's own cards it took the carried ones
from the NEWEST earlier version, while the page (``UatCards.tsx``, DEV-995) lists them from the OLDEST — so on the
page it seemed to jump. One rule now: the version's own cards, then the carried ones from the oldest version on, each
version in its guide's order.
"""

from __future__ import annotations

from datetime import timedelta

from backend.db.models.customers import Customer
from backend.services import uat_guide
from backend.services.skusac import runner
from tests.test_delivered_tokens_statement import _as, _git, _write, project  # noqa: F401 — the fixture is used by name
from tests.test_DEV995_the_version_on_uat_and_the_cards_carried_into_it import ARRIVED, BEFORE, _deployed
from tests.test_uat_shows_what_to_try import _verified


def _guide(*titles: str) -> str:
    return "# Návod na skúšku v UAT\n\n" + "".join(f"## {t}\n1. Klikni.\nOčakávané: Ide to.\n\n" for t in titles)


def _version(db, root, project_id, number, *titles):
    _write(root, uat_guide.relative_path(number), _guide(*titles))
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", f"feat: {number}")
    return _verified(db, project_id, number, _git(root, "rev-parse", "HEAD").strip())


def test_the_carried_cards_come_from_the_oldest_version_on(project):  # noqa: F811
    db, root, owner, v010, _v011, _d010, _d011 = project
    _version(db, root, v010.project_id, "0.2.0", "A z 0.2.0", "B z 0.2.0")
    _version(db, root, v010.project_id, "0.3.0", "C z 0.3.0", "D z 0.3.0")
    v040 = _version(db, root, v010.project_id, "0.4.0", "E z 0.4.0")
    customer = Customer(project_id=v010.project_id, name="MÁGERSTAV", slug="magerstav")
    db.add(customer)
    db.flush()
    _deployed(db, customer, "0.1.1", BEFORE - timedelta(days=9), "accept")
    _deployed(db, customer, "0.2.0", BEFORE - timedelta(days=3))
    _deployed(db, customer, "0.3.0", BEFORE - timedelta(days=2))
    _deployed(db, customer, "0.4.0", ARRIVED)
    _as(db, owner)

    cards = runner.cards_to_try(db, customer, v040)

    assert [s.title for s in cards.sections] == ["E z 0.4.0", "A z 0.2.0", "B z 0.2.0", "C z 0.3.0", "D z 0.3.0"]
