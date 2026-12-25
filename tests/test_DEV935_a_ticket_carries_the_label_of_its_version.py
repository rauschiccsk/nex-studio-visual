"""DEV-935 — a ticket carries the label of its version in Plane until the version is in PROD.

Director 25.12.2026: „niečo musíme vymyslieť, aby tikety boli prehladnejšie, aby sme do budúcna nemali podobné zmätky
s tiketami“, then „Súhlasím“ to the cockpit putting the label „Verzia: <application> <number>“ on each ticket of a
version and taking it away after PROD, so he groups the tickets by version in Plane. Measured that day: 81 of the 89
tickets In Review sat in 18 versions of seven applications waiting for PROD, and only a comment said which version.

The labels are a group like „Typ“ or „Druh práce“; the ticket keeps its other labels. A label nobody carries any more
is deleted, so Plane does not fill up with finished versions. Plane failing on a label never stops the main change —
the sentence says so.
"""

from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import select

from backend.db.models.version_tickets import VersionTicket
from backend.services import deploy, version_labels
from backend.services.plane_gateway import PlaneError, PlaneGateway
from tests import test_a_ticket_goes_into_a_version_or_starts_a_fast_fix as tab
from tests.test_a_ticket_goes_into_a_version_or_starts_a_fast_fix import _bearer, _into, _new_version, _tickets

#: The fixtures of the tab's tests — the same Plane, project and Manažér.
plane = tab.plane
setup = tab.setup
dispatched = tab.dispatched

FLORASERVIS = type("C", (), {"name": "FLORASERVIS"})()


def _names(fake, issue_id: str) -> set[str]:
    by_id = {lab["id"]: lab["name"] for lab in fake.labels}
    return {by_id.get(label_id, label_id) for label_id in fake.issues[issue_id]["labels"]}


def _version_labels(fake) -> list[str]:
    return sorted(lab["name"] for lab in fake.labels if lab["name"].startswith("Verzia: "))


def _take_out(client, user, project, version, issue_id="x11"):
    url = f"/api/v1/projects/{project.slug}/plane-tickets/{issue_id}/version/{version.id}"
    return client.delete(url, headers=_bearer(user))


# ── into a version and out of it ──────────────────────────────────────────────────────────────────────────────────


def test_a_ticket_put_into_a_version_carries_its_label_and_keeps_its_others(client, setup, plane, db_session):
    user, project = setup
    tab._issue(plane, "x12")
    version = _new_version(db_session, project)
    label = f"Verzia: {project.name} 2.0.0"

    assert _into(client, user, project, version).json()["plane_warning"] is None
    assert _into(client, user, project, version, "x12").json()["plane_warning"] is None

    assert _names(plane, "x11") == {"Typ: Bug", "Druh práce: Oprava (BUG)", label}
    assert label in _names(plane, "x12")
    groups = [lab for lab in plane.labels if lab["name"] == "Verzia" and not lab.get("parent")]
    assert len(groups) == 1, "one group for every version"
    assert [lab["parent"] for lab in plane.labels if lab["name"] == label] == [groups[0]["id"]], "one label, grouped"


def test_the_tab_still_reads_the_type_and_the_work_kind_beside_the_label(client, setup, plane, db_session):
    user, project = setup
    _into(client, user, project, _new_version(db_session, project))
    ticket = _tickets(client, user, project)["DEV-11"]
    assert (ticket["ticket_type"], ticket["work_kind"], ticket["warning"]) == ("Bug", "fix", None)


def test_a_ticket_taken_out_loses_the_label_and_the_last_one_takes_it_away(client, setup, plane, db_session):
    user, project = setup
    tab._issue(plane, "x12")
    version = _new_version(db_session, project)
    label = f"Verzia: {project.name} 2.0.0"
    _into(client, user, project, version)
    _into(client, user, project, version, "x12")

    assert _take_out(client, user, project, version).json()["plane_warning"] is None
    assert _names(plane, "x11") == {"Typ: Bug", "Druh práce: Oprava (BUG)"}
    assert label in _names(plane, "x12") and _version_labels(plane) == [label], "the other ticket keeps it"

    assert _take_out(client, user, project, version, "x12").json()["plane_warning"] is None
    assert _version_labels(plane) == [], "nobody carries it — deleted"


# ── PROD and a cancelled version ──────────────────────────────────────────────────────────────────────────────────


def test_the_prod_deploy_closes_the_tickets_and_takes_the_versions_label_away(client, setup, plane, db_session):
    user, project = setup
    version = _new_version(db_session, project)
    _into(client, user, project, version)
    other = _new_version(db_session, project, "2.1.0")
    tab._issue(plane, "x12")
    _into(client, user, project, other, "x12")

    assert asyncio.run(deploy._close_version_tickets(db_session, version, "2.0.0", FLORASERVIS)) == []

    assert plane.issues["x11"]["state"] == "s-done"
    assert _names(plane, "x11") == {"Typ: Bug", "Druh práce: Oprava (BUG)"}
    assert _version_labels(plane) == [f"Verzia: {project.name} 2.1.0"], "the version not deployed keeps its label"


