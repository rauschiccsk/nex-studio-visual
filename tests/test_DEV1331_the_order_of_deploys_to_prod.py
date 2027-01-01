"""DEV-1331 — after the acceptance the Sprievodca leads through the order of the deploys to PROD, the deploy and the
checks tried at it, to „Hotovo — verzia je v PROD“.

Director 01.01.2027: „Po akceptácii Sprievodca vedie cez poradie nasadení (čo musí byť v PROD skôr, napr. prepojená
aplikácia), nasadenie do PROD a skúšky pri nasadení až po ‚Hotovo — verzia je v PROD‘.“ The real case, MÁGERSTAV s.r.o.
on 30.12.2026: NEX Finance 1.0.0 accepted and needing NEX DualBook in PROD (``# @app-url required: nex-dualbook``),
which ran nowhere there; NEX Inbox 2.5.3 running in PROD with its link to NEX DualBook empty (``# @app-url:
nex-dualbook`` — not required, filled only at a deploy). The contracts below have the shape of the real ones.
"""

from __future__ import annotations

import subprocess
import uuid
from dataclasses import replace
from pathlib import Path

import pytest

from backend.db.models.customers import Customer
from backend.db.models.deploy import DeployEvent
from backend.db.models.journeys import KIND_CHANGE_APP
from backend.db.models.projects import Project
from backend.schemas.version import VersionCreate
from backend.services import claude_agent, journeys, prod_order
from backend.services import version as version_service
from backend.services.journeys import Facts, derive
from backend.services.prod_order import AFTER, AGAIN, FIRST, MISSING, THIS, Installation, Need, plan
from tests.test_ideas_talk_without_a_project import _user

CUSTOMER = "MÁGERSTAV s.r.o."

#: What runs and waits at MÁGERSTAV s.r.o. on 30.12.2026, once NEX DualBook 0.9.3 was accepted.
DUALBOOK = Installation(app="nex-dualbook", name="NEX DualBook", waiting="0.9.3")
INBOX = Installation(
    app="nex-inbox",
    name="NEX Inbox",
    running="2.5.3",
    running_links=frozenset({"nex-dualbook"}),
    deployed_seq=40,
    since_seq=10,
)
FINANCE = Installation(
    app="nex-finance", name="NEX Finance", waiting="1.0.0", waiting_needs=(Need(app="nex-dualbook", required=True),)
)
MAGERSTAV = {i.app: i for i in (DUALBOOK, INBOX, FINANCE)}


def _steps(order) -> list[tuple]:
    return [(s.app, s.version, s.kind, s.ready) for s in order.steps]


# ── the rule ─────────────────────────────────────────────────────────────────────────────────────────────────────────


def test_nex_dualbook_goes_first_then_nex_inbox_again_then_nex_finance():
    order = plan(MAGERSTAV, "nex-dualbook", CUSTOMER)

    assert _steps(order) == [
        ("nex-dualbook", "0.9.3", THIS, True),
        ("nex-inbox", "2.5.3", AGAIN, False),
        ("nex-finance", "1.0.0", AFTER, False),
    ]
    assert order.sentence == (
        "Najprv NEX DualBook 0.9.3 do PROD u MÁGERSTAV s.r.o., potom NEX Inbox 2.5.3 znova, potom NEX Finance 1.0.0."
    )
    assert (order.ready, order.next_step.app) == (True, "nex-dualbook")
    assert [s.reason for s in order.steps[1:]] == [
        "V PROD beží bez prepojenia na NEX DualBook — NEX Studio Visual ho doplní, keď ju nasadíš znova po NEX "
        "DualBook.",
        "Čaká na NEX DualBook v PROD.",
    ]


def test_nex_finance_waits_for_nex_dualbook():
    order = plan(MAGERSTAV, "nex-finance", CUSTOMER)

    assert _steps(order) == [
        ("nex-dualbook", "0.9.3", FIRST, True),
        ("nex-finance", "1.0.0", THIS, False),
        ("nex-inbox", "2.5.3", AGAIN, False),
    ]
    assert order.steps[0].reason == "NEX Finance 1.0.0 ju potrebuje v PROD skôr — bez nej sa nenasadí."
    assert (order.ready, order.next_step.app) == (False, "nex-dualbook")
    assert order.sentence.startswith("Najprv NEX DualBook 0.9.3 do PROD u MÁGERSTAV s.r.o., potom NEX Finance 1.0.0")


