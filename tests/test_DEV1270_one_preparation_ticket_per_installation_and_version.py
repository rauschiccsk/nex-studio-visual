"""DEV-1270 — one ticket „Chýba príprava v UAT“ per installation and version, listing every card that lacks its
preparation; Tester's own account is not the project's missing preparation; the per-card tickets merged.

30.12.2026 between 20:53 and 22:15 Tester UAT filed 123 tickets „Chýba príprava v UAT“, one per card (DEV-1139 to
DEV-1266) — 83 in Orthodox Register, where Tester's accounts waited for the approval of the eparchy's management and it
recorded every card as missing data. The Director: „Súhlasím“ — one run files at most one summary ticket, the 123 are
replaced by summary tickets.
"""

from __future__ import annotations

import asyncio
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import func, select

from backend.api.routes import skusac as skusac_routes
from backend.db.models.foundation import User
from backend.db.models.projects import Project
from backend.db.models.skusac import HUMAN, REASON_ACCOUNT, REASON_DATA, TESTED, SkusacResult, SkusacRun
from backend.db.models.uat_check import TICKET_PREPARATION, UatTicket
from backend.db.models.version_tickets import VersionTicket
from backend.scripts import merge_preparation_tickets
from backend.services import plane_gateway, prepared_tickets, uat_guide, uat_preparation_merge, uat_tickets
from backend.services.plane_gateway import PlaneGateway, PlaneThrottled
from backend.services.skusac import runner
from backend.services.skusac.tools import REASON_SAID
from backend.tests.fake_plane import FakePlane, gateway_for
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_DEV980_skusac_tries_the_cards import _call, _card
from tests.test_DEV995_the_version_on_uat_and_the_cards_carried_into_it import DETAIL, EXPORT, ISDOC
from tests.test_DEV1119_the_uat_ticket_names_the_version_tried import world  # noqa: F401 — used by name

CHARTER = Path(__file__).resolve().parents[1] / "templates" / "skusac-charter.md"
NO_INVOICE = "V UAT nie je faktúra so skončeným obdobím DPH a obrazovky ju nevytvoria."
NO_ISDOC = "V skúšobnej sade chýba súbor ISDOC s objednávkovým kódom."
NO_DETAIL = "V UAT nie je faktúra s PDF prílohou."
WAITS = "Konto správcu má stav ‚čaká na schválenie vedením eparchie‘ — vidím len prehľad."


def _run(db, customer, version, owner_id) -> SkusacRun:
    run = SkusacRun(
        customer_id=customer.id, version_id=version.id, status="running", cards=[], steps=[], started_by=owner_id
    )
    db.add(run)
    db.flush()
    return run


def _result(db, run, item: str, outcome: str = HUMAN, reason: str | None = REASON_DATA, said: str = NO_INVOICE):
    row = SkusacResult(run_id=run.id, item=item, outcome=outcome, said=said, reason=reason)
    db.add(row)
    db.flush()
    return row


def _section(item: str) -> uat_guide.Section:
    return uat_guide.Section(title=item, steps=["Otvor obrazovku."])


def _lacking(db, run, item: str, origin, said: str = NO_INVOICE) -> SkusacResult:
    row = _result(db, run, item, said=said)
    runner._into_uat(db, run.id, row, _section(item), origin.id)
    return row


def _green(db, customer, version, item: str, origin, owner_id) -> None:
    run = _run(db, customer, version, owner_id)
    row = _result(db, run, item, outcome=TESTED, reason=None, said="Prešlo.")
    runner._into_uat(db, run.id, row, _section(item), origin.id)


def _issues(fake: FakePlane) -> list[dict]:
    return sorted(fake.issues.values(), key=lambda i: i["sequence_id"])


def _one(fake: FakePlane) -> dict:
    issues = _issues(fake)
    assert len(issues) == 1, f"one ticket for the installation and version, not {len(issues)}"
    return issues[0]


def _identifier(issue: dict) -> str:
    return f"DEV-{issue['sequence_id']}"


def _comments(fake: FakePlane, issue: dict) -> list[str]:
    return [c["comment_html"] for c in fake.comments.get(issue["id"], [])]


# --- one ticket per installation and version --------------------------------------------------------------------------


