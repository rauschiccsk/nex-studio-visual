"""DEV-1367 — the person marks the tickets AND the upgrades; the cockpit decides the kind from both.

Director 02.01.2027: „Pri novej verzie ja označím čo všetko budem chcieť zaradiť do novej verzie systém analyzuje
pridadené tikety a povýšenia a na základe toho sa rozhodne aká má byť verzia.“ — and before it: „dne som robil skoro
celý deň rýchle opravi, a do každého sme pridávali povýšenie. Takže výrok, že povýšenie musí isť do riadnej verzie nie
je úplne v poriadku.“ On the rule below: „ok“.

The rule: an upgrade raises the version to a regular one only when it asks the app for work of its own — the
libraries say it in each release's „Aplikácia doplní:“ line; a release that does not say counts as one that asks
(when in doubt, the higher tier). „Mení správanie“ alone decides nothing. The cases are the real ones: NEX Team
Calendar 0.5.0 of 02.01.2027 and the fast fixes of 31.12.2026, with the libraries' own release lines.
"""

from __future__ import annotations

from backend.services import version_proposal as rule
from backend.services.version_proposal import FAST_FIX, REGULAR, Choice, Offer, Ticket

#: NEX Team Calendar before 0.5.0 — its versions; 0.4.1 the latest finished.
CALENDAR_NUMBERS = ["0.2.0", "0.3.0", "0.4.0", "0.4.1"]
#: A card Tester found broken in UAT — a fix of delivered code.
BROKEN_CARD = Ticket("i947", "DEV-947", ticket_type="Bug", work_kind="fix", uat=rule.UAT_BROKEN)
#: nex-app-kit 0.42.2 → 0.43.0: 0.42.3 says „Aplikácia doplní: nič“, 0.43.0 „vlastné pojmy pre Sprievodcu“.
KIT_0_43 = Offer(
    "nex-app-kit",
    "šablóna aplikácie nex-app-kit",
    "0.42.2",
    "0.43.0",
    changes_behavior=True,
    manager=("Sprievodca vie vysvetliť, čo znamená pojem v aplikácii.",),
    app_adds=("vlastné pojmy pre Sprievodcu (0.43.0)",),
)
#: nex-shared 0.55.0 → 0.58.0: only 0.56.0 asks the app for work.
SHARED_0_58 = Offer(
    "nex-shared",
    "nex-shared",
    "0.55.0",
    "0.58.0",
    changes_behavior=True,
    manager=("Na mobile a tablete sú riadky ponuky nízke ako na počítači.",),
    app_adds=("kontrolu vzhľadu obrazoviek na mobile (0.56.0)",),
)
#: The upgrades of the fast fixes of 31.12.2026 — both change behaviour, neither asks the app for anything.
KIT_0_42_3 = Offer(
    "nex-app-kit", "šablóna aplikácie nex-app-kit", "0.42.2", "0.42.3", changes_behavior=True, manager=("Opravy.",)
)
SHARED_0_57 = Offer("nex-shared", "nex-shared", "0.56.0", "0.57.0", changes_behavior=True, manager=("Zašednuté.",))


def _calendar(tickets=(BROKEN_CARD,), *, offers=(KIT_0_43, SHARED_0_58), **kw) -> rule.Proposal:
    return rule.propose(list(tickets), offers=list(offers), numbers=CALENDAR_NUMBERS, latest_finished="0.4.1", **kw)


def test_nex_team_calendar_0_5_0_is_regular_because_both_marked_upgrades_ask_the_app_for_work():
    proposal = _calendar(accepted=["nex-app-kit", "nex-shared"])

    assert proposal.kind.value == REGULAR
    assert proposal.kind.reason == (
        "Povýšenie nex-app-kit na 0.43.0 žiada od aplikácie doplniť: vlastné pojmy pre Sprievodcu (0.43.0). "
        "Povýšenie nex-shared na 0.58.0 žiada od aplikácie doplniť: kontrolu vzhľadu obrazoviek na mobile (0.56.0)."
    )
    assert proposal.version_number.value == "0.5.0"


