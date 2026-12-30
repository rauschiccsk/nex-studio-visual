"""DEV-690 — a change of the UAT test guide that cannot be tried now does not stop Sprievodca: it waits for the app its
card needs in the customer's UAT, or the Manažér postpones it with why; neither counts as tried, and the acceptance
names both.

09.12.2026 NEX Finance 0.2.0 on UAT MÁGERSTAV: the first change needs NEX DualBook 0.5.0 in the customer's UAT, which
was still being built; Sprievodca showed always the first change without a result and offered only „Funguje“ and
„Nefunguje“ — neither true. Director: „Súhlasím, založ tikety a implementuj celý balík.“
"""

from __future__ import annotations

import pytest

from backend.db.models.customers import Customer
from backend.db.models.deploy import DeployEvent
from backend.db.models.projects import Project
from backend.services import uat_checks, uat_guide
from tests.test_delivered_tokens_statement import _as, _git, _write, project  # noqa: F401 — the fixture is used by name
from tests.test_uat_checks import on_uat
from tests.test_uat_shows_what_to_try import _verified

START = "Začiatok evidencie podľa NEX DualBook"
MAIL = "Skúšobný e-mail"
THEMES = "Farebné témy"

GUIDE = (
    f"## {START}\n"
    "Obrazovka: Stav načítania\n"
    "1. Kliknite **Načítať teraz**.\n"
    "Očakávané: Začiatok evidencie je podľa NEX DualBook.\n"
    "Zákazník: závisí — začiatok evidencie je z NEX DualBook toho zákazníka\n"
    "Predpoklad: NEX DualBook 0.5.0\n\n"
    f"## {MAIL}\n"
    "Obrazovka: Nastavenia\n"
    "1. Kliknite **Poslať skúšobný e-mail**.\n"
    "Očakávané: E-mail príde.\n"
    "Zákazník: závisí — jeho poštový server\n\n"
    f"## {THEMES}\n"
    "Obrazovka: Prehľad\n"
    "1. Vyberte tému **Ostré**.\n"
    "Očakávané: Obrazovka je čierna.\n"
    "Zákazník: rovnaké pre všetkých\n"
)


def _world(project, dualbook_on_uat=None):  # noqa: F811
    db, root, owner, v010, _v011, _d010, _d011 = project
    _write(root, uat_guide.relative_path("0.2.0"), GUIDE)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "feat: 0.2.0")
    _verified(db, v010.project_id, "0.2.0", _git(root, "rev-parse", "HEAD").strip())
    customer = Customer(project_id=v010.project_id, name="MÁGERSTAV s.r.o.", slug="mager")
    other = Customer(project_id=v010.project_id, name="ICC s.r.o.", slug="icc")
    dualbook = Project(
        name="NEX DualBook",
        slug="nex-dualbook",
        type="standard",
        auth_mode="password",
        description="d",
        created_by=owner.id,
    )
    db.add_all([customer, other, dualbook])
    db.flush()
    at_dualbook = Customer(project_id=dualbook.id, name="MÁGERSTAV s.r.o.", slug="mager")
    db.add(at_dualbook)
    db.add(
        DeployEvent(
            customer_id=other.id,
            project_id=other.project_id,
            version_number="0.1.1",
            environment="uat",
            event_type="accept",
            status="ok",
        )
    )
    db.flush()
    on_uat(db, customer, "0.2.0")
    if dualbook_on_uat:
        on_uat(db, at_dualbook, dualbook_on_uat)
    _as(db, owner)
    return db, customer, at_dualbook


def _put(client, customer, item, status, note=None):
    return client.put(
        f"/api/v1/customers/{customer.id}/uat-checks",
        json={"version_number": "0.2.0", "item": item, "status": status, "note": note},
    )


def _get(client, customer):
    response = client.get(f"/api/v1/customers/{customer.id}/uat-checks", params={"version": "0.2.0"})
    assert response.status_code == 200, response.text
    return response.json()


