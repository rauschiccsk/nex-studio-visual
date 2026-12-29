"""DEV-981 — Tester UAT's result is recorded where a person's is, with its evidence, and a broken card has its ticket.

Step 4 of six of NEX Studio Visual 6.0.0 (the Director 28.12.2026 on the plan: „schvaľujem“). A card Tester tried is
„Vyskúšané“ or „Nefunguje“ in the record of UAT checks — the acceptance, the strips and the board read it as they read
a person's — named „Tester UAT“ and carrying what happened, the quote and the screenshot. A broken card files the ticket
„Nefunguje v UAT“ in the name of the Manažér who started the run, a fix of the delivered code (the Director 10.10.2026:
a fix of what the approved specification says is never billed), once per card; when the card works again, the ticket is
closed as a person's is (DEV-624). The Manažér may change Tester's result — the record is then his. A card he postponed
is his decision: Tester neither tries it nor overwrites it.
"""

from __future__ import annotations

import asyncio
import uuid

import pytest
from sqlalchemy import select

from backend.db.models.projects import Project
from backend.db.models.skusac import BROKEN, HUMAN, TESTED, SkusacResult, SkusacRun
from backend.db.models.skusac import DONE as RUN_DONE
from backend.db.models.uat_check import POSTPONED, UatCheck, UatTicket
from backend.services import plane_tickets, uat_checks, uat_guide, uat_tickets
from backend.services.poradca.secrets_filter import REDACTED
from backend.services.skusac import runner
from backend.tests.fake_plane import FakePlane, gateway_for
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_DEV980_skusac_tries_the_cards import (  # noqa: F401 — the fixture is used by name
    APP,
    CUSTOMERS_VALUE,
    PNG,
    FakeBrowser,
    _drive,
    wired,
)
from tests.test_uat_checks import DETAIL, ISDOC

WORK_KIND_BUG = "Druh práce: Oprava (BUG)"


@pytest.fixture
def plane(wired, monkeypatch) -> FakePlane:  # noqa: F811
    fake = FakePlane()
    monkeypatch.setattr(plane_tickets, "gateway", lambda: gateway_for(fake))
    # The account's names find its responsible person in Plane; the project's module is where its tickets go.
    wired.owner.first_name, wired.owner.last_name = "Zoltán", "Rausch"
    project_row = wired.db.get(Project, wired.customer.project_id)
    project_row.plane_module_id = "m1"
    fake.modules += [{"id": "m1", "name": project_row.name}]
    wired.db.flush()
    return fake


def _run(wired, mode: str) -> SkusacRun:  # noqa: F811
    wired.seen.mode = mode
    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)
    _drive(run.id)
    wired.db.refresh(run)
    assert run.status == RUN_DONE, run.error
    return run


def _results(db, run) -> dict[str, SkusacResult]:
    return {r.item: r for r in db.execute(select(SkusacResult).where(SkusacResult.run_id == run.id)).scalars()}


def _records(db) -> dict[str, UatCheck]:
    return {c.item: c for c in db.execute(select(UatCheck)).scalars()}


def _progress(wired) -> uat_checks.Progress:  # noqa: F811
    return uat_checks.progress(wired.db, wired.customer.id, wired.version, [DETAIL, ISDOC])


def _label_names(plane: FakePlane, issue: dict) -> set[str]:
    by_id = {label["id"]: label["name"] for label in plane.labels}
    return {by_id[i] for i in issue["labels"]}


def test_a_broken_card_is_skusacs_record_with_its_evidence_and_files_its_ticket(wired, plane) -> None:  # noqa: F811
    run = _run(wired, "result")

    results, records = _results(wired.db, run), _records(wired.db)
    assert set(records) == {DETAIL, ISDOC}
    for item in (DETAIL, ISDOC):
        record, result = records[item], results[item]
        assert (record.status, record.checked_by, record.clear, record.skusac_result_id) == (
            BROKEN,
            None,
            None,
            result.id,
        )
        assert record.note == f"PDF sa neotvorilo, kód {REDACTED}", "the record says what Tester saw, filtered"
    found = _progress(wired)
    assert found.broken == [DETAIL, ISDOC] and found.tested == 0, "the acceptance counts it as a person's record"
    check = found.checks[DETAIL]
    assert (check.checked_by, check.quote, check.has_screenshot, check.skusac_result_id) == (
        uat_checks.SKUSAC,
        "Chyba 500",
        True,
        results[DETAIL].id,
    )

    issues = sorted(plane.issues.values(), key=lambda i: i["sequence_id"])
    assert [i["name"] for i in issues] == [f"Nefunguje v UAT: {DETAIL}", f"Nefunguje v UAT: {ISDOC}"]
    assert all(WORK_KIND_BUG in _label_names(plane, i) for i in issues), "a fix of the delivered code — never billed"
    text = issues[0]["description_html"]
    for line in (
        f"V UAT u zákazníka MÁGERSTAV vo verzii 0.2.0 nefunguje: {DETAIL}.",
        "1. Otvor zoznam faktúr.",
        "Očakávané: Detail sa otvorí aj s PDF.",
        f"Čo sa stalo: PDF sa neotvorilo, kód {REDACTED}",
        "Na obrazovke: „Chyba 500“",
        f"Adresa: {APP}/faktury",
        "Zistil Tester UAT; snímka obrazovky je pri výsledku karty na stránke UAT v NEX Studio Visual.",
        "Zoltán Rausch cez NEX Studio Visual (zo skúšky na UAT)",
    ):
        assert line in text, line
    assert CUSTOMERS_VALUE not in text
    links = {t.item: t for t in wired.db.execute(select(UatTicket)).scalars()}
    assert {item: (t.plane_identifier, t.filed_by) for item, t in links.items()} == {
        DETAIL: (results[DETAIL].ticket, wired.owner.id),
        ISDOC: (results[ISDOC].ticket, wired.owner.id),
    }
    assert results[DETAIL].ticket.startswith("DEV-") and results[DETAIL].ticket_error is None


