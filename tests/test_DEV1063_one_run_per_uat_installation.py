"""DEV-1063 — two runs of Tester UAT at one customer do not go at once, whichever projects they try.

29.12.2026 at MÁGERSTAV a run of NEX Inbox 2.5.1 (start 14:06:42) and a run of NEX DualBook 0.8.2 (start 14:07:31) went
at once. Both sign in with the same Tester accounts in the customer's one NEX Manager; the DualBook run set new
passwords at its start (14:07:30), and the Inbox run failed every card after the first on „Nesprávne meno alebo
heslo.“. The cockpit keeps a customer per project, and the DEV-999 rule looked only at the customer of the same
project — but the customer's UAT (``/opt/uat/<customer>/``) is one installation for all its projects.

DEV-1112 — the second run is no longer refused: it waits in the queue for the installation and starts by itself.
DEV-1126 — each project tried has its own Tester accounts, and a run waits only for a run at the installation it meets
(:func:`runner.meets`): of the customer's NEX Manager, which every run signs in through, here.
"""

from __future__ import annotations

from backend.db.models.customers import Customer
from backend.db.models.projects import Project
from backend.db.models.skusac import QUEUED, RUNNING, SkusacRun
from backend.db.models.versions import Version
from backend.services.skusac import runner
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_DEV980_skusac_tries_the_cards import wired  # noqa: F401 — the fixture is used by name


def _second_project(db, owner, name, customer_slug, subdomain=None):
    """Another project with its own customer and a version — the customer named like one of the first project's."""
    other_project = Project(
        name=name,
        slug=name.lower().replace(" ", "-"),
        type="standard",
        auth_mode="password",
        description="d",
        created_by=owner.id,
    )
    db.add(other_project)
    db.flush()
    customer = Customer(project_id=other_project.id, name=name + " zákazník", slug=customer_slug, subdomain=subdomain)
    version = Version(project_id=other_project.id, version_number="0.8.2")
    db.add_all([customer, version])
    db.flush()
    return other_project, customer, version


def _live_run(db, customer, version, status=RUNNING) -> SkusacRun:
    run = SkusacRun(customer_id=customer.id, version_id=version.id, started_by=None, status=status, cards=["x"])
    db.add(run)
    db.flush()
    return run


def _waits(db, run, viewer):
    """Why the run waits in the queue, as the person *viewer* reads it."""
    found = runner.queue(db)
    place = found.place_of(run.id)
    assert place is not None, "the run waits in the queue"
    return runner.wait_said(db, run, place[1], viewer, found)


#: DEV-1126 — the wait beside a run of the wired app (Faktúry) while the customer's NEX Manager is tried.
WAITS_FOR_MANAGER = "čaká — beží NEX Manager 0.8.2, cez ktorú sa Faktúry prihlasuje"


def test_a_run_of_another_project_at_the_same_customer_keeps_a_second_one_waiting(wired):  # noqa: F811
    """DEV-1112 — the second run is no longer refused (Director 30.12.2026: „Súhlasím, aby do tohto tiketu patrilo aj
    to, že beh u zákazníka…“): it waits in the queue for the run going at the installation, and says for which —
    DEV-1126: and why, a run of the customer's NEX Manager every run signs in through."""
    _project, at_same, version = _second_project(wired.db, wired.owner, "NEX Manager", wired.customer.slug)
    _live_run(wired.db, at_same, version, RUNNING)

    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)

    assert run.status == QUEUED
    assert _waits(wired.db, run, wired.owner) == WAITS_FOR_MANAGER


def test_a_run_waiting_at_the_same_customer_goes_first(wired):  # noqa: F811
    """Two runs waiting for one installation: the one earlier in the queue goes first, the later waits for it."""
    _project, at_same, version = _second_project(wired.db, wired.owner, "NEX Manager", wired.customer.slug)
    first = _live_run(wired.db, at_same, version, QUEUED)
    first.queue_position = 1

    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)

    found = runner.queue(wired.db)
    assert [(r.id, wait) for r, wait in found.waiting][0] == (first.id, None), "the first in the queue goes"
    assert _waits(wired.db, run, wired.owner) == WAITS_FOR_MANAGER


def test_the_installation_is_known_by_its_folder_not_by_the_raw_slug(wired):  # noqa: F811
    """The UAT folder is ``(subdomain or slug)`` in small letters — a customer written ``MAGERSTAV`` with subdomain
    ``magerstav`` is the same installation."""
    _project, at_same, version = _second_project(
        wired.db, wired.owner, "NEX Manager", "MAGERSTAV-MANAGER", subdomain=wired.customer.slug.upper()
    )
    _live_run(wired.db, at_same, version)

    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)

    assert _waits(wired.db, run, wired.owner) == WAITS_FOR_MANAGER


def test_a_run_at_another_customer_of_another_project_goes_beside_it(wired):  # noqa: F811
    _project, elsewhere, version = _second_project(wired.db, wired.owner, "NEX DualBook", "tibi")
    _live_run(wired.db, elsewhere, version)

    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)

    assert (run.customer_id, run.status) == (wired.customer.id, QUEUED)
    assert runner.queue(wired.db).place_of(run.id) == (1, None), "it starts at once"


def test_a_finished_run_at_the_same_customer_does_not_keep_one_out(wired):  # noqa: F811
    _project, at_same, version = _second_project(wired.db, wired.owner, "NEX DualBook", wired.customer.slug)
    _live_run(wired.db, at_same, version, status="done")

    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)

    assert run.status == QUEUED