def test_two_cards_without_their_preparation_in_one_run_file_one_ticket_that_lists_both(world) -> None:  # noqa: F811
    db, customer, v020, v030, run, fake = world

    first = _lacking(db, run, EXPORT, v030)
    second = _lacking(db, run, ISDOC, v020, said=NO_ISDOC)  # carried from the guide of 0.2.0, tried in 0.3.0

    issue = _one(fake)
    assert issue["name"] == "Chýba príprava v UAT — MÁGERSTAV, verzia 0.3.0"
    text = issue["description_html"]
    assert f"1. Karta „{EXPORT}“<br>Návod: {uat_guide.relative_path('0.3.0')}<br>Čo chýba: {NO_INVOICE}" in text
    assert (
        f"2. Karta „{ISDOC}“<br>Návod: {uat_guide.relative_path('0.2.0')} (karta zo sprievodcu verzie 0.2.0)<br>"
        f"Čo chýba: {NO_ISDOC}"
    ) in text
    assert first.ticket == second.ticket == _identifier(issue)
    assert first.ticket_error is None and second.ticket_error is None
    rows = db.execute(select(UatTicket.item, UatTicket.version_id, UatTicket.tried_version_id)).all()
    assert sorted(map(tuple, rows)) == sorted([(EXPORT, v030.id, v030.id), (ISDOC, v020.id, v030.id)])
    today = datetime.now(timezone.utc).strftime("%d.%m.%Y")
    for item, version in ((EXPORT, v030), (ISDOC, v020)):
        history = runner.history_text(db, customer.id, version.id, item, run.id)
        assert f"- Tiket „Chýba príprava v UAT“ {_identifier(issue)} z {today}: príprava chýba dodnes" in history


def test_a_card_of_a_later_run_joins_the_open_ticket(world) -> None:  # noqa: F811
    db, customer, _v020, v030, run, fake = world
    first = _lacking(db, run, EXPORT, v030)
    later = _run(db, customer, v030, run.started_by)

    joined = _lacking(db, later, DETAIL, v030, said=NO_DETAIL)

    issue = _one(fake)
    assert joined.ticket == first.ticket == _identifier(issue), "no new ticket while one is open"
    text = issue["description_html"]
    assert f"1. Karta „{EXPORT}“" in text and f"Čo chýba: {NO_INVOICE}" in text
    assert f"2. Karta „{DETAIL}“" in text and f"Čo chýba: {NO_DETAIL}" in text
    assert text.startswith("<p>Robí: Zoltán</p>"), "who works on it stays"
    assert "Založil: Zoltán Rausch cez NEX Studio Visual (zo skúšky na UAT)" in text


def test_a_card_listed_already_is_not_listed_twice(world) -> None:  # noqa: F811
    db, customer, _v020, v030, run, fake = world
    first = _lacking(db, run, EXPORT, v030)
    writes = [r for r in fake.requests if r.method != "GET"]

    again = _lacking(db, _run(db, customer, v030, run.started_by), EXPORT, v030)

    assert again.ticket == first.ticket
    assert [r for r in fake.requests if r.method != "GET"] == writes, "Plane is not written to again"
    assert db.scalar(select(func.count()).select_from(UatTicket)) == 1


def test_a_ticket_put_into_a_version_takes_no_more_cards(world) -> None:  # noqa: F811
    db, customer, _v020, v030, run, fake = world
    first = _lacking(db, run, EXPORT, v030)
    issue = _one(fake)
    db.add(
        VersionTicket(
            version_id=v030.id, plane_issue_id=issue["id"], plane_identifier=first.ticket, title=issue["name"], text=""
        )
    )
    db.flush()

    later = _lacking(db, _run(db, customer, v030, run.started_by), DETAIL, v030, said=NO_DETAIL)

    assert len(fake.issues) == 2 and later.ticket != first.ticket, "its brief was taken — a new ticket lists the card"
    assert DETAIL not in issue["description_html"]


def test_a_ticket_closed_in_plane_by_a_person_takes_no_more_cards(world) -> None:  # noqa: F811
    db, customer, _v020, v030, run, fake = world
    first = _lacking(db, run, EXPORT, v030)
    issue = _one(fake)
    issue["state"] = "s-done"

    later = _lacking(db, _run(db, customer, v030, run.started_by), DETAIL, v030, said=NO_DETAIL)

    assert later.ticket != first.ticket and len(fake.issues) == 2
    assert DETAIL not in issue["description_html"]


