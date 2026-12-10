"""DEV-720 — a cockpit account's password has no length limit: only an empty one is refused.

The Director: „Už niekoľko krát som žiadal neobedzovať hesla. Zruš obmedzenie, ja sa rozhodnem aké dlhé má byť heslo.“
(rule security.md: „nástroj odmietne nanajvýš prázdne heslo“). The cockpit still asked for 5 characters (a directive of
13.05.2026). 10.12.2026, in the first batch: „Súhlasím“.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from backend.schemas.user import ChangePasswordRequest, UserCreate

from .conftest import login_user, seed_user


def test_an_account_is_founded_with_a_one_character_password():
    assert UserCreate(username="kratke", email="k@icc.sk", password="a", role="ha").password == "a"


def test_an_empty_password_is_refused_when_founding():
    with pytest.raises(ValidationError):
        UserCreate(username="prazdne", email="p@icc.sk", password="", role="ha")


def test_a_new_password_of_one_character_is_taken_and_an_empty_one_refused():
    assert ChangePasswordRequest(new_password="a").new_password == "a"
    with pytest.raises(ValidationError):
        ChangePasswordRequest(new_password="")


def test_the_own_password_changes_to_one_character_and_signs_in(client, db_session):
    seed_user(db_session, username="jedno", password="Nex12345", role="ri")
    token = login_user(client, username="jedno", password="Nex12345")
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).json()

    changed = client.post(
        f"/api/v1/users/{me['id']}/change-password",
        json={"new_password": "x", "current_password": "Nex12345"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert changed.status_code in (200, 204), changed.text
    assert login_user(client, username="jedno", password="x")
