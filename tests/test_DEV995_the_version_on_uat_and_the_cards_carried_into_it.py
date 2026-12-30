"""DEV-995 — the UAT test shows the cards of the version on UAT; of the earlier versions its UAT carries only the cards
that were not green when it came are carried into it, and wait to be tried again with it.

29.12.2026 the Director, NEX Knowledge 1.6.1 at ICC carried 1.2.0–1.6.0, their cards under each version's number:
„…ak ja nasadím verziu napríklad 1.6.0 tak ma už nezaujímajú nedokončené karty z verzie 1.2.0 … Ak po automatickom
testovaní zostanú nejaké nezelené karty, tie treba prenášať do ďaľšej verzie. Vždy ukazáť len karty poslednej nasadenej
verzie. Pre každú verziu chcem číslovať testovacie karty od 1.“ The plan he approved: a carried card starts in the new
version as „Čaká“ — the new version may have fixed it — and its earlier result stays as its history.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from backend.db.models.customers import Customer
from backend.db.models.deploy import DeployEvent
from backend.db.models.skusac import TESTED as SKUSAC_TESTED
from backend.db.models.skusac import SkusacResult, SkusacRun
from backend.db.models.uat_check import BROKEN, TESTED, UatCheck
from backend.services import deploy, uat_checks, uat_guide
from backend.services.skusac import runner
from tests.test_delivered_tokens_statement import _as, _git, _write, project  # noqa: F401 — the fixture is used by name
from tests.test_uat_shows_what_to_try import GUIDE, _verified

DETAIL = "Detail faktúry v Chrome 109"
ISDOC = "Objednávkový kód z ISDOC"
EXPORT = "Export do CSV"
#: When 0.3.0 came to MÁGERSTAV's UAT.
ARRIVED = datetime(2026, 12, 29, 9, 0, tzinfo=timezone.utc)
BEFORE = ARRIVED - timedelta(days=1)
AFTER = ARRIVED + timedelta(hours=1)


def _deployed(db, customer, version, at, event_type="deploy"):
    db.add(
        DeployEvent(
            customer_id=customer.id,
            project_id=customer.project_id,
            version_number=version,
            environment="uat",
            event_type=event_type,
            status="ok",
            finished_at=at,
        )
    )
    db.flush()


def _world(project):  # noqa: F811
    """MÁGERSTAV accepted 0.1.1, tried 0.2.0 on its UAT; then 0.3.0 came, carrying the never-accepted 0.2.0."""
    db, root, owner, v010, _v011, _d010, _d011 = project
    _write(root, uat_guide.relative_path("0.2.0"), GUIDE)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "feat: 0.2.0")
    v020 = _verified(db, v010.project_id, "0.2.0", _git(root, "rev-parse", "HEAD").strip())
    _write(root, uat_guide.relative_path("0.3.0"), f"# Návod na skúšku v UAT\n\n## {EXPORT}\n1. Klikni Export.\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "feat: 0.3.0")
    v030 = _verified(db, v010.project_id, "0.3.0", _git(root, "rev-parse", "HEAD").strip())
    customer = Customer(project_id=v010.project_id, name="MÁGERSTAV", slug="magerstav")
    db.add(customer)
    db.flush()
    _deployed(db, customer, "0.1.1", BEFORE - timedelta(days=9), "accept")
    _deployed(db, customer, "0.2.0", BEFORE - timedelta(days=2))
    _deployed(db, customer, "0.3.0", ARRIVED)
    _as(db, owner)
    return db, customer, v020, v030


def _record(db, customer, version, item, status, at, note=None):
    db.add(UatCheck(customer_id=customer.id, version_id=version.id, item=item, status=status, note=note, updated_at=at))
    db.flush()


def _get(client, customer, version):
    answer = client.get(f"/api/v1/customers/{customer.id}/uat-checks", params={"version": version})
    assert answer.status_code == 200, answer.text
    return answer.json()


def test_an_earlier_version_carries_only_its_cards_that_were_not_green_when_the_newer_came(client, project):  # noqa: F811
    db, customer, v020, _v030 = _world(project)
    _record(db, customer, v020, DETAIL, TESTED, BEFORE)
    _record(db, customer, v020, ISDOC, BROKEN, BEFORE, note="Kód chýba.")

    found = _get(client, customer, "0.2.0")

    assert found["items"] == [ISDOC]
    assert (found["tested"], found["total"], found["untested"], found["broken"]) == (0, 1, [ISDOC], [])
    assert found["checks"] == []
    assert [(c["item"], c["status"], c["note"]) for c in found["previous"]] == [(ISDOC, BROKEN, "Kód chýba.")]


def test_a_carried_card_tried_again_with_the_newer_version_has_its_new_result(client, project):  # noqa: F811
    db, customer, v020, _v030 = _world(project)
    _record(db, customer, v020, DETAIL, TESTED, BEFORE)
    _record(db, customer, v020, ISDOC, TESTED, AFTER)

    found = _get(client, customer, "0.2.0")

    assert found["items"] == [ISDOC]
    assert [(c["item"], c["status"]) for c in found["checks"]] == [(ISDOC, TESTED)]
    assert (found["tested"], found["total"], found["previous"]) == (1, 1, [])


def test_the_version_on_uat_keeps_every_card_and_its_records_whenever_they_were_made(client, project):  # noqa: F811
    db, customer, _v020, v030 = _world(project)
    _record(db, customer, v030, EXPORT, BROKEN, BEFORE)

    found = _get(client, customer, "0.3.0")

    assert found["items"] == [EXPORT]
    assert [(c["item"], c["status"]) for c in found["checks"]] == [(EXPORT, BROKEN)]
    assert found["previous"] == []


def test_a_record_put_on_a_carried_card_is_answered_with_the_carried_cards(client, project):  # noqa: F811
    db, customer, v020, _v030 = _world(project)
    _record(db, customer, v020, DETAIL, TESTED, BEFORE)

    answer = client.put(
        f"/api/v1/customers/{customer.id}/uat-checks",
        json={"version_number": "0.2.0", "item": ISDOC, "status": "broken", "note": "Stále chýba."},
    )

    assert answer.status_code == 200, answer.text
    assert answer.json()["items"] == [ISDOC]


def test_the_acceptance_counts_the_cards_the_page_shows(client, project):  # noqa: F811
    db, customer, v020, v030 = _world(project)
    _record(db, customer, v020, DETAIL, TESTED, BEFORE)
    _record(db, customer, v020, ISDOC, BROKEN, BEFORE, note="Kód chýba.")
    _record(db, customer, v030, EXPORT, TESTED, AFTER)

    found = uat_checks.acceptance_progress(db, customer, _project(db, customer), "0.3.0")

    assert uat_checks.acceptance_detail(found).startswith(
        f"UAT akceptované — PROD otvorené. Otestované 1 z 2. Neotestované: 0.2.0: {ISDOC}."
    )
    # DEV-1130: the carried card not tried yet holds the acceptance back.
    refused = client.post(f"/api/v1/customers/{customer.id}/accept", json={"version_number": "0.3.0"})
    assert (refused.status_code, refused.json()["detail"]) == (409, uat_checks.acceptance_refusal(found))


def test_the_moment_a_version_came_is_its_first_deployment_after_another_version(project):  # noqa: F811
    db, customer, _v020, _v030 = _world(project)
    _deployed(db, customer, "0.3.0", AFTER)  # „Nasadiť znova“ — no arrival

    assert deploy.arrived_at(db, customer.id, "uat") == ARRIVED
    assert uat_checks.carried_since(db, customer.id, _project(db, customer), "0.2.0") == ARRIVED
    assert uat_checks.carried_since(db, customer.id, _project(db, customer), "0.3.0") is None

    later = AFTER + timedelta(days=1)
    _deployed(db, customer, "0.2.0", later)
    _deployed(db, customer, "0.3.0", later + timedelta(hours=1))
    assert deploy.arrived_at(db, customer.id, "uat") == later + timedelta(hours=1)


def test_a_deployment_that_kept_no_end_came_when_it_started(project):  # noqa: F811
    db, customer, _v020, _v030 = _world(project)
    event = db.execute(
        select(DeployEvent).where(DeployEvent.customer_id == customer.id, DeployEvent.version_number == "0.3.0")
    ).scalar_one()
    event.finished_at = None
    db.flush()

    assert deploy.arrived_at(db, customer.id, "uat") == event.created_at


def _project(db, customer):
    from backend.db.models.projects import Project

    return db.get(Project, customer.project_id)


def test_skusac_tries_the_carried_cards_after_the_version_s_own(project):  # noqa: F811
    db, customer, v020, v030 = _world(project)
    _record(db, customer, v020, DETAIL, TESTED, BEFORE)

    cards = runner.cards_to_try(db, customer, v030)

    assert [s.title for s in cards.sections] == [EXPORT, ISDOC]
    assert cards.origins == {EXPORT: v030.id, ISDOC: v020.id}


def test_skusac_records_a_carried_card_at_the_version_it_came_from(project):  # noqa: F811
    db, customer, v020, v030 = _world(project)
    run = SkusacRun(customer_id=customer.id, version_id=v030.id, status="running", cards=[ISDOC], steps=[])
    db.add(run)
    db.flush()
    result = SkusacResult(run_id=run.id, item=ISDOC, outcome=SKUSAC_TESTED, said="Kód je pri položke.")
    db.add(result)
    db.flush()

    runner._into_uat(db, run.id, result, uat_guide.Section(title=ISDOC), v020.id)

    records = db.execute(select(UatCheck.version_id, UatCheck.item, UatCheck.status)).all()
    assert [tuple(r) for r in records] == [(v020.id, ISDOC, TESTED)]


def test_the_strip_and_the_board_count_the_cards_the_page_shows(project):  # noqa: F811
    from backend.services import standing

    db, customer, v020, v030 = _world(project)
    _record(db, customer, v020, DETAIL, TESTED, BEFORE)
    _record(db, customer, v020, ISDOC, BROKEN, BEFORE, note="Kód chýba.")
    _record(db, customer, v030, EXPORT, TESTED, AFTER)

    tried = standing._tried_at(db, _project(db, customer), customer)

    assert (tried.version_number, tried.tested, tried.total) == ("0.3.0", 1, 2)