def test_a_card_still_broken_keeps_its_open_ticket(wired, plane) -> None:  # noqa: F811
    first = _results(wired.db, _run(wired, "result"))
    again = _results(wired.db, _run(wired, "result"))

    assert len(plane.issues) == 2, "no second ticket for a card whose ticket is open"
    assert {item: r.ticket for item, r in again.items()} == {item: r.ticket for item, r in first.items()}
    assert _records(wired.db)[DETAIL].skusac_result_id == again[DETAIL].id, "the newest result is the evidence"


def test_a_card_that_works_again_closes_its_ticket_in_skusacs_name(wired, plane) -> None:  # noqa: F811
    _run(wired, "result")
    run = _run(wired, "works")

    results, records = _results(wired.db, run), _records(wired.db)
    assert {item: (r.status, r.skusac_result_id) for item, r in records.items()} == {
        DETAIL: (TESTED, results[DETAIL].id),
        ISDOC: (TESTED, results[ISDOC].id),
    }
    assert results[DETAIL].ticket is None, "a card that works has no ticket"
    found = _progress(wired)
    assert (found.tested, found.broken) == (2, [])

    assert asyncio.run(uat_tickets.follow_once(wired.db)) == []
    comments = [c["comment_html"] for issue in plane.issues.values() for c in plane.comments.get(issue["id"], [])]
    assert len(comments) == 2 and all("— označil ho Tester UAT " in c for c in comments)
    assert {i["state"] for i in plane.issues.values()} == {"s-cancelled"}


def test_the_manazer_may_change_skusacs_result_and_the_record_is_then_his(wired, plane) -> None:  # noqa: F811
    _run(wired, "result")
    uat_checks.record(wired.db, wired.customer.id, wired.version, [DETAIL, ISDOC], DETAIL, TESTED, None, wired.owner.id)

    record = _records(wired.db)[DETAIL]
    assert (record.status, record.checked_by, record.skusac_result_id) == (TESTED, wired.owner.id, None)
    check = _progress(wired).checks[DETAIL]
    assert (check.checked_by, check.quote, check.has_screenshot) == ("Zoltán Rausch", None, False)


def test_a_card_the_manazer_postponed_is_neither_tried_nor_overwritten(wired, plane) -> None:  # noqa: F811
    uat_checks.record(
        wired.db,
        wired.customer.id,
        wired.version,
        [DETAIL, ISDOC],
        DETAIL,
        POSTPONED,
        "Až po uzávierke.",
        wired.owner.id,
    )
    run = _run(wired, "result")

    assert run.cards == [ISDOC]
    assert set(_results(wired.db, run)) == {ISDOC}
    assert (_records(wired.db)[DETAIL].status, _records(wired.db)[DETAIL].note) == (POSTPONED, "Až po uzávierke.")
    # Postponed while the card was being tried: the result stays Tester's, the record the Manažér's.
    late = SkusacResult(run_id=run.id, item=DETAIL, outcome=BROKEN, said="Nefunguje.", quote="Chyba")
    wired.db.add(late)
    wired.db.flush()
    assert uat_checks.record_skusac(wired.db, wired.customer.id, wired.version, late) is False
    assert _records(wired.db)[DETAIL].status == POSTPONED


