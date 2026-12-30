"""DEV-941 — the result of a change tried at the deployment is recorded also after the deployment, and for a version the
acceptance of a newer one carried.

26.12.2026 NEX Websites for ICC s.r.o.: 1.3.0 accepted (it carried 1.2.0 with the card „Stránky a priečinky z verzie
1.1.0 ostali“, tried at the update), deployed to PROD at 19:05. The PROD page's panel „Skúšky pri nasadení“ offered the
cards only while there was something to deploy, so it disappeared the moment the deployment was done — exactly when the
card is compared. And the record itself was refused for 1.2.0: only 1.3.0 had an acceptance of its own.
"""

from __future__ import annotations

from backend.db.models.deploy import DeployEvent
from backend.db.models.projects import Project
from backend.services import deploy as deploy_service
from tests.test_delivered_tokens_statement import _as, _git, _write, project  # noqa: F401 — the fixture is used by name
from tests.test_DEV727_a_change_tried_at_the_deployment import MARKED, PLAIN, _world
from tests.test_uat_checks import on_uat
from tests.test_uat_shows_what_to_try import _verified


def _event(db, customer, version, environment, event_type):
    db.add(
        DeployEvent(
            customer_id=customer.id,
            project_id=customer.project_id,
            version_number=version,
            environment=environment,
            event_type=event_type,
            status="ok",
        )
    )
    db.flush()


def _newer_version_accepted(project):  # noqa: F811
    """0.2.0 carries the card tried at the deployment; 0.3.0 comes after it and only 0.3.0 is accepted."""
    db, customer = _world(project)
    _db, root, owner, v010, *_ = project
    _write(root, "docs/specs/versions/v0.3.0/RELEASE_NOTES.md", "# 0.3.0\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "feat: 0.3.0")
    _verified(db, v010.project_id, "0.3.0", _git(root, "rev-parse", "HEAD").strip())
    on_uat(db, customer, "0.3.0")
    _event(db, customer, "0.3.0", "uat", "accept")
    _as(db, owner)
    return db, customer


def _put(client, customer, item):
    return client.put(
        f"/api/v1/customers/{customer.id}/uat-checks",
        json={"version_number": "0.2.0", "item": item, "status": "tested", "note": None},
    )


def test_the_card_of_a_version_the_newer_acceptance_carried_is_recorded(client, project):  # noqa: F811
    db, customer = _newer_version_accepted(project)

    recorded = _put(client, customer, MARKED)

    assert recorded.status_code == 200, recorded.text
    # DEV-1124: the card tried at the deployment stands apart from the UAT count — its record is among the checks.
    assert [(c["item"], c["status"]) for c in recorded.json()["checks"]] == [(MARKED, "tested")]
    assert MARKED in recorded.json()["at_deploy"]


def test_the_card_is_recorded_after_the_deployment_to_prod(client, project):  # noqa: F811
    db, customer = _newer_version_accepted(project)
    _event(db, customer, "0.3.0", "prod", "deploy")

    recorded = _put(client, customer, MARKED)

    assert recorded.status_code == 200, recorded.text


def test_an_ordinary_change_of_the_carried_version_is_still_refused(client, project):  # noqa: F811
    db, customer = _newer_version_accepted(project)

    refused = _put(client, customer, PLAIN)

    assert refused.status_code == 422
    assert refused.json()["detail"].startswith("Verzia 0.2.0 v UAT u zákazníka MÁGERSTAV s.r.o. nebeží")


def test_the_card_of_a_version_nobody_accepted_nor_runs_is_refused(client, project):  # noqa: F811
    db, customer = _world(project)
    _db, _root, owner, *_ = project
    on_uat(db, customer, "0.1.0")  # the UAT went back; 0.2.0 is neither on UAT, nor accepted, nor on PROD
    _as(db, owner)

    refused = _put(client, customer, MARKED)

    assert refused.status_code == 422


def test_the_matrix_says_which_version_prod_ran_before_the_last_deployment(client, project):  # noqa: F811 — ``client`` takes back the sign-in of the world
    db, customer = _newer_version_accepted(project)
    _event(db, customer, "0.1.0", "prod", "deploy")
    _event(db, customer, "0.3.0", "prod", "deploy")
    _event(db, customer, "0.3.0", "prod", "deploy")  # „Nasadiť znova“ does not make 0.3.0 its own predecessor

    row = next(
        r
        for r in deploy_service.build_matrix(db, db.get(Project, customer.project_id))["rows"]
        if r["customer_id"] == customer.id
    )

    assert (row["prod_version"], row["prod_previous_version"]) == ("0.3.0", "0.1.0")


def test_a_first_deployment_has_no_previous_version(client, project):  # noqa: F811 — ``client`` takes back the sign-in of the world
    db, customer = _newer_version_accepted(project)
    _event(db, customer, "0.3.0", "prod", "deploy")

    row = next(
        r
        for r in deploy_service.build_matrix(db, db.get(Project, customer.project_id))["rows"]
        if r["customer_id"] == customer.id
    )

    assert (row["prod_version"], row["prod_previous_version"]) == ("0.3.0", None)