# ── the card that needs another app in the customer's UAT ────────────────────────────────────────────────────────────


def test_the_card_says_what_it_needs():
    (start, mail, _themes) = uat_guide.parse(GUIDE).sections

    assert (start.requires, start.prerequisite) == ("NEX DualBook 0.5.0", ("NEX DualBook", "0.5.0"))
    assert (mail.requires, mail.prerequisite) == (None, None)
    assert uat_guide.problems(GUIDE) == []


@pytest.mark.parametrize(
    "line",
    [
        "NEX DualBook 0.5.0",
        "NEX DualBook od verzie 0.5.0",
        "NEX DualBook vo verzii 0.5.0 alebo novšej",
        "NEX DualBook (0.5.0)",
        "NEX DualBook aspoň v0.5.0",
        "NEX DualBook 0.5",
    ],
)
def test_the_prerequisite_reads_as_it_is_written_in_slovak(line):
    assert uat_guide.Section(title="X", requires=line).prerequisite in (
        ("NEX DualBook", "0.5.0"),
        ("NEX DualBook", "0.5"),
    )


def test_a_prerequisite_without_a_version_or_with_an_unknown_app_does_not_pass_the_verification():
    card = "## Export\n1. Klikni Export.\nOčakávané: XML vznikne.\nZákazník: rovnaké pre všetkých\n"

    assert uat_guide.problems(card + "Predpoklad: NEX DualBook\n") == [
        "zmena „Export“ má „Predpoklad:“, z ktorého NEX Studio Visual nevyčíta aplikáciu a verziu — tvar je "
        "„Predpoklad: NEX DualBook 0.5.0“"
    ]
    assert uat_guide.problems(card + "Predpoklad: NEX Účtovníctvo 1.0.0\n", known_apps=["NEX DualBook"]) == [
        "zmena „Export“ má v „Predpoklad:“ aplikáciu „NEX Účtovníctvo“, ktorú NEX Studio Visual nepozná — napíš jej "
        "meno tak, ako ho má NEX Studio Visual"
    ]
    assert uat_guide.problems(card + "Predpoklad: nex dualbook 0.5.0\n", known_apps=["NEX DualBook"]) == []


def test_a_change_waits_while_the_app_it_needs_runs_an_older_version_in_the_customer_s_uat(client, project):  # noqa: F811
    _db, customer, _at = _world(project, dualbook_on_uat="0.4.0")

    found = _get(client, customer)

    assert found["waiting"] == {START: "čaká na NEX DualBook 0.5.0 v UAT — teraz tam beží 0.4.0"}
    assert (found["tested"], found["untested"]) == (0, [MAIL, THEMES])


def test_a_change_waits_while_the_app_it_needs_does_not_run_in_the_customer_s_uat(client, project):  # noqa: F811
    _db, customer, _at = _world(project)

    assert _get(client, customer)["waiting"] == {START: "čaká na NEX DualBook 0.5.0 v UAT — u zákazníka tam nebeží"}


def test_the_change_is_to_try_once_the_version_runs_there(client, project):  # noqa: F811
    db, customer, at_dualbook = _world(project, dualbook_on_uat="0.4.0")
    on_uat(db, at_dualbook, "0.5.0")

    found = _get(client, customer)

    assert (found["waiting"], found["untested"]) == ({}, [START, MAIL, THEMES])


def test_a_card_naming_an_app_the_cockpit_does_not_know_does_not_wait(client, project):  # noqa: F811
    db, customer, _at = _world(project)
    db.query(Project).filter(Project.slug == "nex-dualbook").update({"name": "NEX Účtovníctvo"})
    db.flush()

    assert _get(client, customer)["waiting"] == {}


# ── the change the Manažér postpones ─────────────────────────────────────────────────────────────────────────────────