def test_a_card_for_a_person_or_unfinished_leaves_the_record_alone(wired, plane) -> None:  # noqa: F811
    _run(wired, "quiet")
    assert _records(wired.db) == {} and plane.issues == {}
    other = SkusacRun(customer_id=wired.customer.id, version_id=wired.version.id, status=RUN_DONE, cards=[], steps=[])
    wired.db.add(other)
    wired.db.flush()
    human = SkusacResult(run_id=other.id, item=DETAIL, outcome=HUMAN, said="Potrebuje telefón.")
    wired.db.add(human)
    wired.db.flush()
    assert uat_checks.record_skusac(wired.db, wired.customer.id, wired.version, human) is False
    assert _records(wired.db) == {}


def test_a_ticket_plane_refuses_is_said_beside_the_result(wired, plane) -> None:  # noqa: F811
    wired.owner.first_name, wired.owner.last_name = "Neznámy", "Človek"  # no responsible person of this name
    wired.db.flush()
    results = _results(wired.db, _run(wired, "result"))

    assert plane.issues == {}
    assert results[DETAIL].ticket is None
    assert results[DETAIL].ticket_error.startswith("Tiket sa nepodarilo založiť: ")
    assert _records(wired.db)[DETAIL].status == BROKEN, "the card is still recorded broken"


def test_a_run_whose_manazer_is_gone_files_no_ticket_and_says_why(wired, plane, monkeypatch) -> None:  # noqa: F811
    real = runner._into_uat

    # DEV-995: the result goes with the version its card belongs to (a card carried from an earlier version).
    def without_manazer(db, run_id, row, section, origin=None):
        db.get(SkusacRun, run_id).started_by = None
        return real(db, run_id, row, section, origin)

    monkeypatch.setattr(runner, "_into_uat", without_manazer)
    results = _results(wired.db, _run(wired, "result"))
    assert {r.ticket_error for r in results.values()} == {runner.NO_MANAZER} and plane.issues == {}


def test_what_fails_after_the_result_never_takes_the_result(wired, plane, monkeypatch) -> None:  # noqa: F811
    def broken(*args, **kwargs):
        raise RuntimeError("database gone")

    monkeypatch.setattr(uat_checks, "record_skusac", broken)
    results = _results(wired.db, _run(wired, "result"))
    assert {(r.outcome, r.ticket_error) for r in results.values()} == {(BROKEN, runner.TICKET_FAILED)}
    assert results[DETAIL].screenshot == PNG


def test_the_tickets_text_is_a_persons_with_what_skusac_saw() -> None:
    section = uat_guide.Section(
        title="Zdravie", steps=["Otvor stránku.", "Klikni Uložiť."], expected=["Uloží sa.", "Ukáže sa „ok“."]
    )
    result = SkusacResult(said="Uložiť nič nespravilo.", quote="Chyba 500", url="https://uat-x.icc.sk/a")
    title, text = runner.ticket_text("SKIT o.z.", "1.2.0", section, result)
    assert title == "Nefunguje v UAT: Zdravie"
    assert text.splitlines() == [
        "V UAT u zákazníka SKIT o.z. vo verzii 1.2.0 nefunguje: Zdravie.",
        "Kroky:",
        "1. Otvor stránku.",
        "2. Klikni Uložiť.",
        "Očakávané: Uloží sa.",
        "Očakávané: Ukáže sa „ok“.",
        "Čo sa stalo: Uložiť nič nespravilo.",
        "Na obrazovke: „Chyba 500“",
        "Adresa: https://uat-x.icc.sk/a",
        "Zistil Tester UAT; snímka obrazovky je pri výsledku karty na stránke UAT v NEX Studio Visual.",
        "Oprav to tak, aby sa stalo očakávané.",
    ]
    assert len(runner.ticket_text("S", "1", uat_guide.Section(title="x" * 300), result)[0]) == 255


def test_the_uat_page_reads_skusacs_record_and_the_ticket(client, wired, plane) -> None:  # noqa: F811
    run = _run(wired, "result")
    result = _results(wired.db, run)[DETAIL]

    checks = client.get(f"/api/v1/customers/{wired.customer.id}/uat-checks", params={"version": "0.2.0"}).json()
    detail = next(c for c in checks["checks"] if c["item"] == DETAIL)
    assert (
        detail["checked_by"],
        detail["skusac_result_id"],
        detail["quote"],
        detail["has_screenshot"],
        detail["ticket"],
        detail["ticket_error"],
    ) == ("Tester UAT", str(result.id), "Chyba 500", True, result.ticket, None)
    assert result.ticket.startswith("DEV-")
    body = client.get(f"/api/v1/customers/{wired.customer.id}/skusac", params={"version": "0.2.0"}).json()
    shown = next(r for r in body["results"] if r["item"] == DETAIL)
    assert (shown["ticket"], shown["ticket_error"]) == (result.ticket, None)
    assert uuid.UUID(detail["skusac_result_id"]) == result.id
    assert FakeBrowser.made, "the cards were tried in the fenced browser"
