"""DEV-655 — a customer's first UAT tries every version no customer of the app has tried yet.

07.12.2026, the UAT of three apps working together at MÁGERSTAV: NEX DualBook (4 versions, the guide of 0.1.0 alone 46
changes) and NEX Finance (2 versions, 17 + 3 changes) were never accepted by anybody, yet a customer with nothing
accepted and nothing on PROD tried the version on UAT alone (DEV-247, point 3) — 3 changes of 0.2.2, the app's 69
untried. That exception kept a new customer of NEX Inbox (20 versions) from twenty old walkthroughs; it still does.
Director, on trying everything no customer of the app has tried: „Súhlasím, implementuj.“

Pinned: a customer with an acceptance or a PROD version of its own counts from its own (DEV-247, unchanged); one with
neither counts from the newest version any customer of the same project accepted or runs on PROD (exclusive); when no
customer has either, from the first finished version. Always up to the version on UAT (inclusive), oldest first,
finished builds only.
"""

from __future__ import annotations

from backend.db.models.deploy import DeployEvent
from backend.db.models.versions import Version
from backend.services import deploy as deploy_service
from tests.test_deploy_service import _make_customer, _make_project, _make_user
from tests.test_orchestrator_v2_vizual import _seed_state


def _versions(db_session, project, finished=("0.1.0", "0.2.0", "0.2.1", "0.2.2", "0.3.0"), unfinished=()):
    for number in (*finished, *unfinished):
        version = Version(project_id=project.id, version_number=number, name="dev")
        db_session.add(version)
        db_session.flush()
        _seed_state(db_session, version.id, stage="done" if number in finished else "programovanie", actor="ai_agent")
    db_session.flush()


def _world(db_session, **versions):
    user = _make_user(db_session)
    project = _make_project(db_session, user=user)
    mager = _make_customer(db_session, project, slug="mager", subdomain="mager")
    icc = _make_customer(db_session, project, slug="icc", subdomain="icc")
    _versions(db_session, project, **versions)
    return project, mager, icc, user


def _event(db_session, project, customer, user, version, environment, event_type="deploy"):
    db_session.add(
        DeployEvent(
            customer_id=customer.id,
            project_id=project.id,
            version_number=version,
            environment=environment,
            event_type=event_type,
            status="ok",
            actor_id=user.id,
            detail="",
        )
    )
    db_session.flush()


def _to_test(db_session, project, customer):
    return deploy_service.uat_versions_to_test(db_session, project, customer.id)


def test_an_app_nobody_has_accepted_is_tried_whole(db_session) -> None:
    """NEX DualBook at MÁGERSTAV: UAT also at ICC, never accepted anywhere — every finished version is to try."""
    project, mager, icc, user = _world(db_session)
    _event(db_session, project, icc, user, "0.2.2", "uat")
    _event(db_session, project, mager, user, "0.3.0", "uat")

    assert _to_test(db_session, project, mager) == ["0.1.0", "0.2.0", "0.2.1", "0.2.2", "0.3.0"]


def test_a_new_customer_starts_after_what_another_customer_accepted(db_session) -> None:
    """NEX Inbox at a new customer: the versions MÁGERSTAV accepted were tried; the ones after them were not."""
    project, mager, icc, user = _world(db_session)
    _event(db_session, project, mager, user, "0.2.0", "uat", event_type="accept")
    _event(db_session, project, icc, user, "0.3.0", "uat")

    assert _to_test(db_session, project, icc) == ["0.2.1", "0.2.2", "0.3.0"]


def test_a_new_customer_starts_after_what_another_customer_runs_on_prod(db_session) -> None:
    project, mager, icc, user = _world(db_session)
    _event(db_session, project, mager, user, "0.2.2", "prod")
    _event(db_session, project, icc, user, "0.3.0", "uat")

    assert _to_test(db_session, project, icc) == ["0.3.0"]


def test_the_newest_of_what_the_others_accepted_or_run_counts(db_session) -> None:
    user = _make_user(db_session)
    project = _make_project(db_session, user=user)
    first = _make_customer(db_session, project, slug="first", subdomain="first")
    second = _make_customer(db_session, project, slug="second", subdomain="second")
    new = _make_customer(db_session, project, slug="new", subdomain="new")
    _versions(db_session, project)
    _event(db_session, project, first, user, "0.1.0", "prod")
    _event(db_session, project, second, user, "0.2.1", "uat", event_type="accept")
    _event(db_session, project, new, user, "0.3.0", "uat")

    assert _to_test(db_session, project, new) == ["0.2.2", "0.3.0"]


def test_a_customer_with_its_own_acceptance_counts_from_its_own(db_session) -> None:
    """DEV-247 stays: what another customer accepted later does not cut the versions this one never tried."""
    project, mager, icc, user = _world(db_session)
    _event(db_session, project, mager, user, "0.1.0", "uat", event_type="accept")
    _event(db_session, project, icc, user, "0.2.2", "uat", event_type="accept")
    _event(db_session, project, mager, user, "0.3.0", "uat")

    assert _to_test(db_session, project, mager) == ["0.2.0", "0.2.1", "0.2.2", "0.3.0"]


def test_another_project_customers_do_not_count(db_session) -> None:
    project, mager, _icc, user = _world(db_session)
    other = _make_project(db_session, user=user)
    elsewhere = _make_customer(db_session, other, slug="mager", subdomain="mager")
    _versions(db_session, other)
    _event(db_session, other, elsewhere, user, "0.2.2", "uat", event_type="accept")
    _event(db_session, project, mager, user, "0.3.0", "uat")

    assert _to_test(db_session, project, mager) == ["0.1.0", "0.2.0", "0.2.1", "0.2.2", "0.3.0"]


def test_an_unfinished_build_is_not_tried_on_a_first_uat_either(db_session) -> None:
    project, mager, _icc, user = _world(db_session, unfinished=("0.2.3",))
    _event(db_session, project, mager, user, "0.3.0", "uat")

    assert _to_test(db_session, project, mager) == ["0.1.0", "0.2.0", "0.2.1", "0.2.2", "0.3.0"]


def test_another_customer_ahead_of_this_uat_leaves_the_version_on_uat_alone(db_session) -> None:
    project, mager, icc, user = _world(db_session)
    _event(db_session, project, icc, user, "0.3.0", "uat", event_type="accept")
    _event(db_session, project, mager, user, "0.2.0", "uat")

    assert _to_test(db_session, project, mager) == ["0.2.0"]


def test_the_matrix_row_carries_the_whole_app(db_session) -> None:
    project, mager, _icc, user = _world(db_session)
    _event(db_session, project, mager, user, "0.3.0", "uat")

    row = next(r for r in deploy_service.build_matrix(db_session, project)["rows"] if r["customer_id"] == mager.id)

    assert row["uat_versions_to_test"] == ["0.1.0", "0.2.0", "0.2.1", "0.2.2", "0.3.0"]
