"""DEV-1090 — the person moves the projects of the strip „Rozpracované“ and the cockpit keeps the order for the account:
the same in every window and on every computer, also after signing in again.

30.12.2026 the Director: „Na hornej lište, kde sú záložky rozpracovaných projektov, chcel by som aby bolo možné
drag-and-drp spôsobom presúvať projekty.“ Approved with the package NEX Studio Visual 6.6.0: „súhlasím“. Until the
person moves one, the order of founding holds (DEV-699); a project never placed joins at the end; a project away from
the strip (its version runs on PROD) takes its place again when it comes back with a new version.
"""

from __future__ import annotations

from backend.db.models.user_layout import UserLayout
from backend.services import standing
from tests.test_delivered_tokens_statement import _as
from tests.test_DEV976_each_project_once_in_the_strip import _customers, _event, _owner, _project, _tabs, _version

ORDER = "/api/v1/standing/strip-order"


def _building(db, owner, name: str, day: int):
    project = _project(db, owner, name)
    _version(db, project, "0.1.0", day, stage="programovanie", status="agent_working")
    return project


def _names(db, owner) -> list[str]:
    return [tab["project_name"] for tab in _tabs(db, owner)]


def _to_prod(db, project, number: str) -> None:
    [customer] = _customers(db, project, "ICC s.r.o.")
    for environment, event_type in (("uat", "deploy"), ("uat", "accept"), ("prod", "deploy")):
        _event(db, customer, number, environment, event_type=event_type)


def test_until_the_person_moves_one_the_strip_keeps_the_order_of_founding(db_session) -> None:
    db = db_session
    owner = _owner(db)
    _building(db, owner, "Shopping Assistant", 26)
    _building(db, owner, "NEX Finance", 21)
    db.add(UserLayout(user_id=owner.id, sidebar_collapsed=False, sidebar_width=300))
    db.flush()

    assert _names(db, owner) == ["NEX Finance", "Shopping Assistant"]


def test_a_move_is_kept_for_the_account_and_every_window_gets_the_strip_in_it(client, db_session) -> None:
    db = db_session
    owner = _owner(db)
    finance = _building(db, owner, "NEX Finance", 21)
    inbox = _building(db, owner, "NEX Inbox", 22)
    shop = _building(db, owner, "Shopping Assistant", 23)
    _as(db, owner)

    moved = client.put(ORDER, json={"project_ids": [str(shop.id), str(finance.id), str(inbox.id)]})

    assert moved.status_code == 200, moved.text
    assert [tab["project_name"] for tab in moved.json()] == ["Shopping Assistant", "NEX Finance", "NEX Inbox"]
    again = client.get("/api/v1/standing").json()["strip"]
    assert [tab["project_name"] for tab in again] == ["Shopping Assistant", "NEX Finance", "NEX Inbox"]


def test_a_project_never_placed_joins_at_the_end_even_when_founded_first(client, db_session) -> None:
    db = db_session
    owner = _owner(db)
    inbox = _building(db, owner, "NEX Inbox", 22)
    shop = _building(db, owner, "Shopping Assistant", 23)
    _as(db, owner)
    assert client.put(ORDER, json={"project_ids": [str(shop.id), str(inbox.id)]}).status_code == 200

    _building(db, owner, "NEX Finance", 21)

    assert _names(db, owner) == ["Shopping Assistant", "NEX Inbox", "NEX Finance"]


def test_a_project_back_from_prod_takes_its_place_again(client, db_session) -> None:
    db = db_session
    owner = _owner(db)
    # NEX Finance's 0.1.0 is built and waits for its deploy to UAT — in the strip.
    finance = _project(db, owner, "NEX Finance")
    _version(db, finance, "0.1.0", 21)
    inbox = _building(db, owner, "NEX Inbox", 22)
    shop = _building(db, owner, "Shopping Assistant", 23)
    _as(db, owner)
    assert client.put(ORDER, json={"project_ids": [str(inbox.id), str(finance.id), str(shop.id)]}).status_code == 200
    assert _names(db, owner) == ["NEX Inbox", "NEX Finance", "Shopping Assistant"]

    # NEX Finance's version goes to PROD — it leaves the strip; meanwhile the person moves the two left.
    _to_prod(db, finance, "0.1.0")
    assert _names(db, owner) == ["NEX Inbox", "Shopping Assistant"]
    assert client.put(ORDER, json={"project_ids": [str(shop.id), str(inbox.id)]}).status_code == 200

    # It comes back with a new version — to its place between them, not to the end.
    _version(db, finance, "0.2.0", 28, stage="programovanie", status="agent_working")

    assert _names(db, owner) == ["Shopping Assistant", "NEX Finance", "NEX Inbox"]


def test_a_project_named_twice_is_refused_and_nothing_is_stored(client, db_session) -> None:
    db = db_session
    owner = _owner(db)
    finance = _building(db, owner, "NEX Finance", 21)
    _building(db, owner, "NEX Inbox", 22)
    _as(db, owner)

    refused = client.put(ORDER, json={"project_ids": [str(finance.id), str(finance.id)]})

    assert refused.status_code == 422
    assert refused.json()["detail"] == standing.DOUBLE_IN_ORDER
    db.expire_all()
    layout = db.get(UserLayout, owner.id)
    assert layout is None or layout.strip_order is None


def test_another_persons_project_is_not_kept(client, db_session) -> None:
    db = db_session
    owner = _owner(db)
    finance = _building(db, owner, "NEX Finance", 21)
    other = _building(db, _owner(db), "Cudzí projekt", 20)
    _as(db, owner)

    assert client.put(ORDER, json={"project_ids": [str(other.id), str(finance.id)]}).status_code == 200

    db.expire_all()
    assert db.get(UserLayout, owner.id).strip_order == [str(finance.id)]


def test_the_order_after_a_move_keeps_the_places_of_projects_away_from_the_strip() -> None:
    # B and C swap; X, away from the strip, keeps its place between them; D, never placed, joins at the end.
    assert standing.placed(["A", "B", "X", "C"], ["A", "C", "B", "D"]) == ["A", "C", "X", "B", "D"]
    assert standing.placed([], ["B", "A"]) == ["B", "A"]
    assert standing.placed(["X", "A"], ["A"]) == ["X", "A"]
