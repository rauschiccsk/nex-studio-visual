"""DEV-1329 — the rule of the version proposal: one test per case of the ticket's point 2.

Director 01.01.2027: „Musíme otočiť pohľad. Používateľ označí čo chce urobiť a kokpit sám navrhne či to bude riadna
alebo rýchla oprava.“ The rule lives in :mod:`backend.services.version_proposal` — pure, so each case is its inputs and
the proposal. Two cases are the real ones of that day: NEX Legal Watch 0.3.0 and NEX DualBook 0.9.3. Since DEV-1367
the person marks the upgrades himself and a marked one raises the kind only when it asks the app for work of its own
(:mod:`tests.test_DEV1367_the_marked_tickets_and_upgrades_decide_the_kind`).
"""

from __future__ import annotations

from backend.services import version_proposal as rule
from backend.services.version_proposal import FAST_FIX, REGULAR, Choice, Offer, Ticket

#: NEX Legal Watch before 0.3.0 — its versions; 0.2.4 the latest finished.
LEGAL_WATCH_NUMBERS = ["0.1.0", "0.2.0", "0.2.1", "0.2.2", "0.2.3", "0.2.4"]
#: The Bug on delivered text (a leftover quotation mark in a message).
DEV_1306 = Ticket("i1306", "DEV-1306", ticket_type="Bug", work_kind="fix")
#: The ticket Tester UAT filed for the cards it could not try („Chýba príprava v UAT“).
DEV_1328 = Ticket("i1328", "DEV-1328", ticket_type="Bug", work_kind="fix", uat=rule.UAT_PREPARATION)
#: The brief of NEX Legal Watch 0.1.0 — offered among the tickets, no work.
DEV_348 = Ticket("i348", "DEV-348", ticket_type="Task", work_kind="change", brief_of="0.1.0")
GUIDE = (
    "Sprievodca vie vysvetliť, čo znamená pojem v aplikácii, a prehľad Sprievodcu ukáže prejdené kroky. V odpovediach "
    "ľuďom už nepíše interné mená krokov."
)
KIT_0_43 = Offer(
    "nex-app-kit",
    "šablóna aplikácie nex-app-kit",
    "0.42.3",
    "0.43.0",
    changes_behavior=True,
    manager=(GUIDE,),
    app_adds=("vlastné pojmy pre Sprievodcu (0.43.0)",),
)
SHARED_QUIET = Offer(
    "nex-shared",
    "nex-shared",
    "0.57.0",
    "0.58.0",
    changes_behavior=False,
    manager=("Aplikácia môže pri sivom tlačidle Uložiť povedať vlastný dôvod.",),
)


def _propose(tickets, *, offers=(), numbers=("0.9.0", "0.9.1", "0.9.2"), latest="0.9.2", **kw) -> rule.Proposal:
    return rule.propose(list(tickets), offers=list(offers), numbers=list(numbers), latest_finished=latest, **kw)


# ── the two cases of 01.01.2027 ───────────────────────────────────────────────────────────────────────────────────


def test_nex_legal_watch_0_3_0_is_a_regular_version_because_the_marked_upgrade_asks_the_app_for_work():
    proposal = _propose(
        [DEV_1306, DEV_1328], offers=[KIT_0_43], numbers=LEGAL_WATCH_NUMBERS, latest="0.2.4", accepted=["nex-app-kit"]
    )

    assert proposal.kind.value == REGULAR
    assert proposal.kind.reason == (
        "Povýšenie nex-app-kit na 0.43.0 žiada od aplikácie doplniť: vlastné pojmy pre Sprievodcu (0.43.0)."
    )
    assert proposal.version_number.value == "0.3.0"
    assert proposal.version_number.reason == "Riadna verzia zvýši stredné číslo po najvyššej verzii projektu 0.2.4."
    assert proposal.work_kind.value == rule.FIX
    [upgrade] = proposal.upgrades
    assert (upgrade.package, upgrade.target, upgrade.accepted) == ("nex-app-kit", "0.43.0", True)
    assert upgrade.reason == (
        f"Ponúknuté povýšenie na 0.43.0: {GUIDE} Aplikácia doplní: vlastné pojmy pre Sprievodcu (0.43.0)."
    )


def test_nex_dualbook_0_9_3_is_a_fast_fix_of_the_latest_finished_version():
    dev_1326 = Ticket("i1326", "DEV-1326", ticket_type="Bug", work_kind="fix", uat=rule.UAT_BROKEN)

    proposal = _propose([dev_1326])

    assert proposal.kind.value == FAST_FIX
    assert proposal.kind.reason == "Všetky tikety opravujú dodaný kód."
    assert proposal.version_number.value == "0.9.3"
    assert proposal.work_kind.value == rule.FIX
    assert proposal.upgrades == []