def test_once_nex_dualbook_runs_in_prod_nex_inbox_goes_again_and_then_nothing_is_left():
    running = {
        **MAGERSTAV,
        "nex-dualbook": replace(DUALBOOK, running="0.9.3", waiting=None, since_seq=50, deployed_seq=50),
    }

    order = plan(running, "nex-dualbook", CUSTOMER)

    assert _steps(order) == [("nex-inbox", "2.5.3", AGAIN, True)], "NEX Finance no longer waits for this one"
    assert order.sentence == "Nasaď NEX Inbox 2.5.3 znova do PROD u MÁGERSTAV s.r.o."
    redeployed = {**running, "nex-inbox": replace(INBOX, deployed_seq=60)}
    assert plan(redeployed, "nex-dualbook", CUSTOMER).steps == ()
    assert plan(redeployed, "nex-dualbook", CUSTOMER).sentence == ""
    assert plan(running, "nex-finance", CUSTOMER).ready is True


def test_an_upgrade_of_an_app_already_linked_sends_nobody_again():
    linked = {**MAGERSTAV, "nex-dualbook": replace(DUALBOOK, running="0.9.2", since_seq=5, deployed_seq=30)}

    assert _steps(plan(linked, "nex-dualbook", CUSTOMER)) == [("nex-dualbook", "0.9.3", THIS, True)]


def test_a_required_app_nothing_accepted_can_give_is_accepted_in_uat_first():
    nothing = {**MAGERSTAV, "nex-dualbook": replace(DUALBOOK, waiting=None)}

    order = plan(nothing, "nex-finance", CUSTOMER)

    assert _steps(order) == [("nex-dualbook", None, MISSING, False), ("nex-finance", "1.0.0", THIS, False)]
    assert order.sentence == "Najprv akceptuj v UAT NEX DualBook u MÁGERSTAV s.r.o., potom NEX Finance 1.0.0 do PROD."
    assert order.steps[0].reason == (
        "NEX Finance 1.0.0 potrebuje NEX DualBook v PROD, ale u zákazníka MÁGERSTAV s.r.o. nie je taká verzia "
        "akceptovaná — vyskúšaj ju a akceptuj v UAT."
    )


def test_a_card_needs_the_app_in_its_version_at_least():
    """NEX Inbox 2.1.0: „Predpoklad: NEX DualBook 0.5.0“ — 0.4.0 accepted does not do, 0.5.0 running does."""
    inbox = replace(INBOX, running="2.0.1", waiting="2.1.0", waiting_needs=(Need("nex-dualbook", "0.5.0", card=True),))
    older = {"nex-inbox": inbox, "nex-dualbook": replace(DUALBOOK, waiting="0.4.0")}

    order = plan(older, "nex-inbox", CUSTOMER)

    assert _steps(order) == [("nex-dualbook", "0.5.0", MISSING, False), ("nex-inbox", "2.1.0", THIS, False)]
    assert order.sentence.startswith("Najprv akceptuj v UAT NEX DualBook 0.5.0 alebo novšiu u MÁGERSTAV s.r.o.")
    runs = {"nex-inbox": inbox, "nex-dualbook": replace(DUALBOOK, running="0.5.0", waiting=None, since_seq=1)}
    assert _steps(plan(runs, "nex-inbox", CUSTOMER)) == [("nex-inbox", "2.1.0", THIS, True)]
    newer = {"nex-inbox": inbox, "nex-dualbook": replace(DUALBOOK, waiting="0.6.0")}
    assert plan(newer, "nex-inbox", CUSTOMER).steps[0].reason == (
        "NEX Inbox 2.1.0 ju potrebuje aspoň vo verzii 0.5.0 — tak to chce jej návod na skúšku."
    )


def test_an_optional_link_to_an_app_that_is_nowhere_waits_for_nothing():
    inbox = replace(INBOX, running=None, waiting="2.5.3", waiting_needs=(Need("nex-dualbook", required=False),))

    assert _steps(
        plan({"nex-inbox": inbox, "nex-dualbook": replace(DUALBOOK, waiting=None)}, "nex-inbox", CUSTOMER)
    ) == [("nex-inbox", "2.5.3", THIS, True)]
    order = plan({"nex-inbox": inbox, "nex-dualbook": DUALBOOK}, "nex-inbox", CUSTOMER)
    assert _steps(order) == [("nex-dualbook", "0.9.3", FIRST, True), ("nex-inbox", "2.5.3", THIS, False)]
    assert order.steps[0].reason.startswith("NEX Inbox 2.5.3 sa na ňu prepája")


def test_apps_needing_each_other_do_not_loop():
    a = Installation(app="a", name="A", waiting="1.0.0", waiting_needs=(Need("b"),))
    b = Installation(app="b", name="B", waiting="1.0.0", waiting_needs=(Need("a"),))

    assert [s.app for s in plan({"a": a, "b": b}, "a", CUSTOMER).steps] == ["b", "a"]


# ── the journey after the acceptance ─────────────────────────────────────────────────────────────────────────────────