def test_a_card_plane_did_not_take_into_the_ticket_says_why_and_is_tried_again(world) -> None:  # noqa: F811
    db, customer, _v020, v030, run, fake = world
    _lacking(db, run, EXPORT, v030)
    fake.fail_writes = 503

    refused = _lacking(db, _run(db, customer, v030, run.started_by), DETAIL, v030, said=NO_DETAIL)

    assert refused.ticket is None
    assert refused.ticket_error.startswith(f"Kartu sa nepodarilo pridať do tiketu {_identifier(_issues(fake)[0])}: ")
    assert DETAIL not in {row.item for row in db.execute(select(UatTicket)).scalars()}, "the next run tries again"
    fake.fail_writes = None
    again = _lacking(db, _run(db, customer, v030, run.started_by), DETAIL, v030, said=NO_DETAIL)
    assert again.ticket == _identifier(_issues(fake)[0]) and len(fake.issues) == 1


def test_the_ticket_closes_only_once_every_one_of_its_cards_is_green(world) -> None:  # noqa: F811
    db, customer, _v020, v030, run, fake = world
    _lacking(db, run, EXPORT, v030)
    _lacking(db, run, DETAIL, v030, said=NO_DETAIL)
    issue = _one(fake)

    _green(db, customer, v030, EXPORT, v030, run.started_by)
    assert asyncio.run(uat_tickets.follow_once(db)) == []

    assert issue["state"] == "s-todo", "a card still lacks its preparation — the ticket stays open"
    assert _comments(fake, issue) == []
    text = issue["description_html"]
    assert f"1. Karta „{EXPORT}“ — hotové, v UAT prešla." in text
    assert f"Čo chýba: {NO_INVOICE}" not in text, "a done card says no more what it lacked"
    assert f"2. Karta „{DETAIL}“<br>" in text and f"Čo chýba: {NO_DETAIL}" in text
    today = datetime.now(timezone.utc).strftime("%d.%m.%Y")
    history = runner.history_text(db, customer.id, v030.id, EXPORT, run.id)
    assert f"- Tiket „Chýba príprava v UAT“ {_identifier(issue)} z {today}: karta prešla {today}" in history

    _green(db, customer, v030, DETAIL, v030, run.started_by)
    assert asyncio.run(uat_tickets.follow_once(db)) == []

    assert issue["state"] == "s-cancelled"
    [comment] = _comments(fake, issue)
    assert f"karta „{DETAIL}“ prešla — označil ju Tester UAT" in comment
    assert "Zelené sú všetky karty tiketu, príprava už nechýba, tiket je preto uzavretý." in comment
    assert db.scalar(select(func.count()).where(UatTicket.followed_at.is_(None))) == 0


def test_a_card_green_before_it_is_marked_done_when_the_ticket_is_told_anew(world) -> None:  # noqa: F811
    db, customer, _v020, v030, run, fake = world
    _lacking(db, run, EXPORT, v030)
    _green(db, customer, v030, EXPORT, v030, run.started_by)

    _lacking(db, _run(db, customer, v030, run.started_by), DETAIL, v030, said=NO_DETAIL)

    issue = _one(fake)
    assert f"1. Karta „{EXPORT}“ — hotové, v UAT prešla." in issue["description_html"]


def test_a_broken_card_still_files_its_own_ticket_each(world) -> None:  # noqa: F811
    db, _customer, _v020, v030, run, fake = world
    for item in (EXPORT, DETAIL):
        row = _result(db, run, item, outcome="broken", reason=None, said="Spadlo.")
        runner._into_uat(db, run.id, row, _section(item), v030.id)

    assert [i["name"] for i in _issues(fake)] == [f"Nefunguje v UAT: {EXPORT}", f"Nefunguje v UAT: {DETAIL}"]


# --- Tester's own account -------------------------------------------------------------------------------------------


