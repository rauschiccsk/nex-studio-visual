"""DEV-595 — a UAT check is recorded only for a version the customer's UAT runs (or carries, DEV-247).

02.12.2026 Orthodox Typikon at SKIT o.z.: the Manažér recorded checks of 1.1.1 at 09:14 and 09:19 and filed four
tickets „V UAT … vo verzii 1.1.1 nefunguje“ — 1.1.1 reached UAT only at 09:30; what he tried was 1.1.0. The panel „Čo
otestovať vo verzii“ offered every verified version and the record did not ask which one UAT runs. Director on the
package: „Súhlasím, urob tiket, sprav balík aj z ostatných tiketov a implementuj ich naraz.“
"""

from __future__ import annotations

from backend.services import uat_checks
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_uat_checks import DETAIL, _get, _put, _world, on_uat


def test_a_version_the_customers_uat_does_not_run_is_not_recorded(client, project):  # noqa: F811
    _db, _owner, _version, _customer, other = _world(project)

    refused = _put(client, other, DETAIL, "broken", "Nová časť sa otvorí na konci.")

    assert (refused.status_code, refused.json()["detail"]) == (
        422,
        uat_checks.NOT_ON_UAT.format(version="0.2.0", customer="ICC s.r.o.", running=""),
    )
    assert refused.json()["detail"] == (
        "Verzia 0.2.0 v UAT u zákazníka ICC s.r.o. nebeží — skúška sa zapisuje len pre verziu, ktorá tam je nasadená."
    )
    assert _get(client, other)["checks"] == []


def test_the_refusal_names_the_version_the_uat_runs(client, project):  # noqa: F811
    db, _owner, _version, _customer, other = _world(project)
    on_uat(db, other, "0.1.1")

    refused = _put(client, other, DETAIL, "tested")

    assert (refused.status_code, refused.json()["detail"]) == (
        422,
        "Verzia 0.2.0 v UAT u zákazníka ICC s.r.o. nebeží (beží tam 0.1.1) — skúška sa zapisuje len pre verziu, "
        "ktorá tam je nasadená.",
    )


def test_taking_a_record_back_is_refused_too_once_the_version_left_uat(client, project):  # noqa: F811
    db, _owner, _version, customer, _other = _world(project)
    assert _put(client, customer, DETAIL, "tested").status_code == 200
    on_uat(db, customer, "0.1.1")

    assert _put(client, customer, DETAIL, None).status_code == 422


def test_the_version_on_uat_is_recorded(client, project):  # noqa: F811
    _db, _owner, _version, customer, _other = _world(project)

    assert _put(client, customer, DETAIL, "tested").json()["tested"] == 1
