"""DEV-1126 — the runs of Tester UAT of different apps of one customer go at once, each with its own accounts.

30.12.2026, ICC s.r.o.: NEX Archive, NEX Team Calendar, NEX DualBook and NEX Knowledge waited one after another, though
no card of one touches the others — the queue let one run go per customer installation (DEV-1063), because every run
signed in with the same two Tester accounts and a run's fresh passwords at its start locked out the other (29.12.2026
at MÁGERSTAV: „Nesprávne meno alebo heslo“). The Director: „Čo treba spraviť aby bolo možné paralelne testovať rôzne
aplikácie pre tú istú firmu?“ — „súhlaím“ to: each project tried has its own two accounts, and a run waits only for a
run at the installation of the same app, or of an app one of the two depends on there (the customer's NEX Manager, NEX
Knowledge it reads, an app its contract links to); the wait says which run and why.
"""

from __future__ import annotations

import json
import re
import uuid
from pathlib import Path

import pytest
from sqlalchemy import select

from backend.db.models.customers import Customer
from backend.db.models.projects import Project
from backend.db.models.skusac import DONE as RUN_DONE
from backend.db.models.skusac import QUEUED, RUNNING, SkusacRun
from backend.db.models.versions import Version
from backend.services import deploy
from backend.services.skusac import accounts, runner
from tests.test_DEV1113_a_deploy_waits_for_a_tester_run import (  # noqa: F401 — the fixtures are used by name
    LINKS_TO_DUALBOOK,
    NO_LINK,
    World,
    new_world,
    world,
)

#: The template's rule for a username (nex-app-kit ``routes.USERNAME``), as the app checks it.
TEMPLATE_USERNAME = re.compile(r"^[A-Za-z0-9._@-]{3,50}$")


# --- each project its own two accounts ------------------------------------------------------------------------------


def test_each_project_tried_has_its_own_two_accounts_and_keeps_them():
    legal_watch = accounts.for_project("nex-legal-watch")

    assert legal_watch.usernames == ["skusac-nex-legal-watch", "skusac-nex-legal-watch-pouzivatel"]
    assert [(a.role, a.mail_name) for a in legal_watch] == [("admin", "skusac"), ("user", "skusac-pouzivatel")]
    assert accounts.for_project("nex-legal-watch") == legal_watch, "the same project, the same accounts every run"
    assert not set(legal_watch.usernames) & set(accounts.for_project("nex-knowledge").usernames)


def test_a_project_whose_name_would_not_fit_keeps_to_the_templates_rule_and_stays_told_apart():
    long_a, long_b = "nex-" + "a" * 60 + "-one", "nex-" + "a" * 60 + "-two"

    names = [*accounts.for_project(long_a).usernames, *accounts.for_project(long_b).usernames]

    assert all(TEMPLATE_USERNAME.fullmatch(name) for name in names), names
    assert len(set(names)) == 4, "two projects alike in their first letters still have accounts of their own"
    assert all(TEMPLATE_USERNAME.fullmatch(n) for n in accounts.for_project("nex-team-calendar").usernames)


# --- the passwords of one run leave another run's alone ------------------------------------------------------------