def test_testers_own_account_is_missing_preparation_and_the_card_says_that_reason(world) -> None:  # noqa: F811
    """DEV-1331 — by the plan the Director approved („schvaľujem celý balík“, 01.01.2027) the account the card needs
    is the test set's to prepare: the card joins the one ticket „Chýba príprava v UAT“, with what its account lacks."""
    db, _customer, _v020, v030, run, fake = world
    row = _result(db, run, EXPORT, reason=REASON_ACCOUNT, said=WAITS)

    runner._into_uat(db, run.id, row, _section(EXPORT), v030.id)

    [issue] = _issues(fake)
    assert row.ticket == f"DEV-{issue['sequence_id']}" and row.ticket_error is None
    assert f"Čo chýba: {WAITS}" in issue["description_html"]
    assert db.scalar(select(func.count()).select_from(UatTicket)) == 1
    [read] = skusac_routes.run_read(db, run).results
    assert read.reason_said == REASON_SAID[REASON_ACCOUNT] == "konto Testera nemá prístup"


def test_the_agent_can_say_its_own_account_is_the_reason_and_is_told_when() -> None:
    card, _browser, by_name = _card()
    tool = by_name["record_result"]

    _call(tool, result="pre_cloveka", said=WAITS, reason="konto")

    assert (card.result.outcome, card.result.reason) == (HUMAN, REASON_ACCOUNT)
    assert "konto = tvoje konto kartu neurobí" in tool.description
    charter = CHARTER.read_text(encoding="utf-8")
    assert "`konto` — tvoje vlastné konto kartu neurobí: v aplikácii čaká na schválenie" in charter
    assert "Pri `udaje`, `stav` a `konto` založí NEX Studio Visual tiket „Chýba príprava v UAT“" in charter


# --- the merge of the per-card tickets ------------------------------------------------------------------------------


class FlakyPlane(FakePlane):
    """Plane that takes *writes* writes, then answers 429 to every other — a burst it no longer takes."""

    def __init__(self, writes: int | None = None) -> None:
        super().__init__()
        self.writes_left = writes

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.method != "GET" and self.writes_left is not None:
            if self.writes_left <= 0:
                self.requests.append(request)
                return self._throttled()  # DEV-1384: with Plane's Retry-After — the fake is calm again at once
            self.writes_left -= 1
        return super().handler(request)


@pytest.fixture
def per_card(world, monkeypatch):  # noqa: F811
    """Four tickets filed per card before DEV-1270: three found by a run of 0.3.0 (one carried from 0.2.0), one by a run
    of 0.2.0 — and one more put into a version, which stays."""
    db, customer, v020, v030, run, _fake = world
    fake = FlakyPlane()
    monkeypatch.setattr(uat_preparation_merge.plane_tickets, "gateway", lambda: gateway_for(fake))
    monkeypatch.setattr(merge_preparation_tickets, "SessionLocal", lambda: nullcontext(db))
    owner = db.get(User, run.started_by)
    project_row = db.get(Project, customer.project_id)
    fake.modules += [{"id": "m1", "name": project_row.name}]
    run020 = _run(db, customer, v020, owner.id)
    filed = {}
    for n, (item, origin, tried_run, said) in enumerate(
        (
            (EXPORT, v030, run, NO_INVOICE),
            (ISDOC, v020, run, NO_ISDOC),
            (DETAIL, v030, run, NO_DETAIL),
            ("Uzávierka DPH", v020, run020, "V UAT nie je skončené obdobie DPH."),
            ("Import výpisu", v030, run, "V skúšobnej sade chýba výpis z banky."),
        )
    ):
        ref = prepared_tickets.file(
            db,
            gateway_for(fake),
            owner,
            project_row,
            title=f"Chýba príprava v UAT: {item}",
            description=f"V UAT u zákazníka MÁGERSTAV Tester UAT kartu „{item}“ nevyskúšal.",
            work_kind="fix",
            source="uat",
        )
        db.add(
            UatTicket(
                customer_id=customer.id,
                version_id=origin.id,
                item=item,
                plane_issue_id=ref.id,
                plane_identifier=ref.identifier,
                filed_by=owner.id,
                kind=TICKET_PREPARATION,
                # Filed one by one, as Tester did — each in its own moment.
                created_at=datetime(2026, 12, 30, 20, 53, tzinfo=timezone.utc) + timedelta(minutes=n),
            )
        )
        result = _result(db, tried_run, item, said=said)
        result.ticket = ref.identifier
        filed[item] = ref
    db.add(
        VersionTicket(
            version_id=v030.id,
            plane_issue_id=filed["Import výpisu"].id,
            plane_identifier=filed["Import výpisu"].identifier,
            title="Chýba príprava v UAT: Import výpisu",
            text="",
        )
    )
    db.flush()
    fake.requests.clear()
    return db, customer, v020, v030, fake, filed


