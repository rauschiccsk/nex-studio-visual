"""DEV-1110 — every system setting names the section of Nastavenia it is drawn in, beside its own definition.

30.12.2026, asked how many runs of Tester UAT may go at once: DEV-999 promised the Manažér changes „Tester UAT — behy
naraz“ in Nastavenia, and the page did not show it in any section of its own. The page sorted settings into sections by
a hand-kept list of key prefixes (its own comment warned a key matching none „is silently dropped“); 9 of the 33
settings matched none. Director on fixing the cause: „Súhlasím“.

The section now comes from the registry (``DEFAULT_SETTINGS``) with the setting and goes out with it through the API;
the page draws its sections from it. These tests walk the whole registry — a setting added tomorrow is checked without
anyone adding it here — and the frontend guard (``test_DEV1110_every_setting_is_drawn_in_its_section.test.tsx``) draws
every one of them from the file written here.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.scripts import dump_system_settings as dump
from backend.services.system_setting import DEFAULT_SETTINGS
from tests.test_system_settings_router import ri_client  # noqa: F401 — the fixture is used by name

ROOT = Path(__file__).resolve().parents[1]
REGENERATE = f"poetry run python -m backend.scripts.dump_system_settings {dump.OUTPUT}"
BASE = "/api/v1/system-settings"


def _shown(client) -> dict[str, dict]:
    response = client.get(f"{BASE}/")
    assert response.status_code == 200
    return {row["key"]: row for row in response.json()}


def _without_section(rows: dict[str, dict]) -> list[str]:
    """The registered settings the API gives with no section to draw them in."""
    return sorted(
        key
        for key in DEFAULT_SETTINGS
        if not (
            (section := rows[key].get("category"))
            and section.get("id")
            and section.get("label")
            and isinstance(section.get("position"), int)
        )
    )


def test_every_registered_setting_goes_out_with_its_section(ri_client):  # noqa: F811
    client, _user = ri_client

    assert _without_section(_shown(client)) == []


def test_a_changed_setting_keeps_its_section(ri_client):  # noqa: F811
    """A stored value supplies only the value — the section stays the registry's, as the label does."""
    client, _user = ri_client
    before = _shown(client)["skusac_max_runs"]["category"]

    assert client.patch(f"{BASE}/skusac_max_runs", json={"value": "6"}).status_code == 200

    after = _shown(client)["skusac_max_runs"]
    assert after["is_default"] is False and after["category"] == before and before is not None


#: The nine settings no section drew on 30.12.2026, and where the ticket puts them (Tester UAT, Poradca, Priebeh / AI).
HIDDEN_ON_30_12 = {
    "skusac_max_runs": "Tester UAT",
    "dohoda_kola": "Poradca",
    "subscription_usage_yellow_percent": "Priebeh / AI",
    "subscription_usage_red_percent": "Priebeh / AI",
    "subscription_usage_check_interval_seconds": "Priebeh / AI",
    "programovanie_token_stop_millions": "Priebeh / AI",
    "build_reminder_after_days": "Priebeh / AI",
    "template_init_script_path": "Cesty a šablóny",
    "template_init_timeout_seconds": "Cesty a šablóny",
}


@pytest.mark.parametrize("key", list(HIDDEN_ON_30_12))
def test_the_settings_no_section_drew_stand_where_they_belong(ri_client, key):  # noqa: F811
    client, _user = ri_client

    row = _shown(client)[key]

    assert (row.get("category") or {}).get("label") == HIDDEN_ON_30_12[key]
    assert row["label"] and row["description"]


def test_one_section_is_one_name_and_one_place():
    """Two settings of one section say the same name and place; two sections never share a place."""
    sections: dict[str, tuple] = {}
    for row in json.loads(dump.render()):
        section = row["category"]
        sections.setdefault(section["id"], (section["label"], section["description"], section["position"]))
        assert sections[section["id"]] == (section["label"], section["description"], section["position"])
    positions = [position for _label, _description, position in sections.values()]
    assert len(set(positions)) == len(positions)


def test_the_committed_settings_are_what_the_registry_says_now():
    """The frontend guard draws the page from this file — a stale copy would let it pass while a setting hides."""
    committed = (ROOT / dump.OUTPUT).read_text(encoding="utf-8")

    assert committed == dump.render(), f"the registry says something else now — regenerate: {REGENERATE}"


def test_the_committed_settings_are_every_registered_one():
    assert [row["key"] for row in json.loads(dump.render())] == sorted(DEFAULT_SETTINGS)
