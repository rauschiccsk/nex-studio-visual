"""DEV-749 / DEV-750 — a card that can be tried only from a day on waits for the day; a card a newer version replaced is
not offered — neither counts as not tried. DEV-1124: the replaced card leaves the list entirely (by a newer card or by a
sentence of the project's note), it does not wait.

14.12.2026 the UAT tests at MÁGERSTAV: NEX DualBook had 8 cards possible only after the VAT closing of December (from
1. 1. 2027), and cards of 0.1.0–0.4.0 described „Správa“, „Zmeniť“ and colour themes that 0.3.0–0.5.0 had changed —
the Manažér would have written them down as not working although the app was right. The Director: „Postup musí byť
systematický a vykonateľný.“ — „Súhlasím, doplň tiket a priprav skúšku.“
"""

from __future__ import annotations

from datetime import date

from backend.db.models.customers import Customer
from backend.services import uat_checks, uat_guide
from tests.test_delivered_tokens_statement import _as, _git, _write, project  # noqa: F401 — the fixture is used by name
from tests.test_DEV727_a_change_tried_at_the_deployment import _get
from tests.test_uat_checks import on_uat
from tests.test_uat_shows_what_to_try import _verified

OLD = "Správa sa otvorí"
CLOSING = "Uzávierka DPH za december"
THEME = "Téma Živá"
NEW = "Firma a evidencia sa otvorí"


def _card(title: str, extra: str = "") -> str:
    return (
        f"## {title}\nObrazovka: Prehľad\n1. Otvor obrazovku.\nOčakávané: otvorí sa.\n"
        f"Zákazník: rovnaké pre všetkých\n{extra}\n"
    )


def _world(project, note: str | None = None):  # noqa: F811
    db, root, owner, v010, _v011, _d010, _d011 = project
    _write(root, uat_guide.relative_path("0.2.0"), _card(OLD) + _card(CLOSING, "Kedy: od 1. 1. 2027\n") + _card(THEME))
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "feat: 0.2.0")
    _verified(db, v010.project_id, "0.2.0", _git(root, "rev-parse", "HEAD").strip())
    _write(root, uat_guide.relative_path("0.3.0"), _card(NEW, f"Nahrádza: {OLD} (0.2.0)\n"))
    if note is not None:
        _write(root, uat_guide.SUPPLEMENT_PATH, note)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "feat: 0.3.0")
    _verified(db, v010.project_id, "0.3.0", _git(root, "rev-parse", "HEAD").strip())
    customer = Customer(project_id=v010.project_id, name="MÁGERSTAV s.r.o.", slug="mager")
    db.add(customer)
    db.flush()
    on_uat(db, customer, "0.3.0")
    _as(db, owner)
    return db, customer


def test_a_card_replaced_by_a_newer_version_and_one_waiting_for_its_day_are_not_to_try(client, project, monkeypatch):  # noqa: F811
    monkeypatch.setattr(uat_checks, "today", lambda: date(2026, 12, 14))
    _db, customer = _world(project)

    found = _get(client, customer)

    assert found["items"] == [CLOSING, THEME]
    assert found["waiting"] == {CLOSING: uat_checks.WAITS_FROM.format(day="1. 1. 2027")}
    assert found["untested"] == [THEME]


def test_on_its_day_the_card_is_offered(client, project, monkeypatch):  # noqa: F811
    monkeypatch.setattr(uat_checks, "today", lambda: date(2027, 1, 1))
    _db, customer = _world(project)

    found = _get(client, customer)

    assert CLOSING not in found["waiting"]
    assert found["untested"] == [CLOSING, THEME]


def test_the_projects_note_replaces_a_card_of_a_version_already_released(client, project, monkeypatch):  # noqa: F811
    """A released version's guide stays the verified commit's — the note, read as the project has it now, says it."""
    monkeypatch.setattr(uat_checks, "today", lambda: date(2027, 1, 1))
    _db, customer = _world(project, note=f"## Témy Živá a Základná sú od 0.5.0 preč\nNahrádza: {THEME} (0.2.0)\n")

    found = _get(client, customer)

    assert found["items"] == [CLOSING]
    assert found["waiting"] == {}
    assert found["untested"] == [CLOSING]
