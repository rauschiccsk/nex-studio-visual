"""DEV-1307 — a card carried from an earlier version is read as the code in UAT has it: its text (steps, preparation,
files, programs) and its test set come from the earlier version's guide at the verified commit of the version in UAT;
which cards are carried stays the earlier version's.

31.12.2026, NEX Archive 0.2.4 at ICC s.r.o.: two cards of 0.2.2 stayed „Pre človeka“ for missing data although 0.2.3
and 0.2.4 had put their preparation (a program and two files) into 0.2.2's guide and test set — Tester read the cards
at 0.2.2's commit, where the program did not exist. The Director, on the proposal to read them from the code in UAT:
„Súhlasím“.
"""

from __future__ import annotations

from datetime import timedelta

from backend.db.models.customers import Customer
from backend.db.models.uat_check import TESTED, UatCheck
from backend.services import uat_guide
from backend.services.skusac import runner
from tests.test_delivered_tokens_statement import _as, _git, _write, project  # noqa: F401 — the fixture is used by name
from tests.test_DEV995_the_version_on_uat_and_the_cards_carried_into_it import (
    ARRIVED,
    BEFORE,
    DETAIL,
    EXPORT,
    ISDOC,
    _deployed,
)
from tests.test_uat_shows_what_to_try import GUIDE, _verified

PROGRAM = "skuska/priprava.py"
FILE = "skuska/doklad.isdoc"
#: What a later version adds to the earlier card: its preparation and its file.
FIXED = GUIDE.replace("1. Otvor faktúru RMJ.\n", f"Príprava údajov: {PROGRAM}\nSúbor: {FILE}\n1. Nahraj faktúru RMJ.\n")


def _commit(root, files: dict[str, str], message: str) -> str:
    for path, text in files.items():
        _write(root, path, text)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", message)
    return _git(root, "rev-parse", "HEAD").strip()


def _in_set(root, number: str, name: str) -> str:
    return (uat_guide.test_set_dir(root, number) / name.removeprefix("skuska/")).relative_to(root).as_posix()


def _fix(root, guide: str = FIXED, file: str = "ISDOC z 0.3.0") -> dict[str, str]:
    """What a later version changes in 0.2.0's guide and test set."""
    return {
        uat_guide.relative_path("0.2.0"): guide,
        _in_set(root, "0.2.0", PROGRAM): "print('hotovo')\n",
        _in_set(root, "0.2.0", FILE): file,
    }


def _world(project, later_020=None):  # noqa: F811
    """0.2.0 has the card ISDOC without its preparation; 0.3.0 changes 0.2.0's guide and test set by *later_020*."""
    db, root, owner, v010, _v011, _d010, _d011 = project
    v020 = _verified(db, v010.project_id, "0.2.0", _commit(root, {uat_guide.relative_path("0.2.0"): GUIDE}, "0.2.0"))
    files = {uat_guide.relative_path("0.3.0"): f"# Návod na skúšku v UAT\n\n## {EXPORT}\n1. Klikni Export.\n"}
    files |= later_020(root) if later_020 else {}
    v030 = _verified(db, v010.project_id, "0.3.0", _commit(root, files, "0.3.0"))
    customer = Customer(project_id=v010.project_id, name="MÁGERSTAV", slug="magerstav")
    db.add(customer)
    db.flush()
    _deployed(db, customer, "0.1.1", BEFORE - timedelta(days=9), "accept")
    _deployed(db, customer, "0.2.0", BEFORE - timedelta(days=2))
    _deployed(db, customer, "0.3.0", ARRIVED)
    db.add(UatCheck(customer_id=customer.id, version_id=v020.id, item=DETAIL, status=TESTED, updated_at=BEFORE))
    db.flush()
    _as(db, owner)
    return db, root, customer, v030


def _card(cards: runner.Cards, title: str) -> uat_guide.Section:
    return next(s for s in cards.sections if s.title == title)


def test_a_fix_not_yet_in_the_verified_code_in_uat_is_not_what_tester_gets(project) -> None:  # noqa: F811
    db, root, customer, v030 = _world(project)
    _commit(root, _fix(root), "fix: the preparation of 0.2.0's card")  # after 0.3.0 was verified — not in UAT

    cards = runner.cards_to_try(db, customer, v030)

    assert _card(cards, ISDOC).programs == [] and cards.file_reader(ISDOC)(PROGRAM) is None


def test_the_carried_card_says_and_reads_what_the_verified_code_in_uat_has(project) -> None:  # noqa: F811
    db, root, customer, v030 = _world(project, _fix)

    cards = runner.cards_to_try(db, customer, v030)

    card = _card(cards, ISDOC)
    assert (card.programs, card.files) == ([PROGRAM], [FILE])
    assert cards.file_reader(ISDOC)(PROGRAM) == b"print('hotovo')\n"
    assert cards.file_reader(ISDOC)(FILE) == b"ISDOC z 0.3.0"
    assert cards.origins[ISDOC] != cards.origins[EXPORT], "still the card of 0.2.0, numbered as carried"


def test_a_card_the_code_in_uat_no_longer_has_is_carried_under_neither_title(project) -> None:  # noqa: F811
    """DEV-1325 changed what this said: such a card kept its earlier text; now the later version removed it, and only a
    card whose guide the code in UAT lacks altogether keeps its earlier text
    (``tests/test_DEV1325_a_removed_card_is_not_carried.py``)."""
    renamed = FIXED.replace(f"## {ISDOC}", "## Iný názov karty")
    assert renamed != FIXED
    db, root, customer, v030 = _world(project, lambda root: _fix(root, guide=renamed))

    cards = runner.cards_to_try(db, customer, v030)

    titles = [s.title for s in cards.sections]
    assert ISDOC not in titles, "DEV-1325 — the code in UAT removed it"
    assert "Iný názov karty" not in titles, "which cards are carried stays the earlier's"