# ── kind ──────────────────────────────────────────────────────────────────────────────────────────────────────────


def test_new_work_is_a_regular_version_and_is_billed():
    task = Ticket("i1", "DEV-1", ticket_type="Task", work_kind="change")

    proposal = _propose([DEV_1306, task])

    assert proposal.kind.value == REGULAR
    assert "Tiket DEV-1 je nová práca alebo zmena" in proposal.kind.reason
    assert proposal.work_kind.value == rule.CHANGE
    assert proposal.work_kind.reason == "Tiket DEV-1 je nová práca alebo zmena — účtuje sa."


def test_the_work_kind_label_decides_over_the_type():
    billed_bug = Ticket("i2", "DEV-2", ticket_type="Bug", work_kind="change")
    labelled_fix = Ticket("i3", "DEV-3", ticket_type=None, work_kind="fix")

    assert _propose([billed_bug]).kind.value == REGULAR
    assert _propose([labelled_fix]).kind.value == FAST_FIX


def test_a_ticket_that_says_neither_type_nor_work_kind_is_not_taken_for_a_fix():
    assert _propose([Ticket("i4", "DEV-4")]).kind.value == REGULAR


def test_a_ticket_the_cockpit_filed_from_uat_fixes_delivered_code_whatever_its_labels():
    filed = Ticket("i5", "DEV-5", ticket_type="Task", work_kind=None, uat=rule.UAT_BROKEN)

    proposal = _propose([filed])

    assert (proposal.kind.value, proposal.work_kind.value) == (FAST_FIX, rule.FIX)


def test_a_marked_upgrade_that_keeps_the_behaviour_stays_a_fast_fix_and_is_taken():
    proposal = _propose([DEV_1306], offers=[SHARED_QUIET], accepted=["nex-shared"])

    assert proposal.kind.value == FAST_FIX
    assert [(u.package, u.accepted) for u in proposal.upgrades] == [("nex-shared", True)]


def test_an_upgrade_whose_release_does_not_say_is_a_regular_version():
    undescribed = Offer("nex-shared", "nex-shared", "0.41.0", "0.42.0", changes_behavior=True, undescribed=("0.42.0",))

    proposal = _propose([DEV_1306], offers=[undescribed], accepted=["nex-shared"])

    assert proposal.kind.value == REGULAR
    assert proposal.upgrades[0].reason == "Ponúknuté povýšenie na 0.42.0. Knižnica ho pre Manažéra neopísala."


def test_an_upgrade_the_person_does_not_mark_does_not_raise_the_kind():
    proposal = _propose([DEV_1306], offers=[KIT_0_43], accepted=[])

    assert proposal.kind.value == FAST_FIX
    assert proposal.upgrades[0].accepted is False, "DEV-1367: nothing is marked for him"


def test_without_a_finished_version_there_is_nothing_a_fast_fix_could_fix():
    proposal = _propose([DEV_1306], numbers=["0.1.0"], latest=None)

    assert proposal.kind.value == REGULAR
    assert "Projekt ešte nemá hotovú verziu" in proposal.kind.reason
    assert proposal.numbers[FAST_FIX] is None
    assert proposal.version_number.value == "0.2.0"


def test_without_a_ticket_a_version_is_regular_new_work():
    proposal = _propose([])

    assert proposal.kind.value == REGULAR
    assert "rýchla oprava vychádza len z tiketov" in proposal.kind.reason
    assert proposal.work_kind.value == rule.CHANGE


def test_an_intent_beside_the_tickets_is_work_a_fast_fix_would_not_get():
    proposal = _propose([DEV_1306], intent="Doplniť export do CSV.")

    assert proposal.kind.value == REGULAR
    assert "Zámer opisuje prácu navyše" in proposal.kind.reason


# ── number ────────────────────────────────────────────────────────────────────────────────────────────────────────


def test_the_number_comes_from_the_highest_version_even_when_a_lower_one_was_created_later():
    """0.2.5 fixed the older release after 0.3.0 existed — the list is in the order created."""
    task = Ticket("i6", "DEV-6", ticket_type="Task")

    proposal = _propose([task], numbers=["0.2.4", "0.3.0", "0.2.5"], latest="0.3.0")

    assert proposal.version_number.value == "0.4.0"


