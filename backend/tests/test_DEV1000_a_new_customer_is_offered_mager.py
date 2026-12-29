"""DEV-1000 — a new customer's PROD is offered on MAGER, not on ANDROS.

29.12.2026 the Director: „…keď zakladám nový projekt vždy ponúka na PROD ANDROS server a musím prepnúť na MAGER, 90%
našich aplikácii majú server MAGER, preto nech default bude MAGER a nie ANDROS.“ The form offered the empty value — the
machine NEX Studio Visual runs on — first. The default machine is one setting (``settings.default_prod_machine``); the
list of machines says which it is and the new customer's form sends it. The API keeps its contract — a customer made
without naming a machine stays on this one, as every caller before expects. A customer placed on ANDROS on purpose
stays there, and no customer is moved.
"""

from __future__ import annotations

import pytest

from backend.config.settings import settings
from backend.services import prod_machines
from backend.tests.integration.test_workflow_deploy_matrix import _seed_customer
from backend.tests.test_the_prod_machine_is_chosen_in_the_cockpit import _project


def test_mager_is_the_default_machine():
    assert prod_machines.default() == "mager"


def test_the_list_says_mager_is_offered_first_and_only_mager(client):
    machines = client.get("/api/v1/prod-machines").json()

    assert [m["label"] for m in machines if m["default"]] == ["MAGER"]


def test_the_form_sends_the_offered_machine_and_the_customer_is_on_mager(client, db_session):
    project = _project(db_session)
    offered = next(m["value"] for m in client.get("/api/v1/prod-machines").json() if m["default"])

    made = client.post(
        f"/api/v1/projects/{project.slug}/customers", json={"name": "ICC s.r.o.", "slug": "icc", "prod_host": offered}
    )

    assert made.status_code == 201
    assert (made.json()["prod_host"], made.json()["prod_machine"]) == ("mager", "MAGER")


def test_a_customer_placed_on_andros_on_purpose_stays_there(client, db_session):
    project = _project(db_session)

    made = client.post(
        f"/api/v1/projects/{project.slug}/customers", json={"name": "ANDROS", "slug": "andros", "prod_host": ""}
    )

    assert (made.json()["prod_host"], made.json()["prod_machine"]) == ("", "ANDROS")


def test_an_existing_customer_is_not_moved(client, db_session):
    project = _project(db_session)
    icc = _seed_customer(db_session, project, "icc")

    renamed = client.patch(f"/api/v1/customers/{icc.id}", json={"notes": "bez zmeny stroja"})

    assert (renamed.json()["prod_host"], renamed.json()["prod_machine"]) == ("", "ANDROS")


def test_a_default_naming_an_unknown_machine_is_refused(monkeypatch):
    monkeypatch.setattr(settings, "default_prod_machine", "mager2")

    with pytest.raises(ValueError, match="Ostrý stroj „mager2“ NEX Studio Visual nepozná"):
        prod_machines.default()
