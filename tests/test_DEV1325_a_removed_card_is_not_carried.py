"""DEV-1325 — a card of an earlier version that a later version removed from that version's guide is not carried: the
guide as the code in UAT has it (the delivered commit of the version on UAT) has no card of its title. Tester UAT, the
UAT page and the acceptance leave it out alike, and its tickets of UAT count it done. A card the later version only
changed is carried with its new text (DEV-1307); when the code in UAT has no such guide at all, the card keeps its
earlier text.

01.01.2027, NEX HelpDesk 1.3.0 at ICC s.r.o.: 1.3.0 removed „Bez prepojenia s NEX Knowledge je načítanie zašednuté“
from the guide of 1.1.0 and said why; the cockpit carried the card on in 1.1.0's text, the acceptance stayed greyed
(„zostáva 2 z 8: neotestované 2“) and the ticket „Chýba príprava v UAT“ of the card (DEV-1273) never closed. The
Director, on not carrying such a card: „súhlasím“.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest
from sqlalchemy import select

from backend.db.models.customers import Customer
from backend.db.models.projects import Project
from backend.db.models.skusac import BROKEN as SKUSAC_BROKEN
from backend.db.models.skusac import SkusacResult, SkusacRun
from backend.db.models.uat_check import TESTED, UatCheck, UatTicket
from backend.services import plane_tickets, uat_checks, uat_guide, uat_tickets
from backend.services.skusac import runner
from backend.tests.fake_plane import FakePlane, gateway_for
from tests.test_delivered_tokens_statement import _as, project  # noqa: F401 — the fixture is used by name
from tests.test_DEV995_the_version_on_uat_and_the_cards_carried_into_it import (
    AFTER,
    ARRIVED,
    BEFORE,
    DETAIL,
    EXPORT,
    ISDOC,
    _deployed,
)
from tests.test_DEV1270_one_preparation_ticket_per_installation_and_version import (
    NO_DETAIL,
    _comments,
    _green,
    _lacking,
    _one,
)
from tests.test_DEV1307_a_carried_card_is_read_as_the_code_in_uat_has_it import _commit
from tests.test_uat_shows_what_to_try import GUIDE, _verified

#: 0.2.0's guide as a later version leaves it: the card ISDOC removed.
WITHOUT_ISDOC = GUIDE.split(f"## {ISDOC}")[0]
#: 0.2.0's guide as a later version leaves it: the card ISDOC changed.
CHANGED_ISDOC = GUIDE.replace("1. Otvor faktúru RMJ.\n", "1. Otvor faktúru RMJ z januára.\n")
REMOVED_BY_030 = "Kartu vyradila verzia 0.3.0 z návodu verzie 0.2.0."


def _removing(root) -> dict[str, str]:
    return {uat_guide.relative_path("0.2.0"): WITHOUT_ISDOC}


def _changing(root) -> dict[str, str]:
    return {uat_guide.relative_path("0.2.0"): CHANGED_ISDOC}


def _deleting(root) -> dict[str, str]:
    """The later version's code has no guide of 0.2.0 at all."""
    (root / uat_guide.relative_path("0.2.0")).unlink()
    return {}


def _world(project, later_020=_removing, between=None):  # noqa: F811
    """MÁGERSTAV accepted 0.1.1 and tried 0.2.0 (the cards DETAIL and ISDOC, neither green); then 0.3.0 came, whose code
    changes 0.2.0's guide by *later_020* — or, with *between*, a finished 0.2.5 changed it so before 0.3.0."""
    db, root, owner, v010, _v011, _d010, _d011 = project
    v020 = _verified(db, v010.project_id, "0.2.0", _commit(root, {uat_guide.relative_path("0.2.0"): GUIDE}, "0.2.0"))
    if between is not None:
        _verified(db, v010.project_id, "0.2.5", _commit(root, between(root), "0.2.5"))
    files = {uat_guide.relative_path("0.3.0"): f"# Návod na skúšku v UAT\n\n## {EXPORT}\n1. Klikni Export.\n"}
    files |= later_020(root) if later_020 else {}
    v030 = _verified(db, v010.project_id, "0.3.0", _commit(root, files, "0.3.0"))
    customer = Customer(project_id=v010.project_id, name="MÁGERSTAV", slug="magerstav")
    db.add(customer)
    db.flush()
    _deployed(db, customer, "0.1.1", BEFORE - timedelta(days=9), "accept")
    _deployed(db, customer, "0.2.0", BEFORE - timedelta(days=2))
    _deployed(db, customer, "0.3.0", ARRIVED)
    _as(db, owner)
    return db, customer, v020, v030