ACCEPTED = Facts(
    kind=KIND_CHANGE_APP,
    project_slug="nex-finance",
    project_name="NEX Finance",
    version_id=uuid.uuid4(),
    version_number="1.0.0",
    version_status="done",
    uat_deployed=True,
    accepted=True,
)


def test_the_journey_stands_on_the_order_while_something_must_go_to_prod_first():
    view = derive(replace(ACCEPTED, prod_orders=(plan(MAGERSTAV, "nex-finance", CUSTOMER),)))

    assert (view.current, view.sentence) == ("poradie", plan(MAGERSTAV, "nex-finance", CUSTOMER).sentence)
    assert (view.target.path, view.target.project_slug, view.target.label) == (
        "/prod",
        "nex-dualbook",
        "Otvoriť PROD NEX DualBook",
    )
    assert [s.label for s in view.steps[-4:]] == ["UAT", "Poradie nasadení", "PROD", "Skúšky pri nasadení"]


def test_a_version_that_may_go_is_deployed_with_the_order_said():
    dualbook = replace(ACCEPTED, project_slug="nex-dualbook", project_name="NEX DualBook", version_number="0.9.3")

    view = derive(replace(dualbook, prod_orders=(plan(MAGERSTAV, "nex-dualbook", CUSTOMER),), at_deploy=("Záloha",)))

    assert (view.current, view.target.path, view.target.project_slug) == ("prod", "/prod", "nex-dualbook")
    assert view.sentence == (
        "Verzia je akceptovaná — nasaď ju do PROD. Najprv NEX DualBook 0.9.3 do PROD u MÁGERSTAV s.r.o., potom NEX "
        "Inbox 2.5.3 znova, potom NEX Finance 1.0.0. " + journeys.AT_DEPLOY_BEFORE
    )


def test_in_prod_it_sends_the_unlinked_app_again_then_the_checks_then_it_is_done():
    dualbook = replace(
        ACCEPTED, project_slug="nex-dualbook", project_name="NEX DualBook", version_number="0.9.3", prod_deployed=True
    )
    running = {
        **MAGERSTAV,
        "nex-dualbook": replace(DUALBOOK, running="0.9.3", waiting=None, since_seq=50, deployed_seq=50),
    }

    again = derive(
        replace(dualbook, prod_orders=(plan(running, "nex-dualbook", CUSTOMER),), at_deploy_open=("Záloha",))
    )
    checks = derive(replace(dualbook, at_deploy=("Záloha",), at_deploy_open=("Záloha",)))
    done = derive(replace(dualbook, at_deploy=("Záloha",)))

    assert (again.current, again.target.project_slug, again.finished) == ("prod", "nex-inbox", False)
    assert again.sentence == (
        "Verzia 0.9.3 je v PROD — teraz nasaď znova NEX Inbox 2.5.3 u zákazníka MÁGERSTAV s.r.o.: prepojenie na NEX "
        "DualBook doplní NEX Studio Visual len pri nasadení."
    )
    assert (checks.current, checks.finished) == ("skusky", False)
    assert checks.sentence.endswith("a zapíš výsledok: „Záloha“.")
    assert (done.current, done.finished, done.sentence) == (None, True, "Hotovo — verzia 0.9.3 je v PROD.")


def test_in_prod_it_sends_again_only_what_its_own_app_left_unlinked():
    """NEX Finance is in PROD at one customer; at another its order still sends NEX Inbox again after NEX DualBook —
    that redeploy is NEX DualBook's, not this journey's."""
    finance = replace(ACCEPTED, prod_deployed=True, prod_orders=(plan(MAGERSTAV, "nex-finance", CUSTOMER),))

    view = derive(finance)

    assert (view.finished, view.sentence) == (True, "Hotovo — verzia 1.0.0 je v PROD.")


def test_a_version_a_newer_one_replaced_in_prod_ends_its_journey():
    view = derive(replace(ACCEPTED, version_number="0.9.0", version_status="planned", prod_newer="1.0.0"))

    assert (view.finished, view.waits, view.target) == (True, None, None)
    assert view.sentence == "V PROD beží novšia verzia 1.0.0 — verzia 0.9.0 tam už nepôjde, cesta sa končí."


# ── read from the records ────────────────────────────────────────────────────────────────────────────────────────────

INBOX_CONTRACT = """# === NEX DualBook (v2.0.0) — handing invoices over to the accounting ===
# @app-url: nex-dualbook
NEX_DUALBOOK_URL=
# @app-secret: nex-dualbook NEX_INBOX_API_KEY
NEX_DUALBOOK_API_KEY=
"""
FINANCE_CONTRACT = """# --- NEX DualBook — the interface for NEX Finance (read only) ---
# @app-url required: nex-dualbook
NEX_DUALBOOK_BASE_URL=
# @app-secret required: nex-dualbook NEX_FINANCE_API_KEY
NEX_DUALBOOK_API_KEY=
"""
FINANCE_GUIDE = """# NEX Finance 1.0.0 — skúška v UAT

## Prehľad DPH z NEX DualBook
Obrazovka: Prehľad
1. Otvorte Prehľad.
Očakávané: Prehľad ukazuje DPH.
Predpoklad: NEX DualBook 0.9.0
"""


