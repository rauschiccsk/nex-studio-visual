"""DEV-1129 — a card Tester UAT could not try says the kind of its reason, and missing test data or a missing file file
the ticket „Chýba príprava v UAT“ in the project's Plane, so the preparation gets into the project's fast fix.

30.12.2026 Tester left 60 cards „Pre človeka“ (and ~20 more in later runs), most for what UAT lacked: data no screen
makes, a file the card does not name, a connection. A broken card files „Nefunguje v UAT“ (DEV-981); these kept their
reason in the result's text only. Director: „Poďme analyzovať čo máme a ideme implementovať pretože čas ide a my nejako
stojíme na mieste.“ The ticket goes in the name of the Manažér who started the run, once while it is open, and closes
by itself once the card is green (DEV-624); any other kind of reason files nothing. DEV-1270 — the ticket is one per
installation and version and lists its cards (``test_DEV1270_one_preparation_ticket_per_installation_and_version.py``).
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from backend.api.routes import skusac as skusac_routes
from backend.db.models.skusac import (
    BROKEN,
    HUMAN,
    PREPARATION_REASONS,
    REASON_COCKPIT,
    REASON_DATA,
    REASON_OTHER,
    REASON_TIME,
    REASONS,
    RUNNER_REASONS,
    TESTED,
    UNFINISHED,
    SkusacResult,
    SkusacRun,
)
from backend.db.models.uat_check import POSTPONED, TICKET_BROKEN, TICKET_PREPARATION, UatTicket
from backend.services import uat_checks, uat_guide, uat_tickets
from backend.services.poradca.mcp_server import ToolError
from backend.services.skusac import accounts, data_program, runner
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_DEV980_skusac_tries_the_cards import _call, _card, _drive, wired  # noqa: F401 — used by name
from tests.test_DEV981_skusac_results_in_uat_checks import WORK_KIND_BUG, _label_names, plane  # noqa: F401
from tests.test_DEV995_the_version_on_uat_and_the_cards_carried_into_it import EXPORT, ISDOC
from tests.test_DEV1075_test_data_no_screen_can_make import CARD as PROGRAM_CARD
from tests.test_DEV1075_test_data_no_screen_can_make import PROGRAM, staged  # noqa: F401 — used by name
from tests.test_DEV1119_the_uat_ticket_names_the_version_tried import world  # noqa: F401 — used by name

MISSING = "V UAT nie je faktúra so skončeným obdobím DPH a obrazovky ju nevytvoria."
SECTION = uat_guide.Section(
    title=EXPORT,
    data="faktúra so skončeným obdobím DPH",
    preparation=["Na obrazovke „Faktúry“ nájdi skúšobnú faktúru."],
    files=["skuska/01-faktura.xml"],
    steps=["Klikni Export."],
)


def _run(db, customer, version, owner_id) -> SkusacRun:
    run = SkusacRun(
        customer_id=customer.id, version_id=version.id, status="running", cards=[], steps=[], started_by=owner_id
    )
    db.add(run)
    db.flush()
    return run


def _result(db, run, item: str, outcome: str, reason: str | None = None, said: str = MISSING) -> SkusacResult:
    row = SkusacResult(run_id=run.id, item=item, outcome=outcome, said=said, reason=reason)
    db.add(row)
    db.flush()
    return row


def _issues(fake) -> list[dict]:
    return sorted(fake.issues.values(), key=lambda i: i["sequence_id"])


def _one(fake) -> dict:
    issues = _issues(fake)
    assert len(issues) == 1, f"one ticket is filed, not {len(issues)}"
    return issues[0]


def issue_identifier(fake, issue: dict) -> str:
    return f"DEV-{issue['sequence_id']}"


def _links(db) -> list[tuple]:
    return [
        tuple(r)
        for r in db.execute(
            select(UatTicket.item, UatTicket.kind, UatTicket.version_id).order_by(UatTicket.created_at)
        ).all()
    ]


# --- the ticket -------------------------------------------------------------------------------------------------------


def test_a_card_for_a_person_without_its_data_files_one_ticket_saying_what_to_prepare(world) -> None:  # noqa: F811
    db, _customer, _v020, v030, run, fake = world
    row = _result(db, run, EXPORT, HUMAN, REASON_DATA)

    runner._into_uat(db, run.id, row, SECTION, v030.id)

    issue = _one(fake)
    # DEV-1270 — the ticket is the installation's and version's, the card is listed in it.
    assert issue["name"] == "Chýba príprava v UAT — MÁGERSTAV, verzia 0.3.0"
    assert WORK_KIND_BUG in _label_names(fake, issue), "a card of the delivered guide that cannot be tried is a fix"
    text = issue["description_html"]
    for line in (
        # DEV-1331 — a state UAT cannot make and Tester's own account are missing preparation too.
        "V UAT u zákazníka MÁGERSTAV vo verzii 0.3.0 Tester UAT nevyskúšal tieto karty — chýba im príprava: údaje či "
        "súbor, stav, ktorý UAT nevie navodiť, alebo konto Testera.",
        f"1. Karta „{EXPORT}“<br>Návod: {uat_guide.relative_path('0.3.0')}<br>Čo chýba: {MISSING}",
        "Testovacie údaje karty: faktúra so skončeným obdobím DPH",
        "Príprava: Na obrazovke „Faktúry“ nájdi skúšobnú faktúru.",
        "Súbor: skuska/01-faktura.xml",
        "„Príprava údajov: skuska/&lt;meno&gt;.py“",
        "„Súbor: skuska/&lt;meno súboru&gt;“",
        "keď budú zelené všetky karty, tiket sa uzavrie sám.",
        "Zoltán Rausch cez NEX Studio Visual (zo skúšky na UAT)",
    ):
        assert line in text, line
    assert "karta zo sprievodcu" not in text, "the card is the version's own"
    assert row.ticket == issue_identifier(fake, issue) and row.ticket_error is None
    assert _links(db) == [(EXPORT, TICKET_PREPARATION, v030.id)]


def test_a_carried_cards_ticket_names_the_version_tried_and_the_guide_the_card_is_in(world) -> None:  # noqa: F811
    db, _customer, v020, _v030, run, fake = world
    row = _result(db, run, ISDOC, HUMAN, REASON_DATA)
    section = uat_guide.Section(title=ISDOC, programs=["skuska/kod.py"], steps=["Otvor položku."])

    runner._into_uat(db, run.id, row, section, v020.id)

    text = _one(fake)["description_html"]
    assert "vo verzii 0.3.0 Tester UAT nevyskúšal tieto karty" in text
    assert f"Návod: {uat_guide.relative_path('0.2.0')} (karta zo sprievodcu verzie 0.2.0)" in text
    assert "Príprava údajov: skuska/kod.py" in text
    assert "Program, ktorý karta už menuje, treba doplniť alebo opraviť, aby pripravil, čo chýba." in text
    assert _links(db) == [(ISDOC, TICKET_PREPARATION, v020.id)], "recorded at the version the card comes from"


def test_no_other_kind_of_reason_and_no_other_outcome_files_a_preparation_ticket(world) -> None:  # noqa: F811
    db, customer, _v020, v030, _run_row, fake = world
    owner_id = _run_row.started_by
    # DEV-1331 — a state UAT cannot make and Tester's own account are missing preparation as the data are.
    others = [(HUMAN, reason) for reason in REASONS if reason not in PREPARATION_REASONS]
    others += [(UNFINISHED, None), (UNFINISHED, REASON_TIME), (TESTED, None)]
    for outcome, reason in others:
        run = _run(db, customer, v030, owner_id)
        row = _result(db, run, EXPORT, outcome, reason, said="Karta platí až od 1. 1. 2027.")
        runner._into_uat(db, run.id, row, SECTION, v030.id)
        assert row.ticket is None and row.ticket_error is None, (outcome, reason)

    assert fake.issues == {} and _links(db) == []


def test_an_open_preparation_ticket_is_not_filed_again(world) -> None:  # noqa: F811
    db, customer, _v020, v030, run, fake = world
    first = _result(db, run, EXPORT, HUMAN, REASON_DATA)
    runner._into_uat(db, run.id, first, SECTION, v030.id)
    again_run = _run(db, customer, v030, run.started_by)
    again = _result(db, again_run, EXPORT, HUMAN, REASON_DATA)

    runner._into_uat(db, again_run.id, again, SECTION, v030.id)

    assert len(fake.issues) == 1, "no second ticket while one is open"
    assert again.ticket == first.ticket


def test_a_broken_ticket_and_a_preparation_ticket_of_a_card_are_kept_apart(world) -> None:  # noqa: F811
    db, customer, _v020, v030, run, fake = world
    broken = _result(db, run, EXPORT, BROKEN, said="Export spadol.")
    runner._into_uat(db, run.id, broken, SECTION, v030.id)
    human_run = _run(db, customer, v030, run.started_by)
    human = _result(db, human_run, EXPORT, HUMAN, REASON_DATA)
    runner._into_uat(db, human_run.id, human, SECTION, v030.id)
    broken_run = _run(db, customer, v030, run.started_by)
    broken_again = _result(db, broken_run, EXPORT, BROKEN, said="Export spadol znova.")

    runner._into_uat(db, broken_run.id, broken_again, SECTION, v030.id)

    assert [i["name"] for i in _issues(fake)] == [
        f"Nefunguje v UAT: {EXPORT}",
        "Chýba príprava v UAT — MÁGERSTAV, verzia 0.3.0",
    ]
    assert human.ticket != broken.ticket, "an open broken ticket does not stand for the missing preparation"
    assert broken_again.ticket == broken.ticket, "an open preparation ticket does not stand for the broken card"
    assert [kind for _item, kind, _v in _links(db)] == [TICKET_BROKEN, TICKET_PREPARATION]


def test_a_preparation_ticket_closes_by_itself_once_the_card_is_green(world) -> None:  # noqa: F811
    db, customer, _v020, v030, run, fake = world
    human = _result(db, run, EXPORT, HUMAN, REASON_DATA)
    runner._into_uat(db, run.id, human, SECTION, v030.id)
    green_run = _run(db, customer, v030, run.started_by)
    green = _result(db, green_run, EXPORT, TESTED, said="Export prešiel.")
    runner._into_uat(db, green_run.id, green, SECTION, v030.id)

    assert asyncio.run(uat_tickets.follow_once(db)) == []

    issue = _one(fake)
    [comment] = [c["comment_html"] for c in fake.comments.get(issue["id"], [])]
    assert f"karta „{EXPORT}“ prešla — označil ju Tester UAT " in comment
    assert "Zelené sú všetky karty tiketu, príprava už nechýba, tiket je preto uzavretý." in comment
    assert issue["state"] == "s-cancelled"


@pytest.mark.parametrize("status", [TESTED, POSTPONED])
def test_a_card_green_or_postponed_already_files_no_preparation_ticket(world, status) -> None:  # noqa: F811
    db, customer, _v020, v030, run, fake = world
    uat_checks.record(db, customer.id, v030, [EXPORT], EXPORT, status, "Až po uzávierke.", run.started_by)
    row = _result(db, run, EXPORT, HUMAN, REASON_DATA)

    runner._into_uat(db, run.id, row, SECTION, v030.id)

    assert fake.issues == {} and row.ticket is None


def test_without_the_manazer_who_started_the_run_no_ticket_and_why(world) -> None:  # noqa: F811
    db, _customer, _v020, v030, run, fake = world
    run.started_by = None
    row = _result(db, run, EXPORT, HUMAN, REASON_DATA)

    runner._into_uat(db, run.id, row, SECTION, v030.id)

    assert fake.issues == {} and row.ticket_error == runner.NO_MANAZER


# --- the verdict ------------------------------------------------------------------------------------------------------


def test_a_card_for_a_person_says_the_kind_of_its_reason_and_every_kind_can_be_said() -> None:
    _card_session, _browser, by_name = _card()
    with pytest.raises(ToolError, match="reason"):
        _call(by_name["record_result"], result="pre_cloveka", said="Treba telefón.")
    with pytest.raises(ToolError, match="reason"):
        _call(by_name["record_result"], result="pre_cloveka", said="Treba telefón.", reason="telefon")

    words = by_name["record_result"].input_schema["properties"].get("reason", {}).get("enum", [])
    said = set()
    for word in words:
        card, _browser, tools_ = _card()
        _call(tools_["record_result"], result="pre_cloveka", said="Prečo.", reason=word)
        assert card.result.outcome == HUMAN
        said.add(getattr(card.result, "reason", None))
    # DEV-1331 — every kind but the runner's own and the old „other“, which the agent no longer gives.
    assert said == set(REASONS) - set(RUNNER_REASONS) - {REASON_OTHER}, "every kind can be said, and each is recorded"


def test_a_tried_card_carries_no_reason() -> None:
    card, _browser, by_name = _card()
    _call(by_name["record_result"], result="vyskusane", said="Funguje.", quote="Uložené", reason="udaje")
    assert card.result.reason is None


def test_the_manazer_reads_the_kind_of_reason_beside_the_result(world) -> None:  # noqa: F811
    db, _customer, _v020, _v030, run, _fake = world
    _result(db, run, EXPORT, HUMAN, REASON_DATA)
    _result(db, run, ISDOC, TESTED, said="Funguje.")

    read = {r.item: r for r in skusac_routes.run_read(db, run).results}

    assert getattr(read[EXPORT], "reason_said", None) == "chýbajú údaje či súbor"
    assert getattr(read[ISDOC], "reason_said", None) is None


def test_a_cards_history_names_its_preparation_ticket(world) -> None:  # noqa: F811
    db, customer, _v020, v030, run, _fake = world
    row = _result(db, run, EXPORT, HUMAN, REASON_DATA)
    runner._into_uat(db, run.id, row, SECTION, v030.id)

    text = runner.history_text(db, customer.id, v030.id, EXPORT, run.id)

    today = datetime.now(timezone.utc).strftime("%d.%m.%Y")
    assert f"- Tiket „Chýba príprava v UAT“ {row.ticket} z {today}: príprava chýba dodnes" in text


# --- the data program -------------------------------------------------------------------------------------------------


def test_a_data_program_that_failed_files_the_preparation_ticket(wired, staged, plane, monkeypatch) -> None:  # noqa: F811
    def run_app_program(container, files, program, payload, timeout):
        raise accounts.AccountsUnavailable(f"program v kontajneri {container} skončil chybou: KeyError: 'vat_periods'")

    monkeypatch.setattr(accounts, "run_app_program", run_app_program)
    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)

    _drive(run.id)

    [result] = wired.db.query(SkusacResult).filter(SkusacResult.run_id == run.id).all()
    assert (result.outcome, result.reason) == (HUMAN, REASON_DATA)
    issue = _one(plane)
    assert issue["name"] == "Chýba príprava v UAT — MÁGERSTAV, verzia 0.2.0"
    assert f"1. Karta „{PROGRAM_CARD}“" in issue["description_html"]
    assert f"Príprava údajov: {PROGRAM}" in issue["description_html"]
    assert result.ticket == f"DEV-{issue['sequence_id']}"


def test_a_data_program_without_a_backend_is_no_preparation_of_the_project(wired, staged, plane, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(accounts, "backend_container", lambda folder: None)
    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)

    _drive(run.id)

    [result] = wired.db.query(SkusacResult).filter(SkusacResult.run_id == run.id).all()
    assert (result.outcome, result.said) == (
        HUMAN,
        data_program.NOT_PREPARED.format(why=data_program.NO_CONTAINER),
    )
    # DEV-1331 — the installation's missing backend is the cockpit's fault, which installed it.
    assert result.reason == REASON_COCKPIT and plane.issues == {}
