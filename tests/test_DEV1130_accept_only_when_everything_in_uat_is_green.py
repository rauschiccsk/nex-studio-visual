"""DEV-1130 — „Akceptovať“ only when every card to try in UAT is „Vyskúšané“ (one green at another customer counts when
it is the same for all, DEV-634; a card tried at the deployment to PROD does not count, DEV-1124), refused by the
acceptance route too and greyed with a sentence; and the strip says why the deploy to PROD cannot go instead of „čaká
na nasadenie do PROD“.

30.12.2026 NEX Finance 1.0.0 at MÁGERSTAV: accepted with 3 cards „Nefunguje“, and the strip said „Akceptované · čaká na
nasadenie do PROD“ although the deploy to PROD needs NEX DualBook there (``# @app-url required: nex-dualbook``), which
runs nowhere at MÁGERSTAV. The Director's goal: „Našou úlohou odladiť kokpit a projekty tak, aby si vedel úplne všetko
pretestovať. Verzia bude pripravená na PROD ak je všetko zelené.“
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select

from backend.config.settings import settings
from backend.db.models.deploy import DeployEvent
from backend.db.models.projects import Project
from backend.db.models.uat_check import BROKEN, POSTPONED, TESTED
from backend.schemas.standing import STEP_PROD_DEPLOY
from backend.services import claude_agent, deploy_readiness, env_contract, release_note_writer, uat_checks
from backend.services import deploy as deploy_service
from tests.test_delivered_tokens_statement import _git, _write, project  # noqa: F401 — the fixture is used by name
from tests.test_DEV976_each_project_once_in_the_strip import _customers, _event, _owner, _tabs, _version
from tests.test_uat_checks import DETAIL, ISDOC, _put, _world, on_uat

NOT_ALL_GREEN = "Akceptovať sa dá, až keď sú v UAT všetky karty vyskúšané — zostáva {left} z 2: {what}."


def _accept(client, customer):
    return client.post(f"/api/v1/customers/{customer.id}/accept", json={"version_number": "0.2.0"})


def _accepted(db, customer) -> int:
    return db.execute(
        select(func.count(DeployEvent.id)).where(
            DeployEvent.customer_id == customer.id, DeployEvent.event_type == "accept"
        )
    ).scalar_one()


def _refusal(db, owner, customer):
    project_of = db.get(Project, customer.project_id)
    rows = deploy_service.build_matrix(db, project_of, owner)["rows"]
    return next(row for row in rows if row["customer_id"] == customer.id)["acceptance_refusal"]


# --- the acceptance ---------------------------------------------------------------------------------------------------


def test_a_version_with_a_card_not_working_or_not_tried_is_not_accepted_and_nothing_is_written(client, project):  # noqa: F811
    db, _owner, _version, customer, _other = _world(project)
    root = project[1]
    notes = release_note_writer.version_notes_dir(root, "0.2.0") / "RELEASE_NOTES.md"
    _write(root, str(notes.relative_to(root)), "## v0.2.0\n\n- Detail faktúry.\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "docs: notes 0.2.0")
    _put(client, customer, ISDOC, "broken", "Kód chýba.")
    head = _git(root, "rev-parse", "HEAD")

    refused = _accept(client, customer)

    assert (refused.status_code, refused.json()["detail"]) == (
        409,
        NOT_ALL_GREEN.format(left=2, what="nefunguje 1, neotestované 1"),
    )
    assert _accepted(db, customer) == 0
    # The acceptance of the first PROD would have renamed the version to 1.0.0 in its repository (DEV-449), which no
    # rollback of the database takes back — refused before it.
    assert _git(root, "rev-parse", "HEAD") == head
    assert notes.is_file()


def test_a_postponed_card_is_not_green_either(client, project):  # noqa: F811
    _db, _owner, _version, customer, _other = _world(project)
    _put(client, customer, DETAIL, "tested")
    _put(client, customer, ISDOC, "postponed", "Dodávateľ ešte neposlal ISDOC.")

    refused = _accept(client, customer)

    assert (refused.status_code, refused.json()["detail"]) == (409, NOT_ALL_GREEN.format(left=1, what="odložené 1"))


def test_with_every_card_green_it_is_accepted_and_a_card_green_at_another_customer_counts(client, project):  # noqa: F811
    db, _owner, _version, customer, other = _world(project)
    on_uat(db, other, "0.2.0")
    _put(client, other, DETAIL, "tested")  # the same for all — tried at ICC s.r.o.
    _put(client, customer, ISDOC, "tested")

    accepted = _accept(client, customer)

    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["detail"].startswith("UAT akceptované — PROD otvorené. Otestované 2 z 2.")
    assert _accepted(db, customer) == 1


def test_the_matrix_row_greys_akceptovat_with_the_same_sentence_until_everything_is_green(client, project):  # noqa: F811
    db, owner, _version, customer, _other = _world(project)
    assert _refusal(db, owner, customer) == NOT_ALL_GREEN.format(left=2, what="neotestované 2")

    _put(client, customer, DETAIL, "tested")
    _put(client, customer, ISDOC, "tested")
    assert _refusal(db, owner, customer) is None

    assert _accept(client, customer).status_code == 200
    assert _refusal(db, owner, customer) is None, "an accepted version has nothing to accept"


def test_a_version_accepted_before_greys_nothing(client, project):  # noqa: F811
    """Accepted before DEV-1130 with cards not green (NEX Finance 1.0.0 at MÁGERSTAV): nothing left to accept, nothing
    to grey — and the guide is not read for it."""
    db, owner, _version, customer, _other = _world(project)
    db.add(
        DeployEvent(
            customer_id=customer.id,
            project_id=customer.project_id,
            version_number="0.2.0",
            environment="uat",
            event_type="accept",
            status="ok",
        )
    )
    db.flush()

    assert _refusal(db, owner, customer) is None


def _check(item, status, from_customer=None):
    return uat_checks.Check(
        item, status, None, "Manažér", datetime(2026, 12, 30, tzinfo=timezone.utc), None, from_customer
    )


def test_the_refusal_names_every_kind_of_card_not_green():
    found = uat_checks.Progress(
        items=["a", "b", "c", "d", "e", "f"],
        checks={
            "a": _check("a", TESTED),
            "b": _check("b", BROKEN),
            "c": _check("c", POSTPONED),
            "d": _check("d", TESTED, from_customer="ICC s.r.o."),
        },
        waiting={"e": uat_checks.WAITS_FROM.format(day="1. 1. 2027")},
        at_deploy=["g"],
    )

    assert uat_checks.acceptance_refusal(found) == (
        "Akceptovať sa dá, až keď sú v UAT všetky karty vyskúšané — zostáva 4 z 6: "
        "nefunguje 1, odložené 1, teraz sa nedá 1, neotestované 1."
    )
    assert uat_checks.acceptance_refusal(uat_checks.Progress(items=["a"], checks=found.checks, at_deploy=["g"])) is None
    assert uat_checks.acceptance_refusal(uat_checks.Progress(at_deploy=["g"])) is None
    assert uat_checks.acceptance_refusal(None) is None


# --- the strip --------------------------------------------------------------------------------------------------------


def _finance(db, monkeypatch, tmp_path):
    """NEX Finance 1.0.0, needing NEX DualBook in the same environment, accepted in UAT at MÁGERSTAV s.r.o."""
    monkeypatch.setattr(claude_agent, "PROJECTS_ROOT", tmp_path)
    monkeypatch.setattr(settings, "credentials_storage_path", str(tmp_path / "creds"))
    owner = _owner(db)
    finance = Project(
        name="NEX Finance", slug=f"nex-finance-{uuid.uuid4().hex[:6]}", type="standard", auth_mode="password",
        description="", created_by=owner.id,
    )  # fmt: skip
    dualbook = Project(
        name="NEX DualBook", slug="nex-dualbook", type="standard", auth_mode="password", description="",
        created_by=owner.id,
    )  # fmt: skip
    db.add_all([finance, dualbook])
    db.flush()
    (tmp_path / finance.slug).mkdir()
    (tmp_path / finance.slug / ".env.example").write_text(
        "# @app-url required: nex-dualbook\nNEX_DUALBOOK_BASE_URL=\n", encoding="utf-8"
    )
    _version(db, finance, "1.0.0", 27)
    return db, owner, finance, dualbook


def _accepted_at(db, finance, *names):
    customers = _customers(db, finance, *names)
    for customer in customers:
        _event(db, customer, "1.0.0", "uat")
        _event(db, customer, "1.0.0", "uat", event_type="accept")
    return customers


def _runs_in_prod(db, dualbook, customer):
    [theirs] = _customers(db, dualbook, f"{customer.name} (DualBook)")
    theirs.slug = customer.slug
    db.flush()
    _event(db, theirs, "0.8.3", "prod")


def test_the_strip_says_the_app_the_deploy_to_prod_waits_for(db_session, monkeypatch, tmp_path):
    db, owner, finance, dualbook = _finance(db_session, monkeypatch, tmp_path)
    [mager] = _accepted_at(db, finance, "MÁGERSTAV s.r.o.")

    [tab] = _tabs(db, owner)
    assert (tab["step"], tab["prod_blocked"]) == (STEP_PROD_DEPLOY, "čaká na NEX DualBook v PROD")

    _runs_in_prod(db, dualbook, mager)
    [tab] = _tabs(db, owner)
    assert (tab["step"], tab["prod_blocked"]) == (STEP_PROD_DEPLOY, None)


def test_the_strip_names_each_customer_and_is_silent_when_one_of_them_can_go(db_session, monkeypatch, tmp_path):
    db, owner, finance, dualbook = _finance(db_session, monkeypatch, tmp_path)
    icc, mager = _accepted_at(db, finance, "ICC s.r.o.", "MÁGERSTAV s.r.o.")

    [tab] = _tabs(db, owner)
    assert tab["prod_blocked"] == (
        "ICC s.r.o.: čaká na NEX DualBook v PROD; MÁGERSTAV s.r.o.: čaká na NEX DualBook v PROD"
    )

    _runs_in_prod(db, dualbook, icc)
    [tab] = _tabs(db, owner)
    assert tab["prod_blocked"] is None


def test_in_short_names_the_apps_first_then_what_the_manazer_enters():
    setting = env_contract.Setting(
        key="CLAUDE_CODE_OAUTH_TOKEN", kind="customer_secret", required=True, label="Ročný kód Claude"
    )
    app = deploy_readiness.MissingApp(slug="nex-dualbook", name="NEX DualBook")

    assert deploy_readiness.in_short(deploy_readiness.Readiness(), environment="prod") is None
    assert (
        deploy_readiness.in_short(deploy_readiness.Readiness(settings=[setting], apps=[app]), environment="prod")
        == "čaká na NEX DualBook v PROD"
    )
    assert (
        deploy_readiness.in_short(
            deploy_readiness.Readiness(settings=[setting], admin_password=True), environment="prod"
        )
        == f"v PROD chýba {env_contract.ADMIN_PASSWORD_LABEL}; Ročný kód Claude"
    )
