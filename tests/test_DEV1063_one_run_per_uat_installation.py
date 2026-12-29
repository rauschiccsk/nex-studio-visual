"""DEV-1063 — two runs of Tester UAT at one customer do not go at once, whichever projects they try.

29.12.2026 at MÁGERSTAV a run of NEX Inbox 2.5.1 (start 14:06:42) and a run of NEX DualBook 0.8.2 (start 14:07:31) went
at once. Both sign in with the same Tester accounts in the customer's one NEX Manager; the DualBook run set new
passwords at its start (14:07:30), and the Inbox run failed every card after the first on „Nesprávne meno alebo
heslo.“. The cockpit keeps a customer per project, and the DEV-999 rule looked only at the customer of the same
project — but the customer's UAT (``/opt/uat/<customer>/``) is one installation for all its projects.
"""

from __future__ import annotations

import pytest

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


@pytest.mark.parametrize("status", [RUNNING, QUEUED])
def test_a_run_of_another_project_at_the_same_customer_keeps_a_second_one_out(wired, status):  # noqa: F811
    _project, at_same, version = _second_project(wired.db, wired.owner, "NEX DualBook", wired.customer.slug)
    _live_run(wired.db, at_same, version, status)

    with pytest.raises(runner.SkusacRefused) as caught:
        runner.prepare(wired.db, wired.customer, wired.version, wired.owner)

    assert str(caught.value) == (
        "Tester u zákazníka práve skúša NEX DualBook 0.8.2 — jedna skúšobná inštalácia znesie naraz len jeden beh; "
        "počkaj na jeho koniec, alebo ho zastav."
    )


def test_the_installation_is_known_by_its_folder_not_by_the_raw_slug(wired):  # noqa: F811
    """The UAT folder is ``(subdomain or slug)`` in small letters — a customer written ``MAGERSTAV`` with subdomain
    ``magerstav`` is the same installation."""
    _project, at_same, version = _second_project(
        wired.db, wired.owner, "NEX Inbox", "MAGERSTAV-INBOX", subdomain=wired.customer.slug.upper()
    )
    _live_run(wired.db, at_same, version)

    with pytest.raises(runner.SkusacRefused):
        runner.prepare(wired.db, wired.customer, wired.version, wired.owner)


def test_a_run_at_another_customer_of_another_project_goes_beside_it(wired):  # noqa: F811
    _project, elsewhere, version = _second_project(wired.db, wired.owner, "NEX DualBook", "tibi")
    _live_run(wired.db, elsewhere, version)

    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)

    assert (run.customer_id, run.status) == (wired.customer.id, QUEUED)


def test_a_finished_run_at_the_same_customer_does_not_keep_one_out(wired):  # noqa: F811
    _project, at_same, version = _second_project(wired.db, wired.owner, "NEX DualBook", wired.customer.slug)
    _live_run(wired.db, at_same, version, status="done")

    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)

    assert run.status == QUEUED
