"""DEV-91 — what the manager tried in UAT is kept per customer and version, and the acceptance records it.

12.10.2026 the Director, with the UAT test guide (DEV-90): tick off each change he tried, see at the acceptance how
much of the version he tested, and turn a change that does not work into a fast fix. The changes are the sections of
the guide of the verified commit — or the release note's changes of an older version.
"""

from __future__ import annotations

from backend.db.models.customers import Customer
from backend.db.models.deploy import DeployEvent
from backend.services import uat_checks, uat_guide
from tests.test_delivered_tokens_statement import _as, _git, _write, project  # noqa: F401 — the fixture is used by name
from tests.test_uat_shows_what_to_try import GUIDE, _verified

DETAIL = "Detail faktúry v Chrome 109"
ISDOC = "Objednávkový kód z ISDOC"


def _world(project):  # noqa: F811
    db, root, owner, v010, _v011, _d010, _d011 = project
    _write(root, uat_guide.relative_path("0.2.0"), GUIDE)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "feat: 0.2.0")
    version = _verified(db, v010.project_id, "0.2.0", _git(root, "rev-parse", "HEAD").strip())
    customer = Customer(project_id=v010.project_id, name="MÁGERSTAV", slug="magerstav")
    other = Customer(project_id=v010.project_id, name="ICC s.r.o.", slug="icc")
    db.add_all([customer, other])
    db.flush()
    # DEV-655: ICC accepted 0.1.1, so MÁGERSTAV's first UAT tries 0.2.0 alone — without it, 0.1.0 and 0.1.1, which no
    # customer ever tried, would be MÁGERSTAV's to try too (and the record would name each change with its version).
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
    # DEV-595: a check is recorded only for a version the customer's UAT runs — MÁGERSTAV's runs 0.2.0.
    on_uat(db, customer, "0.2.0")
    _as(db, owner)
    return db, owner, version, customer, other


def on_uat(db, customer, version):
    db.add(
        DeployEvent(
            customer_id=customer.id,
            project_id=customer.project_id,
            version_number=version,
            environment="uat",
            event_type="deploy",
            status="ok",
        )
    )
    db.flush()


def _put(client, customer, item, status, note=None):
    return client.put(
        f"/api/v1/customers/{customer.id}/uat-checks",
        json={"version_number": "0.2.0", "item": item, "status": status, "note": note},
    )


def _get(client, customer, version="0.2.0"):
    response = client.get(f"/api/v1/customers/{customer.id}/uat-checks", params={"version": version})
    assert response.status_code == 200, response.text
    return response.json()


def test_the_changes_to_try_are_the_guides_sections_and_none_is_tried_at_first(client, project):  # noqa: F811
    _db, _owner, _version, customer, _other = _world(project)

    found = _get(client, customer)

    assert (found["items"], found["tested"], found["total"], found["untested"]) == (
        [DETAIL, ISDOC],
        0,
        2,
        [DETAIL, ISDOC],
    )


def test_what_was_tried_and_what_does_not_work_is_kept_per_customer(client, project):  # noqa: F811
    _db, owner, _version, customer, other = _world(project)

    assert _put(client, customer, DETAIL, "tested").status_code == 200
    found = _put(client, customer, ISDOC, "broken", "  Kód chýba pri 3 položkách.  ").json()

    assert (found["tested"], found["untested"], found["broken"]) == (1, [], [ISDOC])
    broken = next(c for c in found["checks"] if c["item"] == ISDOC)
    assert (broken["status"], broken["note"], broken["checked_by"]) == (
        "broken",
        "Kód chýba pri 3 položkách.",
        owner.username,
    )
    assert _get(client, customer) == found, "what is kept is on the server, not in the browser"
    # DEV-634: a change that depends on the customer (ISDOC — its suppliers' invoices) is each customer's own; one the
    # same at every customer (DETAIL) counts as tried at the other, named where it was tried.
    seen = _get(client, other)
    assert (seen["tested"], seen["untested"], seen["broken"]) == (1, [ISDOC], []), "another customer's UAT is its own"
    assert [(c["item"], c["status"], c["from_customer"]) for c in seen["checks"]] == [(DETAIL, "tested", "MÁGERSTAV")]