def _repo(root: Path, slug: str, files: dict[str, str], tag: str) -> None:
    repo = root / slug
    repo.mkdir()
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    files = {"README.md": slug, **files}
    for path, content in files.items():
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_text(content, encoding="utf-8")
    for args in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "v"], ["tag", tag]):
        subprocess.run(["git", "-C", str(repo), *args], check=True, env={**env, "PATH": "/usr/bin:/bin"})


@pytest.fixture
def magerstav(db_session, tmp_path, monkeypatch):
    """The three apps at MÁGERSTAV s.r.o., their repositories tagged with the versions the records name."""
    monkeypatch.setattr(claude_agent, "PROJECTS_ROOT", tmp_path)
    monkeypatch.setattr(version_service, "_PROJECTS_ROOT", tmp_path)
    _repo(tmp_path, "nex-dualbook", {}, "v0.9.3")
    _repo(tmp_path, "nex-inbox", {".env.example": INBOX_CONTRACT}, "v2.5.3")
    _repo(
        tmp_path,
        "nex-finance",
        {".env.example": FINANCE_CONTRACT, "docs/specs/versions/v1.0.0/UAT_SKUSKA.md": FINANCE_GUIDE},
        "v1.0.0",
    )
    owner = _user(db_session)
    world: dict = {"db": db_session}
    for slug, name, number in (
        ("nex-dualbook", "NEX DualBook", "0.9.3"),
        ("nex-inbox", "NEX Inbox", "2.5.3"),
        ("nex-finance", "NEX Finance", "1.0.0"),
    ):
        project = Project(
            name=name, slug=slug, type="standard", auth_mode="password", description="d", created_by=owner.id
        )
        db_session.add(project)
        db_session.flush()
        customer = Customer(project_id=project.id, name=CUSTOMER, slug="magerstav", subdomain="magerstav")
        db_session.add(customer)
        version = version_service.create(db_session, project.id, VersionCreate(version_number=number), owner.id)
        version.status = "done"
        db_session.flush()
        world[slug] = (project, customer, version)
    _event(world, "nex-inbox", "prod", "deploy")
    for slug in ("nex-dualbook", "nex-finance"):
        _event(world, slug, "uat", "deploy")
        _event(world, slug, "uat", "accept")
    return world


def _event(world, slug: str, environment: str, kind: str) -> None:
    project, customer, version = world[slug]
    world["db"].add(
        DeployEvent(
            customer_id=customer.id,
            project_id=project.id,
            version_number=version.version_number,
            environment=environment,
            event_type=kind,
            status="ok",
        )
    )
    world["db"].flush()


def _view(world, slug: str):
    _project, _customer, version = world[slug]
    return journeys.view_of(world["db"], journeys.journey_for_version(world["db"], version.id))


def test_the_order_is_read_from_the_contracts_and_the_deploys(magerstav):
    db = magerstav["db"]
    project, customer, version = magerstav["nex-dualbook"]

    order = prod_order.order_at(db, project, version, customer)

    assert _steps(order) == [
        ("nex-dualbook", "0.9.3", THIS, True),
        ("nex-inbox", "2.5.3", AGAIN, False),
        ("nex-finance", "1.0.0", AFTER, False),
    ]
    finance, finance_customer, finance_version = magerstav["nex-finance"]
    assert prod_order.needs_of(db, finance, finance_version, {"nex dualbook": "nex-dualbook"}) == (
        Need("nex-dualbook", required=True),
        Need("nex-dualbook", least="0.9.0", card=True),
    )
    assert [o.customer for o in prod_order.orders_of(db, finance, finance_version)] == [CUSTOMER]


def test_the_journeys_lead_the_three_apps_to_prod_in_their_order(magerstav):
    assert (_view(magerstav, "nex-finance").current, _view(magerstav, "nex-finance").target.project_slug) == (
        "poradie",
        "nex-dualbook",
    )
    assert _view(magerstav, "nex-dualbook").current == "prod"

    _event(magerstav, "nex-dualbook", "prod", "deploy")

    again = _view(magerstav, "nex-dualbook")
    assert (again.current, again.target.project_slug) == ("prod", "nex-inbox")
    assert _view(magerstav, "nex-finance").current == "prod"

    _event(magerstav, "nex-inbox", "prod", "deploy")

    done = _view(magerstav, "nex-dualbook")
    assert (done.finished, done.sentence) == (True, "Hotovo — verzia 0.9.3 je v PROD.")