@pytest.fixture
def nex_manager(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """The customer's UAT NEX Manager as its kit keeps people: a password set for a username replaces the one before."""
    monkeypatch.setattr(accounts.uat_provisioner, "UAT_ROOT", tmp_path / "uat")
    folder = tmp_path / "uat" / "icc" / "nex-manager"
    folder.mkdir(parents=True)
    (folder / "docker-compose.yml").write_text(
        "services:\n  backend:\n    container_name: uat-icc-manager-backend\n", encoding="utf-8"
    )
    users: dict[str, str] = {}

    def program(container: str, payload: dict) -> str:
        for account in payload["accounts"]:
            users[account["username"]] = account["password"]
        names = [a["username"] for a in payload["accounts"]]
        return json.dumps({"ok": True, "accounts": names, "granted": 0, "ids": {n: f"id-{n}" for n in names}})

    monkeypatch.setattr(accounts, "_run_program", program)
    monkeypatch.setattr(deploy, "manager_urls", lambda db, env: {"icc": "https://uat-icc-manager.icc.sk"})
    return users


def _app(slug: str) -> Project:
    return Project(slug=slug, type="standard", auth_mode="token", frontend_port=None, web_port=None)


def test_two_apps_of_one_customer_starting_at_once_both_still_sign_in(nex_manager):
    """The run of NEX Archive starts after the run of NEX DualBook made its accounts: the DualBook run's passwords still
    open NEX Manager — before, the second run set new passwords under the first and every card after it failed."""
    customer = Customer(slug="icc", subdomain=None, name="ICC s.r.o.")

    dualbook = accounts.doors(None, customer, _app("nex-dualbook"))  # type: ignore[arg-type]
    archive = accounts.doors(None, customer, _app("nex-archive"))  # type: ignore[arg-type]

    for (door,) in (dualbook, archive):
        assert door.passwords and all(nex_manager[name] == p for name, p in door.passwords.items())
    assert set(dualbook[0].passwords) == set(accounts.for_project("nex-dualbook").usernames)
    assert set(archive[0].passwords) == set(accounts.for_project("nex-archive").usernames)


# --- the queue: who goes beside whom ---------------------------------------------------------------------------------


def _run_of(w: World, project: Project, status: str) -> SkusacRun:
    """A run of *project* at the world's installation (its customer row there, its version 1.0.0)."""
    customer = w.customer_of(project)
    version = w.db.scalar(select(Version).where(Version.project_id == project.id))
    run = SkusacRun(customer_id=customer.id, version_id=version.id, status=status, cards=["x"], steps=[])
    w.db.add(run)
    w.db.flush()
    return run


def _waits(w: World, run: SkusacRun) -> str:
    found = runner.queue(w.db)
    place = found.place_of(run.id)
    assert place is not None, "the run waits in the queue"
    return runner.wait_said(w.db, run, place[1], w.owner, found)


def _tried_waits(w: World) -> None:
    """The tried app's run (NEX Inbox 2.5.1) waits first in the queue — it has not started yet."""
    w.run.status, w.run.queue_position = QUEUED, 1
    w.db.flush()


def test_two_apps_of_one_customer_that_do_not_meet_go_together(new_world):  # noqa: F811
    w = new_world(NO_LINK)
    archive = _run_of(w, w.other, QUEUED)

    assert runner.queue(w.db).place_of(archive.id) == (1, None), "it starts beside NEX Inbox at once"
    assert _waits(w, archive) == runner.STARTS_NOW


def test_four_independent_apps_and_their_dependants_at_one_customer(new_world):  # noqa: F811
    """The Director's measure: NEX Archive, NEX Team Calendar, NEX DualBook and NEX Knowledge go at once; an app reading
    NEX Knowledge waits only for it."""
    w = new_world(NO_LINK)
    w.run.status = RUN_DONE
    calendar = w._app("NEX Team Calendar")
    going = [_run_of(w, p, QUEUED) for p in (w.other, calendar, w.dualbook, w.knowledge)]
    for place, run in enumerate(going, 1):
        run.queue_position = place
    w.run.status, w.run.queue_position = QUEUED, 5  # NEX Inbox reads NEX Knowledge — last in the queue
    w.reads_knowledge()
    w.db.flush()

    found = runner.queue(w.db)

    assert [found.place_of(run.id)[1] for run in going] == [None] * 4
    assert _waits(w, w.run) == "čaká — beží NEX Knowledge 1.0.0, z ktorej NEX Inbox číta"


def test_a_run_of_an_app_that_reads_nex_knowledge_waits_for_its_run_and_says_why(world):  # noqa: F811
    w = world
    w.reads_knowledge()
    _run_of(w, w.knowledge, RUNNING)
    _tried_waits(w)

    assert _waits(w, w.run) == "čaká — beží NEX Knowledge 1.0.0, z ktorej NEX Inbox číta"


def test_a_run_of_nex_knowledge_waits_for_a_run_of_an_app_that_reads_it(world):  # noqa: F811
    w = world
    w.reads_knowledge()
    knowledge = _run_of(w, w.knowledge, QUEUED)

    assert _waits(w, knowledge) == "čaká — beží NEX Inbox 2.5.1, ktorá číta z NEX Knowledge"


def test_a_run_of_an_app_that_links_to_another_waits_for_its_run_both_ways(new_world):  # noqa: F811
    w = new_world(LINKS_TO_DUALBOOK["app-url"])
    dualbook = _run_of(w, w.dualbook, QUEUED)

    assert _waits(w, dualbook) == "čaká — beží NEX Inbox 2.5.1, ktorá sa pripája na NEX DualBook"

    dualbook.status = RUNNING
    _tried_waits(w)
    assert _waits(w, w.run) == "čaká — beží NEX DualBook 1.0.0, na ktorú sa NEX Inbox pripája"


def test_a_run_of_nex_manager_waits_for_every_run_of_the_customer_and_every_run_for_it(world):  # noqa: F811
    w = world
    manager = _run_of(w, w.manager, QUEUED)

    assert _waits(w, manager) == "čaká — beží NEX Inbox 2.5.1, ktorá sa prihlasuje cez NEX Manager"

    manager.status = RUNNING
    _tried_waits(w)
    assert _waits(w, w.run) == "čaká — beží NEX Manager 1.0.0, cez ktorú sa NEX Inbox prihlasuje"


def test_runs_let_in_by_one_look_count_as_going():
    """Two waiting runs of apps that meet: the first goes, the second waits for it — not both at once."""
    first = runner.Seat(uuid.uuid4(), "icc", "nex-legal-watch", {"nex-knowledge": runner.MEETS_KNOWLEDGE})
    second = runner.Seat(uuid.uuid4(), "icc", "nex-knowledge")
    beside = runner.Seat(uuid.uuid4(), "icc", "nex-archive")

    waits = runner.plan([], [first, second, beside], 8, lambda seat: None)

    assert waits == {
        first.run_id: None,
        second.run_id: runner.Wait("customer", blocker=first.run_id, why=runner.MEETS_KNOWLEDGE, depends=False),
        beside.run_id: None,
    }


def test_the_same_app_or_another_installation():
    here = runner.Seat(uuid.uuid4(), "icc", "nex-archive")

    assert runner.meets(runner.Seat(uuid.uuid4(), "icc", "nex-archive"), here) == (runner.SAME_APP, True)
    elsewhere = runner.Seat(uuid.uuid4(), "mager", "nex-legal-watch", {"nex-archive": runner.MEETS_LINK})
    assert runner.meets(elsewhere, here) is None


# --- a deploy among several runs going at one customer ----------------------------------------------------------------


def test_a_deploy_names_the_run_it_would_cut_off_among_the_runs_going_there(new_world):  # noqa: F811
    w = new_world(NO_LINK)
    archive = _run_of(w, w.other, RUNNING)
    archive.cards, archive.current = ["Archív"], "Archív"
    w.db.flush()

    at_archive = w.db.scalar(select(Customer).where(Customer.project_id == w.other.id))
    said = runner.deploy_would_interrupt(w.db, at_archive, w.other, w.owner)

    assert said == runner.DEPLOY_WOULD_INTERRUPT.format(
        what="NEX Archive 1.0.0", customer="MÁGERSTAV s.r.o.", card=runner._card_said(w.db, archive)
    )
    assert "NEX Inbox 2.5.1" in runner.deploy_would_interrupt(w.db, w.customer, w.tried, w.owner)
    at_dualbook = w.customer_of(w.dualbook)
    assert runner.deploy_would_interrupt(w.db, at_dualbook, w.dualbook, w.owner) is None
    assert [run.id for run, _seat in runner.trying_at(w.db, w.customer)] == [w.run.id, archive.id]