def test_a_postponed_change_keeps_why_and_is_not_tried(client, project):  # noqa: F811
    _db, customer, _at = _world(project, dualbook_on_uat="0.5.0")

    found = _put(client, customer, MAIL, "postponed", "  Poštový server ešte nie je nastavený.  ").json()

    assert (found["tested"], found["untested"], found["postponed"]) == (0, [START, THEMES], [MAIL])
    postponed = next(c for c in found["checks"] if c["item"] == MAIL)
    assert (postponed["status"], postponed["note"], postponed["clear"]) == (
        "postponed",
        "Poštový server ešte nie je nastavený.",
        None,
    )


def test_a_change_is_postponed_only_with_why(client, project):  # noqa: F811
    _db, customer, _at = _world(project, dualbook_on_uat="0.5.0")

    refused = _put(client, customer, MAIL, "postponed", "   ")

    assert (refused.status_code, refused.json()["detail"]) == (422, uat_checks.POSTPONED_WITHOUT_WHY)


def test_a_postponed_change_is_tried_later_like_any_other(client, project):  # noqa: F811
    _db, customer, _at = _world(project, dualbook_on_uat="0.5.0")
    _put(client, customer, MAIL, "postponed", "Poštový server ešte nie je nastavený.")

    found = _put(client, customer, MAIL, "tested").json()

    assert (found["tested"], found["postponed"]) == (1, [])


def test_a_change_postponed_at_another_customer_is_not_tried_here(client, project):  # noqa: F811
    db, customer, _at = _world(project, dualbook_on_uat="0.5.0")
    other = db.query(Customer).filter(Customer.slug == "icc", Customer.project_id == customer.project_id).one()
    on_uat(db, other, "0.2.0")
    _put(client, other, THEMES, "postponed", "Prehliadač u zákazníka ešte nemá novú verziu.")

    assert THEMES in _get(client, customer)["untested"]


def test_a_change_the_same_for_all_postponed_here_takes_the_record_of_another_customer(client, project):  # noqa: F811
    """The reviewer of DEV-690: a postponed change is not tried, so it must not hide that it was tried elsewhere."""
    db, customer, _at = _world(project, dualbook_on_uat="0.5.0")
    other = db.query(Customer).filter(Customer.slug == "icc", Customer.project_id == customer.project_id).one()
    on_uat(db, other, "0.2.0")
    _put(client, customer, THEMES, "postponed", "Prehliadač ešte nemá novú verziu.")
    _put(client, other, THEMES, "tested")

    found = _get(client, customer)

    assert (found["tested"], found["postponed"]) == (1, [])
    assert [(c["item"], c["status"], c["from_customer"]) for c in found["checks"]] == [(THEMES, "tested", "ICC s.r.o.")]


# ── the acceptance names both ────────────────────────────────────────────────────────────────────────────────────────


def test_the_acceptance_names_what_waits_and_what_was_postponed_and_why(client, project):  # noqa: F811
    db, customer, _at = _world(project, dualbook_on_uat="0.4.0")
    _put(client, customer, MAIL, "postponed", "Poštový server ešte nie je nastavený.")
    _put(client, customer, THEMES, "tested")

    found = uat_checks.acceptance_progress(db, customer, db.get(Project, customer.project_id), "0.2.0")
    refused = client.post(f"/api/v1/customers/{customer.id}/accept", json={"version_number": "0.2.0"})

    assert uat_checks.acceptance_detail(found).startswith(
        "UAT akceptované — PROD otvorené. Otestované 1 z 3."
        f" Čaká: {START} (čaká na NEX DualBook 0.5.0 v UAT — teraz tam beží 0.4.0)."
        f" Odložené: {MAIL} (Poštový server ešte nie je nastavený)."
    )
    # DEV-1130: a change waiting or postponed is not green — the acceptance waits for it.
    assert (refused.status_code, refused.json()["detail"]) == (
        409,
        "Akceptovať sa dá, až keď sú v UAT všetky karty vyskúšané — zostáva 2 z 3: odložené 1, teraz sa nedá 1.",
    )
