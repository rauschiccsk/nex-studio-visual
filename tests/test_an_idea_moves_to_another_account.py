"""DEV-542 — the admin account moves an idea, with its talk with Poradca, to another account; the move is kept.

28.11.2026 the Director ran builds side by side under the accounts rausch, zoltan and alex, and his ideas were
scattered among them: „nápady tiež sú porozhadzované medzi užívateľmi a nápady sa nedajú presúvať“. Projects the
admin account already moves with their history (ICCINT-78); ideas now the same way.
"""

from __future__ import annotations

from backend.db.models.idea import Idea
from backend.db.models.poradca import PoradcaConversation
from backend.services.poradca import ideas
from tests.test_ideas_end_in_a_project import BRIEF, _idea_with, world  # noqa: F401
from tests.test_ideas_talk_without_a_project import _client, _user, answers  # noqa: F401


def _admin(db):
    admin = _user(db, username="admin")
    admin.first_name, admin.last_name = "Správca", "Systému"
    db.flush()
    return admin


def test_the_admin_moves_an_idea_and_its_talk_and_the_move_is_kept(world):  # noqa: F811
    db = world["db"]
    idea, _answers = _idea_with(world, BRIEF)
    zoltan = _user(db, username="zoltan")
    zoltan.first_name, zoltan.last_name = "Zoltán", "Rausch"
    db.flush()
    admin = _admin(db)

    moved = _client(db, admin).post(f"/api/v1/poradca/ideas/{idea['id']}/move", json={"user_id": str(zoltan.id)})

    assert moved.status_code == 200, moved.text
    body = moved.json()
    assert [(m["from_name"], m["to_name"], m["by_name"]) for m in body["moves"]] == [
        ("Zoltán", "Zoltán Rausch", "Správca Systému")
    ]
    assert body["state"] == idea["state"] and body["conversation"]["messages"]
    assert db.get(Idea, idea["id"]).author_id == zoltan.id
    assert db.get(PoradcaConversation, idea["conversation_id"]).author_id == zoltan.id
    # It is in Nápady of the new account now, and no longer in the old one's.
    assert [one["id"] for one in _client(db, zoltan).get("/api/v1/poradca/ideas").json()] == [idea["id"]]
    assert _client(db, world["me"]).get("/api/v1/poradca/ideas").json() == []
    assert _client(db, zoltan).get(f"/api/v1/poradca/ideas/{idea['id']}").json()["moves"] == body["moves"]


def test_only_the_admin_account_moves_an_idea(world):  # noqa: F811
    db = world["db"]
    idea, _answers = _idea_with(world, BRIEF)
    other = _user(db)

    refused = _client(db, world["me"]).post(f"/api/v1/poradca/ideas/{idea['id']}/move", json={"user_id": str(other.id)})

    assert (refused.status_code, refused.json()["detail"]) == (409, ideas.MOVE_ONLY_ADMIN)
    assert db.get(Idea, idea["id"]).author_id == world["me"].id


def test_a_move_to_the_same_account_or_to_one_that_is_off_is_refused(world):  # noqa: F811
    db = world["db"]
    idea, _answers = _idea_with(world, BRIEF)
    admin = _admin(db)
    off = _user(db)
    off.is_active = False
    db.flush()
    c = _client(db, admin)

    same = c.post(f"/api/v1/poradca/ideas/{idea['id']}/move", json={"user_id": str(world["me"].id)})
    gone = c.post(f"/api/v1/poradca/ideas/{idea['id']}/move", json={"user_id": str(off.id)})

    assert (same.status_code, same.json()["detail"]) == (409, ideas.MOVE_SAME)
    assert (gone.status_code, gone.json()["detail"]) == (409, ideas.MOVE_NO_ACCOUNT)
    assert ideas.moves(db, db.get(Idea, idea["id"])) == []