def _titles(cards: runner.Cards) -> list[str]:
    return [s.title for s in cards.sections]


def _card(cards: runner.Cards, title: str) -> uat_guide.Section:
    return next(s for s in cards.sections if s.title == title)


def _items(client, customer, version: str) -> list[str]:
    answer = client.get(f"/api/v1/customers/{customer.id}/uat-checks", params={"version": version})
    assert answer.status_code == 200, answer.text
    return answer.json()["items"]


def _record(db, customer, version, item: str) -> None:
    db.add(UatCheck(customer_id=customer.id, version_id=version.id, item=item, status=TESTED, updated_at=AFTER))
    db.flush()


def _acceptance(db, customer) -> uat_checks.Progress:
    return uat_checks.acceptance_progress(db, customer, db.get(Project, customer.project_id), "0.3.0")


# --- a removed card is not carried -----------------------------------------------------------------------------------


def test_tester_does_not_try_a_card_the_later_version_removed(project) -> None:  # noqa: F811
    db, customer, _v020, v030 = _world(project)

    cards = runner.cards_to_try(db, customer, v030)

    assert _titles(cards) == [EXPORT, DETAIL], "the removed card ISDOC is not carried; DETAIL, still there, is"


def test_the_uat_page_neither_shows_nor_records_a_removed_card(client, project) -> None:  # noqa: F811
    db, customer, _v020, _v030 = _world(project)

    assert _items(client, customer, "0.2.0") == [DETAIL]
    answer = client.put(
        f"/api/v1/customers/{customer.id}/uat-checks",
        json={"version_number": "0.2.0", "item": ISDOC, "status": "tested"},
    )
    assert (answer.status_code, answer.json()["detail"]) == (422, uat_checks.UNKNOWN_ITEM)


def test_the_acceptance_does_not_wait_for_a_removed_card(project) -> None:  # noqa: F811
    db, customer, v020, v030 = _world(project)
    _record(db, customer, v030, EXPORT)
    _record(db, customer, v020, DETAIL)

    found = _acceptance(db, customer)

    assert found.items == [f"0.2.0: {DETAIL}", f"0.3.0: {EXPORT}"]
    assert uat_checks.acceptance_refusal(found) is None


def test_the_removal_names_the_version_that_removed_the_card(project) -> None:  # noqa: F811
    db, customer, v020, _v030 = _world(project, later_020=None, between=_removing)

    removed = uat_checks.removed_cards(db, customer.id, v020.id, [DETAIL, ISDOC])

    assert removed == {ISDOC: "Kartu vyradila verzia 0.2.5 z návodu verzie 0.2.0."}, "0.2.5, not the version on UAT"


# --- what stays carried ----------------------------------------------------------------------------------------------


def test_a_card_the_later_version_only_changed_is_carried_in_its_new_text(client, project) -> None:  # noqa: F811
    db, customer, _v020, v030 = _world(project, _changing)

    cards = runner.cards_to_try(db, customer, v030)

    assert _titles(cards) == [EXPORT, DETAIL, ISDOC]
    assert _card(cards, ISDOC).steps == ["Otvor faktúru RMJ z januára."], "DEV-1307 — the text of the code in UAT"
    assert _items(client, customer, "0.2.0") == [DETAIL, ISDOC]


