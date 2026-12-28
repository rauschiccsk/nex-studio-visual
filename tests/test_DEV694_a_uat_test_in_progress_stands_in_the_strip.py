"""DEV-694 — a UAT test the Manažér has begun and not finished stands in the strip „Rozpracované“ to get back to.

09.12.2026 the Director: „Pustil som Sprievodcu na UAT testovanie aplikácie NEX Finance. Počas testovania sa ozval
kokpit v projekte NEX Inbox schváliť vizuál. … pracovný postup so Sprievodcom sa uzatvoril. Ja by som to chcel upraviť
tak, že v lište rozpracované bol zobrazený aj projekt kde beží sprievodca, aby som sa mohol vrátiť do neho na tom
mieste, kde sme skončili.“
"""

from __future__ import annotations

from backend.db.models.deploy import DeployEvent
from backend.services import standing
from tests.test_a_change_that_cannot_be_tried_now_waits import MAIL, START, THEMES, _put, _world
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name


def _tests(project) -> list[dict]:  # noqa: F811
    """DEV-976 — the strip shows each project once since 28.12.2026 (its own tests); the tests begun and not finished
    stay what the board of Projekty shows at each installation."""
    db, _root, owner, *_ = project
    return [test.model_dump(mode="json") for test in standing.uat_tests(db, owner)]


def test_a_test_not_begun_is_not_in_the_strip(client, project):  # noqa: F811
    _world(project, dualbook_on_uat="0.5.0")

    assert _tests(project) == []


def test_a_begun_test_stands_there_with_its_customer_version_and_progress(client, project):  # noqa: F811
    _db, customer, _at = _world(project, dualbook_on_uat="0.5.0")
    _put(client, customer, MAIL, "postponed", "Poštový server ešte nie je nastavený.")
    _put(client, customer, THEMES, "tested")

    [found] = _tests(project)

    assert {k: found[k] for k in ("customer_id", "customer_name", "version_number", "tested", "total")} == {
        "customer_id": str(customer.id),
        "customer_name": "MÁGERSTAV s.r.o.",
        "version_number": "0.2.0",
        "tested": 1,
        "total": 3,
    }
    assert found["project_slug"] and found["project_name"]


def test_a_test_with_every_change_tried_leaves_the_strip(client, project):  # noqa: F811
    _db, customer, _at = _world(project, dualbook_on_uat="0.5.0")
    _put(client, customer, START, "tested")
    _put(client, customer, MAIL, "broken", "E-mail neprišiel.")
    _put(client, customer, THEMES, "tested")

    assert _tests(project) == []


def test_a_postponed_change_keeps_the_test_in_the_strip(client, project):  # noqa: F811
    _db, customer, _at = _world(project, dualbook_on_uat="0.5.0")
    _put(client, customer, START, "tested")
    _put(client, customer, MAIL, "postponed", "Poštový server ešte nie je nastavený.")
    _put(client, customer, THEMES, "tested")

    assert [t["tested"] for t in _tests(project)] == [2]


def test_an_accepted_version_leaves_the_strip(client, project):  # noqa: F811
    db, customer, _at = _world(project, dualbook_on_uat="0.5.0")
    _put(client, customer, THEMES, "tested")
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

    assert _tests(project) == []