def test_a_ticket_plane_did_not_close_keeps_the_label_for_the_next_deploy(client, setup, plane, db_session):
    user, project = setup
    version = _new_version(db_session, project)
    _into(client, user, project, version)
    plane.status = 503

    assert asyncio.run(deploy._close_version_tickets(db_session, version, "2.0.0", FLORASERVIS))
    plane.status = None

    assert f"Verzia: {project.name} 2.0.0" in _names(plane, "x11")
    assert _version_labels(plane) == [f"Verzia: {project.name} 2.0.0"]


def test_a_version_with_a_ticket_left_open_keeps_its_label(client, setup, plane, db_session, monkeypatch):
    """One ticket closed, the other not — the label stays until the next deploy closes the last one."""
    from backend.services import version_tickets

    user, project = setup
    tab._issue(plane, "x12")
    version = _new_version(db_session, project)
    _into(client, user, project, version)
    _into(client, user, project, version, "x12")
    real = version_tickets._move

    def refuse_x12(plane_, issue_id, event, **words):
        if issue_id == "x12":
            raise PlaneError("Plane požiadavku odmietol: 500")
        return real(plane_, issue_id, event, **words)

    monkeypatch.setattr(version_tickets, "_move", refuse_x12)

    assert asyncio.run(deploy._close_version_tickets(db_session, version, "2.0.0", FLORASERVIS))

    assert plane.issues["x11"]["state"] == "s-done"
    assert f"Verzia: {project.name} 2.0.0" in _names(plane, "x12")
    assert _version_labels(plane) == [f"Verzia: {project.name} 2.0.0"]


def test_a_cancelled_version_gives_its_tickets_back_without_its_label(client, setup, plane, db_session, dispatched):
    user, project = setup
    version = _new_version(db_session, project)
    _into(client, user, project, version)

    r = client.delete(f"/api/v1/versions/{version.id}", headers=_bearer(user))

    assert r.status_code == 200, r.text
    assert r.json()["plane_warning"] is None
    assert plane.issues["x11"]["state"] == "s-todo"
    assert _names(plane, "x11") == {"Typ: Bug", "Druh práce: Oprava (BUG)"}
    assert _version_labels(plane) == []


# ── Plane that does not take the label ────────────────────────────────────────────────────────────────────────────


def test_when_plane_does_not_take_the_label_the_ticket_still_goes_in_and_the_sentence_says_so(
    client, setup, plane, db_session, monkeypatch
):
    user, project = setup
    version = _new_version(db_session, project)

    def refuse(self, *a, **kw):
        raise PlaneError("Plane požiadavku odmietol: 500")

    monkeypatch.setattr(PlaneGateway, "ensure_label", refuse)
    r = _into(client, user, project, version)

    assert r.status_code == 200, r.text
    assert r.json()["plane_warning"] == (
        "Štítok verzie na tikete DEV-11 sa v Plane nezmenil: Plane požiadavku odmietol: 500"
    )
    assert db_session.execute(select(VersionTicket).where(VersionTicket.plane_issue_id == "x11")).scalar_one()
    assert plane.issues["x11"]["state"] == "s-ip"


def test_the_labels_a_ticket_keeps_are_read_back(plane):
    """Plane that keeps other labels than were written is a mismatch, never a quiet success."""
    from backend.services.plane_gateway import PlaneMismatch
    from backend.tests.fake_plane import gateway_for

    tab._issue(plane, "x11")
    plane.ignore_patch = True
    with pytest.raises(PlaneMismatch, match="Štítky tiketu"):
        gateway_for(plane).set_labels("x11", ["l-bug"])


# ── the tickets put in before labels existed, and labels left behind ───────────────────────────────────────────────


def _linked_without_label(db_session, version, issue_id: str) -> None:
    """A link made before DEV-935 — the ticket in Plane has no label of its version."""
    db_session.add(
        VersionTicket(
            version_id=version.id,
            plane_issue_id=issue_id,
            plane_identifier=f"DEV-{issue_id.removeprefix('x')}",
            title=f"Tiket {issue_id}",
            text="",
        )
    )
    db_session.commit()


@pytest.fixture
def left_behind(setup, plane, db_session):
    """x11 in 2.0.0 without its label; x12 carries the label of a version nobody is in; x13 the label of 2.0.0
    without being in it."""
    user, project = setup
    version = _new_version(db_session, project)
    _linked_without_label(db_session, version, "x11")
    plane.labels += [
        {"id": "l-group", "name": "Verzia", "parent": None},
        {"id": "l-old", "name": f"Verzia: {project.name} 1.0.0", "parent": "l-group"},
        {"id": "l-200", "name": f"Verzia: {project.name} 2.0.0", "parent": "l-group"},
    ]
    tab._issue(plane, "x12", labels=("l-bug", "l-old"))
    tab._issue(plane, "x13", labels=("l-fix", "l-200"))
    return project


