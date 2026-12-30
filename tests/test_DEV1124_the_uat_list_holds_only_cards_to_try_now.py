"""DEV-1124 — the UAT page lists only the cards that can be tried now: a card a newer version replaced — by its card or
by a sentence of the project's note — leaves the list entirely and nothing counts it (the acceptance, the strip); a card
tried at the deployment to PROD stands apart, at the end, and „everything green“ in UAT does not count it; the card that
replaced an older one says which.

30.12.2026, NEX DualBook 0.8.3 at ICC s.r.o.: 26 cards „Teraz sa nedá“ (yellow) that Tester UAT does not try and a
person can do nothing with — 18 replaced by a sentence of the project's note (never green, so „everything green“ would
block the version for good), 7 by a newer card, 1 tried at the deployment to PROD. The Director: „Ak neskúšajú a ani sa
nedá potom aký zmyseľ je v tom, že dávame ich do zoznamu?“ — on the proposal: „Súhlasím“.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select, update

from backend.db.models.customers import Customer
from backend.db.models.deploy import DeployEvent
from backend.db.models.projects import Project
from backend.db.models.versions import Version
from backend.services import uat_checks, uat_guide
from tests.test_delivered_tokens_statement import _as, _git, _write, project  # noqa: F401 — the fixture is used by name
from tests.test_DEV976_each_project_once_in_the_strip import _tabs
from tests.test_uat_checks import on_uat
from tests.test_uat_shows_what_to_try import _verified

PLAIN = "Cenový strop je v eurách"
OLD = "Správa sa otvorí"
THEME = "Téma Živá"
AT_DEPLOY = "Interval sťahovania pošty sa preniesol"
NEW = "Firma a evidencia sa otvorí"
WHY = "Témy Živá a Základná sú od 0.5.0 preč"


def _card(title: str, extra: str = "") -> str:
    return (
        f"## {title}\nObrazovka: Prehľad\n1. Otvor obrazovku.\nOčakávané: otvorí sa.\n"
        f"Zákazník: rovnaké pre všetkých\n{extra}\n"
    )


def _world(project):  # noqa: F811
    """MÁGERSTAV's UAT runs 0.2.0 (ICC accepted 0.1.1 — 0.2.0 alone is to try); 0.3.0, verified, replaced the card OLD
    of 0.2.0 by its card NEW, and the project's note replaced THEME by a sentence."""
    db, root, owner, v010, _v011, _d010, _d011 = project
    guide = _card(PLAIN) + _card(OLD) + _card(THEME) + _card(AT_DEPLOY, "Kedy: pri nasadení\n")
    _write(root, uat_guide.relative_path("0.2.0"), guide)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "feat: 0.2.0")
    _verified(db, v010.project_id, "0.2.0", _git(root, "rev-parse", "HEAD").strip())
    _write(root, uat_guide.relative_path("0.3.0"), _card(NEW, f"Nahrádza: {OLD} (0.2.0)\n"))
    _write(root, uat_guide.SUPPLEMENT_PATH, f"## {WHY}\nNahrádza: {THEME} (0.2.0)\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "feat: 0.3.0")
    _verified(db, v010.project_id, "0.3.0", _git(root, "rev-parse", "HEAD").strip())
    customer = Customer(project_id=v010.project_id, name="MÁGERSTAV s.r.o.", slug="mager")
    other = Customer(project_id=v010.project_id, name="ICC s.r.o.", slug="icc")
    db.add_all([customer, other])
    db.flush()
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
    on_uat(db, customer, "0.2.0")
    _as(db, owner)
    return db, owner, customer


def _get(client, customer, version="0.2.0"):
    response = client.get(f"/api/v1/customers/{customer.id}/uat-checks", params={"version": version})
    assert response.status_code == 200, response.text
    return response.json()


def _put(client, customer, item, status):
    return client.put(
        f"/api/v1/customers/{customer.id}/uat-checks",
        json={"version_number": "0.2.0", "item": item, "status": status, "note": None},
    )


def test_a_replaced_card_leaves_the_list_and_one_tried_at_the_deployment_stands_apart(client, project):  # noqa: F811
    _db, _owner, customer = _world(project)

    found = _get(client, customer)

    assert (found["items"], found["at_deploy"], found["waiting"]) == ([PLAIN], [AT_DEPLOY], {})
    assert (found["total"], found["untested"]) == (1, [PLAIN])


def test_a_card_replaced_by_the_projects_note_is_marked_as_replaced_for_tester_too(project):  # noqa: F811
    """Tester UAT leaves out a card by its reason in ``scope_for`` (``runner.cards_to_try``) — the reason stays."""
    db, _owner, customer = _world(project)
    version = db.execute(
        select(Version).where(Version.project_id == customer.project_id, Version.version_number == "0.2.0")
    ).scalar_one()

    _items, _same, _requires, waits = uat_checks.scope_for(db, version, project[1])

    assert uat_checks.is_replaced(waits[OLD]) and uat_checks.is_replaced(waits[THEME])
    assert waits[THEME] == uat_checks.REPLACED_BY_NOTE.format(why=WHY)
    assert not uat_checks.is_replaced(waits[AT_DEPLOY])


def test_the_acceptance_counts_neither_a_replaced_card_nor_one_tried_at_the_deployment(client, project):  # noqa: F811
    db, _owner, customer = _world(project)
    _put(client, customer, PLAIN, "tested")

    accepted = client.post(f"/api/v1/customers/{customer.id}/accept", json={"version_number": "0.2.0"})

    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["detail"].startswith(
        f"UAT akceptované — PROD otvorené. Otestované 1 z 1. Pri nasadení na PROD sa vyskúša: {AT_DEPLOY}."
    )


def test_the_strip_counts_only_the_cards_to_try_in_uat(client, project):  # noqa: F811
    """0.3.0 comes to MÁGERSTAV's UAT and carries 0.2.0: its PLAIN (tested) and 0.3.0's NEW are to try — 1 of 2."""
    db, owner, customer = _world(project)
    for day, number in enumerate(("0.1.0", "0.1.1", "0.2.0", "0.3.0"), start=1):
        db.execute(
            update(Version)
            .where(Version.project_id == customer.project_id, Version.version_number == number)
            .values(created_at=datetime(2026, 12, day, 12, 0, tzinfo=timezone.utc))
        )
    _put(client, customer, PLAIN, "tested")
    on_uat(db, customer, "0.3.0")

    [tab] = _tabs(db, owner)

    assert (tab["customer_name"], tab["version_number"], tab["tested"], tab["total"]) == (
        "MÁGERSTAV s.r.o.",
        "0.3.0",
        1,
        2,
    )


def test_the_card_that_replaced_an_older_one_says_which(client, project):  # noqa: F811
    db, _owner, customer = _world(project)
    slug = db.get(Project, customer.project_id).slug

    guide = client.get(f"/api/v1/projects/{slug}/uat-guide", params={"version": "0.3.0"}).json()

    assert [(s["title"], s["replaces"]) for s in guide["sections"]] == [(NEW, [{"title": OLD, "version": "0.2.0"}])]