def _rows(db) -> list[tuple]:
    return sorted(
        tuple(r)
        for r in db.execute(
            select(UatTicket.item, UatTicket.plane_identifier, UatTicket.tried_version_id, UatTicket.followed_at)
        ).all()
    )


def test_the_dry_run_says_the_groups_and_writes_nothing(per_card, capsys) -> None:
    db, _customer, _v020, _v030, fake, filed = per_card
    before = _rows(db)

    assert merge_preparation_tickets.main([], plane_factory=lambda: gateway_for(fake)) == 0

    out = capsys.readouterr().out
    assert (
        f"MÁGERSTAV · Faktúry 0.3.0: 3 kariet — založí súhrnný tiket v mene Zoltán Rausch\n"
        f"  zavrie ako Cancelled s komentárom: {filed[EXPORT].identifier}, {filed[ISDOC].identifier}, "
        f"{filed[DETAIL].identifier}" in out
    )
    assert "MÁGERSTAV · Faktúry 0.2.0: 1 kariet — založí súhrnný tiket v mene Zoltán Rausch" in out
    assert f"Zaradené vo verzii, ostávajú tak: {filed['Import výpisu'].identifier}" in out
    assert "Nanečisto: 2 skupín, 4 tiketov na zlúčenie. Zapíše --apply." in out
    assert fake.requests == [], "the dry run does not ask Plane"
    assert _rows(db) == before


def test_the_apply_files_one_summary_per_group_and_closes_the_per_card_tickets(per_card, capsys) -> None:
    db, customer, v020, v030, fake, filed = per_card

    assert merge_preparation_tickets.main(["--apply"], plane_factory=lambda: gateway_for(fake)) == 0

    summaries = [i for i in _issues(fake) if i["name"].startswith("Chýba príprava v UAT — ")]
    assert [i["name"] for i in summaries] == [
        "Chýba príprava v UAT — MÁGERSTAV, verzia 0.3.0",
        "Chýba príprava v UAT — MÁGERSTAV, verzia 0.2.0",
    ]
    s030, s020 = summaries
    text = s030["description_html"]
    assert f"1. Karta „{EXPORT}“<br>Návod: {uat_guide.relative_path('0.3.0')}<br>Čo chýba: {NO_INVOICE}" in text
    assert f"2. Karta „{ISDOC}“<br>Návod: {uat_guide.relative_path('0.2.0')} (karta zo sprievodcu verzie 0.2.0)" in text
    assert f"3. Karta „{DETAIL}“" in text and f"Čo chýba: {NO_DETAIL}" in text
    assert "Založil: Zoltán Rausch cez NEX Studio Visual (zo skúšky na UAT)" in text, "in the name of the same person"
    assert "1. Karta „Uzávierka DPH“" in s020["description_html"]
    for item, summary in ((EXPORT, s030), (ISDOC, s030), (DETAIL, s030), ("Uzávierka DPH", s020)):
        old = fake.issues[filed[item].id]
        assert old["state"] == "s-cancelled", item
        merged = f"Zlúčené do súhrnného tiketu {_identifier(summary)} — jeden tiket za inštaláciu a verziu (DEV-1270)."
        assert _comments(fake, old) == [f"<p>{merged}</p>"]
    kept = fake.issues[filed["Import výpisu"].id]
    assert kept["state"] == "s-todo" and _comments(fake, kept) == [], "a ticket put into a version stays"
    assert _rows(db) == sorted(
        [
            (EXPORT, _identifier(s030), v030.id, None),
            (ISDOC, _identifier(s030), v030.id, None),
            (DETAIL, _identifier(s030), v030.id, None),
            ("Uzávierka DPH", _identifier(s020), v020.id, None),
            ("Import výpisu", filed["Import výpisu"].identifier, None, None),
        ]
    )
    named = dict(db.execute(select(SkusacResult.item, SkusacResult.ticket)).all())
    assert named[EXPORT] == named[ISDOC] == _identifier(s030), "the card's result names the summary"
    history = runner.history_text(db, customer.id, v020.id, ISDOC, uuid4())
    assert history.count("Tiket „Chýba príprava v UAT“") == 1, "the per-card ticket's row went, the summary's is there"
    out = capsys.readouterr().out
    assert f"Súhrnné tikety: {_identifier(s030)}, {_identifier(s020)}; zavretých tiketov: 4." in out