def test_a_fast_fix_patches_the_latest_finished_version_not_the_highest():
    """0.10.0 is being built — the customer has 0.9.2, and that is what a fast fix fixes."""
    proposal = _propose([DEV_1306], numbers=["0.9.2", "0.10.0"], latest="0.9.2")

    assert (proposal.kind.value, proposal.version_number.value) == (FAST_FIX, "0.9.3")
    assert proposal.numbers[REGULAR].value == "0.11.0"
    assert proposal.numbers[FAST_FIX].reason == (
        "Rýchla oprava dostane ďalšie opravné číslo po poslednej hotovej verzii 0.9.2."
    )


def test_the_major_number_only_when_the_person_marks_a_significant_change():
    many = [Ticket(f"i{n}", f"DEV-{n}", ticket_type="Task") for n in range(10, 30)]

    assert _propose(many, numbers=["0.3.1"], latest="0.3.1").version_number.value == "0.4.0", "never inferred"
    marked = _propose(many, numbers=["0.3.1"], latest="0.3.1", major=True)
    assert (marked.kind.value, marked.version_number.value) == (REGULAR, "1.0.0")
    assert marked.version_number.reason == "Výrazná zmena zvýši hlavné číslo po najvyššej verzii projektu 0.3.1."
    only_fixes = _propose([DEV_1306], numbers=["0.3.1"], latest="0.3.1", major=True)
    assert (only_fixes.kind.value, only_fixes.version_number.value) == (REGULAR, "1.0.0"), "a significant change"


def test_the_first_version_of_a_project_is_0_1_0():
    assert _propose([], numbers=[], latest=None).version_number.value == "0.1.0"


# ── work kind ─────────────────────────────────────────────────────────────────────────────────────────────────────


def test_a_gift_is_never_proposed():
    gift = Ticket("i7", "DEV-7", ticket_type="Task", work_kind="gift")

    assert _propose([gift]).work_kind.value == rule.CHANGE


# ── notes ─────────────────────────────────────────────────────────────────────────────────────────────────────────


def test_a_version_brief_is_no_work_and_is_said_so():
    proposal = _propose([DEV_1306, DEV_348])

    assert proposal.kind.value == FAST_FIX, "the brief of 0.1.0 is not counted as work"
    assert [(n.identifier, n.text) for n in proposal.notes] == [
        ("DEV-348", "Zadanie verzie 0.1.0 — nie je to práca pre novú verziu.")
    ]
    assert _propose([DEV_348]).kind.value == REGULAR, "a brief alone is no ticket to fix"


def test_a_ticket_that_waits_for_an_unfinished_one_is_said_so():
    waiting = Ticket("i8", "DEV-8", ticket_type="Bug", waits_for=("DEV-9",))

    assert [n.text for n in _propose([waiting]).notes] == ["Závisí od DEV-9, ktorý ešte nie je hotový."]


# ── what the person changed ───────────────────────────────────────────────────────────────────────────────────────


def test_a_change_of_the_proposal_needs_a_reason_and_the_number_follows_the_kind():
    proposal = _propose(
        [DEV_1306], offers=[KIT_0_43], numbers=LEGAL_WATCH_NUMBERS, latest="0.2.4", accepted=["nex-app-kit"]
    )
    as_proposed = Choice(REGULAR, "0.3.0", rule.FIX)

    assert rule.overrides(proposal, as_proposed, {}) == []
    to_fix = Choice(FAST_FIX, "0.2.5", rule.FIX)
    changed = rule.overrides(proposal, to_fix, {})
    assert [c["field"] for c in changed] == ["kind"], "the fast fix's own number is no change of the number"
    assert rule.missing_reasons(changed) == ["kind"]
    explained = rule.overrides(proposal, to_fix, {"kind": "  Zákazník čaká na opravu dnes. "})
    assert explained == [
        {"field": "kind", "proposed": REGULAR, "chosen": FAST_FIX, "reason": "Zákazník čaká na opravu dnes."}
    ]
    assert rule.missing_reasons(explained) == []


def test_another_number_and_work_kind_are_changes_too():
    proposal = _propose(
        [DEV_1306], offers=[KIT_0_43], numbers=LEGAL_WATCH_NUMBERS, latest="0.2.4", accepted=["nex-app-kit"]
    )

    changed = rule.overrides(proposal, Choice(REGULAR, "0.5.0", "gift"), {"work_kind": "pozornosť ICC"})

    assert [(c["field"], c["proposed"], c["chosen"]) for c in changed] == [
        ("version_number", "0.3.0", "0.5.0"),
        ("work_kind", rule.FIX, "gift"),
    ]
    assert rule.missing_reasons(changed) == ["version_number"]