def test_a_record_can_be_taken_back_and_an_unknown_change_is_refused(client, project):  # noqa: F811
    _db, _owner, _version, customer, _other = _world(project)
    _put(client, customer, DETAIL, "tested")

    assert _put(client, customer, DETAIL, None).json()["tested"] == 0
    refused = _put(client, customer, "Zmena, ktorú návod nemá", "tested")
    assert (refused.status_code, refused.json()["detail"]) == (422, uat_checks.UNKNOWN_ITEM)


def test_the_acceptance_records_what_was_tested(client, project):  # noqa: F811
    """DEV-1130 — the acceptance waits until everything is green (``test_DEV1130…``); then it records the count."""
    _db, _owner, _version, customer, _other = _world(project)
    _put(client, customer, ISDOC, "broken", "Kód chýba.")

    refused = client.post(f"/api/v1/customers/{customer.id}/accept", json={"version_number": "0.2.0"})
    _put(client, customer, ISDOC, "tested")
    _put(client, customer, DETAIL, "tested")
    accepted = client.post(f"/api/v1/customers/{customer.id}/accept", json={"version_number": "0.2.0"})

    assert refused.status_code == 409, refused.text
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["detail"] == (
        "UAT akceptované — PROD otvorené. Otestované 2 z 2."
        # DEV-449: the acceptance that opens the first PROD renames the version to 1.0.0 and says so.
        " Verzia sa pre prvé PROD premenovala na v1.0.0 — PROD sa nasadí, keď kontroly (CI) tohto premenovania prejdú."
    )


def test_whether_a_working_change_was_clear_is_kept_and_named_at_the_acceptance(client, project):  # noqa: F811
    """DEV-550 — „Bolo to pre teba jasné?“ after „Funguje“. Director 29.11.2026: „zakomponujme do našej práce
    intuitívnosť a prehľadosť práce s našími aplikáciami pre zákazníka ako jeden z najdôležitejších faktorov.“"""
    _db, _owner, _version, customer, _other = _world(project)

    put = client.put(
        f"/api/v1/customers/{customer.id}/uat-checks",
        json={"version_number": "0.2.0", "item": DETAIL, "status": "tested", "note": "Kde je Uložiť?", "clear": False},
    )
    found = client.put(
        f"/api/v1/customers/{customer.id}/uat-checks",
        json={"version_number": "0.2.0", "item": ISDOC, "status": "broken", "note": "Kód chýba.", "clear": True},
    ).json()

    assert put.status_code == 200, put.text
    assert {c["item"]: c["clear"] for c in found["checks"]} == {DETAIL: False, ISDOC: None}  # a broken one is not asked
    assert found["unclear"] == [DETAIL]
    # DEV-1130: accepted only once everything is green — the fixed change works now.
    _put(client, customer, ISDOC, "tested")
    accepted = client.post(f"/api/v1/customers/{customer.id}/accept", json={"version_number": "0.2.0"})
    assert "Otestované 2 z 2. Nebolo jasné: Detail faktúry v Chrome 109." in accepted.json()["detail"]


def test_an_older_version_is_tried_by_the_changes_of_its_release_note(client, project):  # noqa: F811
    db, root, owner, v010, _v011, _d010, _d011 = project
    _write(
        root, "docs/specs/versions/v0.3.0/RELEASE_NOTES.md", "## v0.3.0\n\n- Export do CSV.\n- Rýchlejšie hľadanie.\n"
    )
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "docs: 0.3.0")
    _verified(db, v010.project_id, "0.3.0", _git(root, "rev-parse", "HEAD").strip())
    customer = Customer(project_id=v010.project_id, name="MÁGERSTAV", slug="magerstav")
    db.add(customer)
    db.flush()
    _as(db, owner)

    assert _get(client, customer, "0.3.0")["items"] == ["Export do CSV.", "Rýchlejšie hľadanie."]


def test_the_acceptance_sentence_says_everything_was_tested_without_lists():
    found = uat_checks.Progress(items=["A"], checks={"A": uat_checks.Check("A", "tested", None, None, None)})

    assert uat_checks.acceptance_detail(found) == "UAT akceptované — PROD otvorené. Otestované 1 z 1."
    assert uat_checks.acceptance_detail(uat_checks.Progress()) == (
        "UAT akceptované — PROD otvorené. Verzia nemá zoznam zmien na skúšku."
    )