def test_the_sync_tells_what_it_would_change_and_changes_nothing(db_session, plane, left_behind):
    project = left_behind
    gateway = tab.plane_tickets.gateway()
    before = ({k: list(v["labels"]) for k, v in plane.issues.items()}, list(plane.labels))
    writes = len([r for r in plane.requests if r.method != "GET"])

    plan = version_labels.plan_sync(db_session, gateway)

    assert [(c.identifier, c.adds, c.removes) for c in plan.changes] == [
        ("DEV-11", f"Verzia: {project.name} 2.0.0", ()),
        ("DEV-13", None, (f"Verzia: {project.name} 2.0.0",)),
    ]
    assert plan.deletes == (f"Verzia: {project.name} 1.0.0",)
    assert ({k: list(v["labels"]) for k, v in plane.issues.items()}, list(plane.labels)) == before
    assert len([r for r in plane.requests if r.method != "GET"]) == writes, "reading only"


def test_the_sync_gives_every_ticket_its_label_and_deletes_the_labels_left_behind(db_session, plane, left_behind):
    project = left_behind
    gateway = tab.plane_tickets.gateway()

    version_labels.apply_sync(gateway, version_labels.plan_sync(db_session, gateway), say=lambda _: None)

    assert f"Verzia: {project.name} 2.0.0" in _names(plane, "x11")
    assert _names(plane, "x12") == {"Typ: Bug"}
    assert _names(plane, "x13") == {"Druh práce: Oprava (BUG)"}
    assert _version_labels(plane) == [f"Verzia: {project.name} 2.0.0"]
    again = version_labels.plan_sync(db_session, tab.plane_tickets.gateway())
    assert (again.changes, again.deletes) == ((), ()), "nothing left to do"


def test_the_sync_waits_when_plane_is_busy_and_goes_on(db_session, plane, left_behind, monkeypatch):
    gateway = tab.plane_tickets.gateway()
    plan = version_labels.plan_sync(db_session, gateway)
    calls = {"n": 0}
    real = PlaneGateway.set_labels

    def busy_once(self, issue_id, label_ids):
        calls["n"] += 1
        if calls["n"] == 1:
            from backend.services.plane_gateway import PlaneThrottled

            raise PlaneThrottled("Plane je práve preťažený")
        return real(self, issue_id, label_ids)

    slept: list[float] = []
    monkeypatch.setattr(PlaneGateway, "set_labels", busy_once)
    monkeypatch.setattr(version_labels.time, "sleep", slept.append)

    version_labels.apply_sync(gateway, plan, say=lambda _: None)

    assert slept == [version_labels.settings.plane_rate_limit_pause_seconds]
    assert f"Verzia: {left_behind.name} 2.0.0" in _names(plane, "x11")


def test_the_script_says_first_and_writes_only_with_apply(db_session, plane, left_behind, monkeypatch, capsys):
    from contextlib import nullcontext

    from backend.scripts import sync_version_labels

    project = left_behind
    monkeypatch.setattr(sync_version_labels, "SessionLocal", lambda: nullcontext(db_session))
    before = {k: list(v["labels"]) for k, v in plane.issues.items()}

    assert sync_version_labels.main([]) == 0
    said = capsys.readouterr().out.splitlines()
    assert said == [
        f"DEV-11: dostane „Verzia: {project.name} 2.0.0“",
        f"DEV-13: stratí „Verzia: {project.name} 2.0.0“",
        f"zmaže štítok „Verzia: {project.name} 1.0.0“",
        "Nanečisto: 2 tiketov, 1 štítkov na zmazanie. Zapíše --apply.",
    ]
    assert {k: list(v["labels"]) for k, v in plane.issues.items()} == before

    assert sync_version_labels.main(["--apply"]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == "Naostro: 3 zápisov bez chyby, 0 s chybou."
    assert f"Verzia: {project.name} 2.0.0" in _names(plane, "x11")


def test_the_script_ends_with_an_error_when_plane_refused_a_write(db_session, plane, left_behind, monkeypatch, capsys):
    from contextlib import nullcontext

    from backend.scripts import sync_version_labels

    monkeypatch.setattr(sync_version_labels, "SessionLocal", lambda: nullcontext(db_session))
    monkeypatch.setattr(PlaneGateway, "delete_label", lambda self, label_id: (_ for _ in ()).throw(PlaneError("nie")))

    assert sync_version_labels.main(["--apply"]) == 1
    out = capsys.readouterr().out.splitlines()
    assert f"Štítok „Verzia: {left_behind.name} 1.0.0“ sa v Plane nezmazal: nie" in out
    assert out[-1] == "Naostro: 2 zápisov bez chyby, 1 s chybou."
