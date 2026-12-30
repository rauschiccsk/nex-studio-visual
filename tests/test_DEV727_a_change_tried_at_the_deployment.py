"""DEV-727 — a change tried only at the moment of a deployment waits in UAT and is recorded at the deployment to PROD.

11.12.2026 NEX Inbox 1.12.0 at MÁGERSTAV, change 5 „Nastavenia pošty sa po nasadení preniesli z predošlej verzie“: its
first step „Ešte pred nasadením 1.12.0 si … poznač…“ in a UAT running 2.1.0. The Director: „…absolútne nie je jasné čo
máme robiť.“ — on the proposal (Sprievodca moves such a change to the deployment to PROD): „Súhlasím“.
"""

from __future__ import annotations

import pytest

from backend.db.models.customers import Customer
from backend.db.models.deploy import DeployEvent
from backend.db.models.projects import Project
from backend.services import uat_guide
from tests.test_delivered_tokens_statement import _as, _git, _write, project  # noqa: F401 — the fixture is used by name
from tests.test_uat_checks import on_uat
from tests.test_uat_shows_what_to_try import _verified

MARKED = "Interval sťahovania pošty sa preniesol"
OLDER = "Dlaždice Prehľadu ostali"
PLAIN = "Cenový strop je v eurách"
GUIDE = (
    f"## {MARKED}\n"
    "Obrazovka: Nastavenia → Systém\n"
    "1. Zapíš si interval sťahovania pošty.\n"
    "2. Nasaď verziu a otvor Nastavenia → Systém.\n"
    "Očakávané: interval je ten istý.\n"
    "Zákazník: závisí — jeho nastavenie\n"
    "Kedy: pri nasadení\n\n"
    f"## {OLDER}\n"
    "Obrazovka: Prehľad\n"
    "1. Porovnaj dlaždice s Prehľadom pred nasadením.\n"
    "Očakávané: dlaždice sú tie isté.\n"
    "Zákazník: rovnaké pre všetkých\n\n"
    f"## {PLAIN}\n"
    "Obrazovka: Správa Inboxu\n"
    "1. Zadaj 1,50 a klikni Uložiť.\n"
    "Očakávané: v poli je 1,50.\n"
    "Zákazník: rovnaké pre všetkých\n"
)


def _world(project, accepted: bool = False):  # noqa: F811
    db, root, owner, v010, _v011, _d010, _d011 = project
    _write(root, uat_guide.relative_path("0.2.0"), GUIDE)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "feat: 0.2.0")
    _verified(db, v010.project_id, "0.2.0", _git(root, "rev-parse", "HEAD").strip())
    customer = Customer(project_id=v010.project_id, name="MÁGERSTAV s.r.o.", slug="mager")
    db.add(customer)
    db.flush()
    on_uat(db, customer, "0.2.0")
    if accepted:
        db.add(
            DeployEvent(
                customer_id=customer.id,
                project_id=customer.project_id,
                version_number="0.2.0",
                environment="uat",
                event_type="accept",
                status="ok",
            )
        )
        db.flush()
    _as(db, owner)
    return db, customer


def _put(client, customer, item, status):
    return client.put(
        f"/api/v1/customers/{customer.id}/uat-checks",
        json={"version_number": "0.2.0", "item": item, "status": status, "note": None},
    )


def _get(client, customer):
    response = client.get(f"/api/v1/customers/{customer.id}/uat-checks", params={"version": "0.2.0"})
    assert response.status_code == 200, response.text
    return response.json()


def test_the_change_is_known_by_its_line_or_by_its_steps():
    marked, older, plain = uat_guide.parse(GUIDE).sections

    assert (marked.when, marked.at_deploy) == ("pri nasadení", True)
    assert (older.when, older.at_deploy) == (None, True)
    assert (plain.when, plain.at_deploy) == (None, False)
    assert uat_guide.problems(GUIDE) == []


@pytest.mark.parametrize(
    ("card", "at_deploy"),
    [
        ("## X\n1. Ešte pred nasadením 1.12.0 si poznač interval.\nOčakávané: rovnaký.\n", True),
        ("## Po nasadení na ostrú inštaláciu je skúška vypnutá\n1. Otvor Nastavenia.\nOčakávané: vypnutá.\n", True),
        ("## X\n1. Ešte pred nasadením si poznač interval.\nOčakávané: rovnaký.\nKedy: kedykoľvek\n", False),
        ("## X\n1. Otvor Nasadenia a klikni Nasadiť.\nOčakávané: nasadené.\n", False),
        # 11.12.2026 NEX Inbox 1.12.0, changes 6, 8 and 14 — ordinary changes, tried in UAT:
        ("## Najdlhšie prihlásenie je 8 hodín\n1. Po nasadení otvor Inbox z NEX Managera ako správca.\n", False),
        ("## X\n1. Zadaj 1,50.\nOčakávané: Ak bol strop nastavený už pred nasadením, ukazuje sa v eurách.\n", False),
        ("## X\n1. Otvor Moje konto.\nOčakávané: Ostatné obrazovky fungujú ako pred nasadením.\n", False),
        ("## X\n1. Porovnaj dlaždice s Prehľadom pred nasadením.\nOčakávané: rovnaké.\n", True),
        ("## PROD po nasadení\n1. Po nasadení na ostrú inštaláciu prejdi tie isté kroky.\n", True),
    ],
)
def test_a_card_ties_itself_to_the_deployment_only_by_before_or_after_it(card, at_deploy):
    (section,) = uat_guide.parse(card).sections

    assert section.at_deploy is at_deploy


def test_every_task_brief_teaches_the_line():
    assert "Kedy: pri nasadení" in uat_guide.BRIEF_RULE


def test_in_uat_the_change_waits_for_the_deployment_to_prod_and_is_not_counted_as_not_tried(client, project):  # noqa: F811
    """DEV-1124 — apart from the cards to try in UAT (``at_deploy``), never among them."""
    db, customer = _world(project)

    found = _get(client, customer)

    assert (found["items"], found["at_deploy"], found["waiting"]) == ([PLAIN], [MARKED, OLDER], {})
    assert (found["untested"], found["total"]) == ([PLAIN], 1)
    slug = db.get(Project, customer.project_id).slug
    guide = client.get(f"/api/v1/projects/{slug}/uat-guide", params={"version": "0.2.0"}).json()
    assert {s["title"]: s["at_deploy"] for s in guide["sections"]} == {MARKED: True, OLDER: True, PLAIN: False}


def test_at_the_deployment_to_prod_its_result_is_recorded_for_the_accepted_version(client, project):  # noqa: F811
    db, customer = _world(project, accepted=True)
    on_uat(db, customer, "0.3.0")  # the UAT moved on — 0.2.0 is accepted and goes to PROD

    recorded = _put(client, customer, MARKED, "tested")

    assert recorded.status_code == 200, recorded.text
    assert MARKED not in recorded.json()["waiting"]
    # DEV-1124: its result is among the records the PROD page reads; UAT counts only the cards tried in UAT.
    assert [(c["item"], c["status"]) for c in recorded.json()["checks"]] == [(MARKED, "tested")]
    assert recorded.json()["at_deploy"] == [MARKED, OLDER]


def test_an_ordinary_change_of_an_accepted_version_off_uat_is_still_refused(client, project):  # noqa: F811
    db, customer = _world(project, accepted=True)
    on_uat(db, customer, "0.3.0")

    refused = _put(client, customer, PLAIN, "tested")

    assert refused.status_code == 422
    assert refused.json()["detail"].startswith("Verzia 0.2.0 v UAT u zákazníka MÁGERSTAV s.r.o. nebeží")