def test_without_the_guide_in_the_code_in_uat_a_card_keeps_its_earlier_text(client, project) -> None:  # noqa: F811
    db, customer, v020, v030 = _world(project, _deleting)

    cards = runner.cards_to_try(db, customer, v030)

    assert _titles(cards) == [EXPORT, DETAIL, ISDOC]
    assert _card(cards, ISDOC).steps == ["Otvor faktúru RMJ."], "the earlier version's text"
    assert cards.files_at[ISDOC][1] != cards.files_at[EXPORT][1], "read at the earlier version's commit"
    assert _items(client, customer, "0.2.0") == [DETAIL, ISDOC]
    assert uat_checks.removed_cards(db, customer.id, v020.id, [DETAIL, ISDOC]) == {}


# --- the tickets of UAT count a removed card done --------------------------------------------------------------------


@pytest.fixture
def world(project, monkeypatch):  # noqa: F811
    """The world with Plane and a run of 0.3.0 — as DEV-1119's, with ISDOC removed from 0.2.0's guide by 0.3.0."""
    db, customer, v020, v030 = _world(project)
    owner = project[2]
    fake = FakePlane()
    monkeypatch.setattr(plane_tickets, "gateway", lambda: gateway_for(fake))
    owner.first_name, owner.last_name = "Zoltán", "Rausch"
    project_row = db.get(Project, customer.project_id)
    project_row.plane_module_id = "m1"
    fake.modules += [{"id": "m1", "name": project_row.name}]
    run = SkusacRun(
        customer_id=customer.id, version_id=v030.id, status="running", cards=[EXPORT], steps=[], started_by=owner.id
    )
    db.add(run)
    db.flush()
    return db, customer, v020, v030, run, fake


def test_a_removed_card_is_done_in_its_preparation_ticket_which_closes_with_the_rest(world) -> None:
    db, customer, v020, v030, run, fake = world
    _lacking(db, run, EXPORT, v030, said=NO_DETAIL)
    _lacking(db, run, ISDOC, v020)  # listed before 0.3.0 removed it

    assert asyncio.run(uat_tickets.follow_once(db)) == []

    issue = _one(fake)
    assert issue["state"] == "s-todo", "EXPORT still lacks its preparation"
    assert f"2. Karta „{ISDOC}“ — hotové: {REMOVED_BY_030}" in issue["description_html"]
    assert f"1. Karta „{EXPORT}“<br>" in issue["description_html"]

    _green(db, customer, v030, EXPORT, v030, run.started_by)
    assert asyncio.run(uat_tickets.follow_once(db)) == []

    assert issue["state"] == "s-cancelled"
    [comment] = _comments(fake, issue)
    assert f"karta „{EXPORT}“ prešla — označil ju Tester UAT" in comment
    assert "Ostatné karty tiketu sú zelené alebo ich novšia verzia z návodu vyradila" in comment
    assert "Zelené sú všetky karty tiketu" not in comment
    assert db.scalar(select(UatTicket.followed_at).where(UatTicket.item == ISDOC)) is not None


def test_a_broken_tickets_removed_card_closes_it_with_the_sentence(world) -> None:
    db, _customer, v020, _v030, run, fake = world
    row = SkusacResult(run_id=run.id, item=ISDOC, outcome=SKUSAC_BROKEN, said="Kód chýba.", quote="Chyba")
    db.add(row)
    db.flush()
    runner._into_uat(db, run.id, row, uat_guide.Section(title=ISDOC, steps=["Otvor faktúru RMJ."]), v020.id)

    assert asyncio.run(uat_tickets.follow_once(db)) == []

    issue = _one(fake)
    assert issue["name"] == f"Nefunguje v UAT: {ISDOC}"
    assert issue["state"] == "s-cancelled"
    [comment] = _comments(fake, issue)
    assert f"sa bod „{ISDOC}“ už neskúša: {REMOVED_BY_030} Nebolo čo opraviť, tiket je preto uzavretý." in comment
