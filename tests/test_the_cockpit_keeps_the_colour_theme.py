"""DEV-643 — the cockpit keeps each person's colour theme with their layout: the same in the top bar and in Moje konto,
on every computer; another person keeps theirs.

06.12.2026, the Director: „chcel by som mať aj v kokpite ale aj v našich aplikáciach toršku živšie farby … nechcem
zahodiť túto farebnú kombináciu čo máme, len by som chcel pridať ako ďaľšie nastavenie (theme)“ and „aby okrem v
Nastaveniach bolo možné vybrať theme aj vedľa režimu hore“. On the ticket: „Súhlasím“.
"""

from __future__ import annotations

import pytest

from tests.test_the_layout_is_kept_per_user import URL, _as, people  # noqa: F401 — the fixture


def test_nothing_chosen_is_the_basic_theme(client, people):  # noqa: F811
    db, maria, _tibor = people
    _as(db, maria)

    assert client.get(URL).json()["theme"] is None


def test_the_theme_is_kept_for_the_person_and_none_returns_to_the_basic_one(client, people):  # noqa: F811
    db, maria, tibor = people
    _as(db, maria)
    client.put(URL, json={"sidebar_width": 300})

    chosen = client.put(URL, json={"theme": "ziva"}).json()

    assert (chosen["theme"], chosen["sidebar_width"]) == ("ziva", 300)
    db.expire_all()
    assert client.get(URL).json()["theme"] == "ziva"
    assert client.put(URL, json={"plan_width": 400}).json()["theme"] == "ziva"
    _as(db, tibor)
    assert client.get(URL).json()["theme"] is None
    _as(db, maria)
    assert client.put(URL, json={"theme": None}).json()["theme"] is None


def test_a_theme_nex_shared_adds_later_is_kept_without_a_change_here(client, people):  # noqa: F811
    db, maria, _tibor = people
    _as(db, maria)

    assert client.put(URL, json={"theme": "morska-2"}).json()["theme"] == "morska-2"


@pytest.mark.parametrize("word", ["", "Ziva", "živá", "ziva theme", "x" * 33])
def test_a_word_that_could_be_no_theme_is_refused_and_nothing_is_stored(client, people, word):  # noqa: F811
    db, maria, _tibor = people
    _as(db, maria)
    client.put(URL, json={"sidebar_width": 200, "theme": "ziva"})

    response = client.put(URL, json={"theme": word, "sidebar_width": 300})

    assert response.status_code == 422
    assert response.json()["detail"] == "Téma sa nedá uložiť — také slovo témou byť nemôže."
    body = client.get(URL).json()
    assert (body["theme"], body["sidebar_width"]) == ("ziva", 200)