def test_a_second_apply_finds_nothing_to_merge(per_card, capsys) -> None:
    db, _customer, _v020, _v030, fake, _filed = per_card
    assert merge_preparation_tickets.main(["--apply"], plane_factory=lambda: gateway_for(fake)) == 0
    issues, rows = len(fake.issues), _rows(db)
    writes = [r for r in fake.requests if r.method != "GET"]
    capsys.readouterr()

    assert merge_preparation_tickets.main(["--apply"], plane_factory=lambda: gateway_for(fake)) == 0

    assert len(fake.issues) == issues and _rows(db) == rows
    assert [r for r in fake.requests if r.method != "GET"] == writes
    assert "Súhrnné tikety: žiadne; zavretých tiketov: 0." in capsys.readouterr().out


def test_a_plane_error_stops_the_merge_and_a_second_run_goes_on_from_there(per_card, capsys) -> None:
    db, _customer, _v020, _v030, fake, filed = per_card
    # The summary of 0.3.0 (its ticket, its module) and the first per-card ticket closed (a comment, a move) — then 429.
    fake.writes_left = 4

    assert merge_preparation_tickets.main(["--apply"], plane_factory=lambda: gateway_for(fake)) == 1

    out = capsys.readouterr().out
    [summary] = [i for i in _issues(fake) if i["name"].startswith("Chýba príprava v UAT — ")]
    assert f"Súhrnné tikety: {_identifier(summary)}; zavretých tiketov: 1." in out
    assert f"Zastavené pri chybe Plane — tiket {filed[ISDOC].identifier} sa nezavrel: " in out
    assert fake.issues[filed[EXPORT].id]["state"] == "s-cancelled"
    for item in (ISDOC, DETAIL, "Uzávierka DPH"):
        assert fake.issues[filed[item].id]["state"] == "s-todo", item
    rows = db.execute(select(UatTicket.item, UatTicket.plane_identifier)).all()
    olds = {item for item, identifier in rows if identifier == filed[item].identifier}
    assert olds == {ISDOC, DETAIL, "Uzávierka DPH", "Import výpisu"}, "what was not closed keeps its row"

    fake.writes_left = None
    assert merge_preparation_tickets.main(["--apply"], plane_factory=lambda: gateway_for(fake)) == 0

    summaries = [i for i in _issues(fake) if i["name"].startswith("Chýba príprava v UAT — ")]
    assert len(summaries) == 2, "the summary filed already is joined, not filed again"
    for item in (ISDOC, DETAIL, "Uzávierka DPH"):
        assert fake.issues[filed[item].id]["state"] == "s-cancelled", item
    assert "zavretých tiketov: 3." in capsys.readouterr().out


def test_the_merge_fills_only_the_background_share_of_the_keys_window(monkeypatch) -> None:
    """DEV-1384 (in place of DEV-1270's 1.2 s between two requests): the merge sends some hundred requests in a row — it
    fills at most the background's share of the window Plane keeps for the key, so a person's request still finds
    room; a request whose room comes later than it may wait is not sent."""
    fake = FakePlane()
    fake.limit = 4
    now = [100.0]
    fake.clock = lambda: now[0]
    monkeypatch.setattr(plane_gateway.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(uat_preparation_merge.settings, "plane_background_share", 0.5)
    client = httpx.Client(transport=httpx.MockTransport(fake.handler))
    plane = uat_preparation_merge.gateway(
        base_url="http://plane.test", token="k", workspace="icc", project_identifier="DEV", client=client
    )

    plane.project()  # Plane: 3 of 4 left — the merge's share is 2
    plane.states()
    with pytest.raises(PlaneThrottled):
        plane.labels()

    assert len(fake.requests) == 2, "the third would fill the window a person's request needs"
    assert isinstance(plane, PlaneGateway)