def test_the_same_tickets_without_the_upgrades_are_the_fast_fix_0_4_2():
    proposal = _calendar(accepted=[])

    assert (proposal.kind.value, proposal.version_number.value) == (FAST_FIX, "0.4.2")
    assert proposal.kind.reason == "Všetky tikety opravujú dodaný kód."


def test_upgrades_that_ask_nothing_of_the_app_go_into_a_fast_fix_though_they_change_behaviour():
    proposal = _calendar(offers=[KIT_0_42_3, SHARED_0_57], accepted=["nex-app-kit", "nex-shared"])

    assert (proposal.kind.value, proposal.version_number.value) == (FAST_FIX, "0.4.2")
    assert proposal.kind.reason == (
        "Všetky tikety opravujú dodaný kód a označené povýšenia (nex-app-kit, nex-shared) aplikácia prevezme bez "
        "doplnkov."
    )
    assert [(u.package, u.accepted, u.demands_app_work) for u in proposal.upgrades] == [
        ("nex-app-kit", True, False),
        ("nex-shared", True, False),
    ]


def test_only_a_marked_upgrade_counts_one_left_unmarked_decides_nothing():
    proposal = _calendar(offers=[KIT_0_42_3, SHARED_0_58], accepted=["nex-app-kit"])

    assert proposal.kind.value == FAST_FIX
    assert [(u.package, u.accepted) for u in proposal.upgrades] == [("nex-app-kit", True), ("nex-shared", False)]


def test_nothing_is_marked_for_the_person():
    proposal = _calendar()

    assert proposal.kind.value == FAST_FIX
    assert [u.accepted for u in proposal.upgrades] == [False, False]


def test_a_marked_upgrade_whose_release_does_not_say_what_the_app_adds_is_a_regular_version():
    undescribed = Offer("nex-shared", "nex-shared", "0.41.0", "0.42.0", changes_behavior=True, undescribed=("0.42.0",))

    proposal = _calendar(offers=[undescribed], accepted=["nex-shared"])

    assert proposal.kind.value == REGULAR
    assert proposal.kind.reason == (
        "Povýšenie nex-shared na 0.42.0 nepovie, čo aplikácia doplní (vydanie 0.42.0) — pri pochybnosti riadna verzia."
    )
    assert proposal.upgrades[0].demands_app_work is True


def test_each_offered_upgrade_says_what_the_app_adds():
    proposal = _calendar(offers=[KIT_0_43, SHARED_0_57])

    assert [u.reason for u in proposal.upgrades] == [
        "Ponúknuté povýšenie na 0.43.0: Sprievodca vie vysvetliť, čo znamená pojem v aplikácii. Aplikácia doplní: "
        "vlastné pojmy pre Sprievodcu (0.43.0).",
        "Ponúknuté povýšenie na 0.57.0: Zašednuté. Aplikácia nedopĺňa nič.",
    ]
    assert [u.demands_app_work for u in proposal.upgrades] == [True, False]


def test_the_proposal_says_what_each_kind_means():
    assert rule.KIND_MEANINGS == {
        FAST_FIX: "Rýchla oprava robí len označené tikety a povýšenia krátkou cestou: Príprava, Programovanie a "
        "zameraná kontrola Audítora — bez špecifikácie na schválenie, Návrhu a Vizuálu.",
        REGULAR: "Riadna verzia ide celou cestou: špecifikácia na schválenie, Návrh, Vizuál, Programovanie a úplné "
        "overenie Audítorom.",
    }


def test_the_upgrades_are_the_persons_marking_not_a_field_of_the_proposal_to_change():
    proposal = _calendar(accepted=["nex-app-kit", "nex-shared"])

    assert rule.FIELDS == ("kind", "version_number", "work_kind")
    assert rule.overrides(proposal, Choice(REGULAR, "0.5.0", rule.FIX), {}) == []
