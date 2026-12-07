"""DEV-658 — a project has no choice of the network: every app is in Tailscale only, named in icc.sk.

Until 07.12.2026 a project chose „Prístup len zo súkromnej siete (Tailscale)“ (DEV-42), switched off by default, and 9
of 16 projects were named publicly in isnex.eu. The Director: „Súhlasím, všetko pod icc.sk, pokračuj.“ So the API the
screens use neither stores nor echoes such an option: founding, the settings and the new-project form know none.
"""

from __future__ import annotations

import pytest

from tests.api.test_project_create_validation import _payload, creator, router_client  # noqa: F401

pytestmark = pytest.mark.usefixtures("_isolate_create_project_kb")


def test_a_project_is_founded_without_a_network_option(router_client, creator):  # noqa: F811
    resp = router_client.post("/api/v1/projects", json=_payload(creator.id, private_network=False))

    assert resp.status_code == 201, resp.text
    assert "private_network" not in resp.json()
    assert "private_network" not in router_client.get(f"/api/v1/projects/{resp.json()['id']}").json()


def test_the_settings_change_no_network_option(router_client, creator):  # noqa: F811
    project_id = router_client.post("/api/v1/projects", json=_payload(creator.id)).json()["id"]

    resp = router_client.patch(f"/api/v1/projects/{project_id}", json={"private_network": False, "name": "Iné meno"})

    assert resp.status_code == 200, resp.text
    assert resp.json()["name"] == "Iné meno"
    assert "private_network" not in resp.json()


def test_the_form_offers_no_network_option(router_client):  # noqa: F811
    assert "private_network" not in router_client.get("/api/v1/projects/create-presets").json()
