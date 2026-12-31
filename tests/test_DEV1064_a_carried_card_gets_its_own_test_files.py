"""DEV-1064 — a card carried from an earlier version gets the files of that version's test set.

29.12.2026 three cards of Chat Desk 0.1.0 carried into the run of 0.2.0 at Tibor's customer („Claude prečíta priložený
obrázok“, „Claude prečíta priložený dokument“, „Príloha s priveľa textom sa neodošle“) were left for a person: the
upload tool said three times that the file is not in the test set. The run gave the tool the test set of the version
it tries (0.2.0); the cards keep their files beside their own guide, in ``docs/specs/versions/v0.1.0/skuska/``.
"""

from __future__ import annotations

from datetime import timedelta

from backend.db.models.customers import Customer
from backend.db.models.skusac import SkusacRun
from backend.db.models.uat_check import TESTED, UatCheck
from backend.services import deploy, uat_guide
from backend.services.skusac import accounts, fence, runner
from tests.test_delivered_tokens_statement import _as, _git, _write, project  # noqa: F401 — the fixture is used by name
from tests.test_DEV980_skusac_tries_the_cards import _Ctx
from tests.test_DEV995_the_version_on_uat_and_the_cards_carried_into_it import (
    ARRIVED,
    BEFORE,
    DETAIL,
    EXPORT,
    ISDOC,
    _deployed,
)
from tests.test_uat_shows_what_to_try import GUIDE, _verified

FILE = "skuska/doklad.isdoc"


def _file(root, number):
    return (uat_guide.test_set_dir(root, number) / "doklad.isdoc").relative_to(root).as_posix()


def _commit(root, number, guide, content, later=None):
    _write(root, uat_guide.relative_path(number), guide)
    _write(root, _file(root, number), content)
    for earlier, changed in (later or {}).items():
        _write(root, _file(root, earlier), changed)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", f"feat: {number}")
    return _git(root, "rev-parse", "HEAD").strip()


def _world(project):  # noqa: F811
    """0.2.0 has the card ISDOC with its file, 0.3.0 its own card EXPORT with a file of the same name."""
    db, root, owner, v010, _v011, _d010, _d011 = project
    guide_020 = GUIDE.replace("1. Otvor faktúru RMJ.\n", f"Súbor: {FILE}\n1. Nahraj faktúru RMJ.\n")
    assert guide_020.count(FILE) == 1
    v020 = _verified(db, v010.project_id, "0.2.0", _commit(root, "0.2.0", guide_020, "ISDOC from 0.2.0"))
    guide_030 = f"# Návod na skúšku v UAT\n\n## {EXPORT}\nSúbor: {FILE}\n1. Klikni Export.\n"
    # The 0.3.0 commit also changes 0.2.0's file: DEV-1307 — a carried card reads its own set (0.2.0's) as the code in
    # UAT (0.3.0's verified commit) has it, the same commit its guide is read from.
    later = {"0.2.0": "changed after 0.2.0 was verified"}
    v030 = _verified(db, v010.project_id, "0.3.0", _commit(root, "0.3.0", guide_030, "ISDOC from 0.3.0", later))
    customer = Customer(project_id=v010.project_id, name="MÁGERSTAV", slug="magerstav")
    db.add(customer)
    db.flush()
    _deployed(db, customer, "0.1.1", BEFORE - timedelta(days=9), "accept")
    _deployed(db, customer, "0.2.0", BEFORE - timedelta(days=2))
    _deployed(db, customer, "0.3.0", ARRIVED)
    # DETAIL went green on 0.2.0, ISDOC did not — it is carried into 0.3.0.
    db.add(UatCheck(customer_id=customer.id, version_id=v020.id, item=DETAIL, status=TESTED, updated_at=BEFORE))
    db.flush()
    _as(db, owner)
    return db, customer, v030


def test_a_carried_card_reads_its_file_from_the_version_it_came_from(project):  # noqa: F811
    db, customer, v030 = _world(project)

    cards = runner.cards_to_try(db, customer, v030)

    assert [s.title for s in cards.sections] == [EXPORT, ISDOC]
    assert cards.file_reader(ISDOC)(FILE) == b"changed after 0.2.0 was verified", "0.2.0's set, as in UAT's code"


def test_the_version_s_own_card_reads_its_own_file(project):  # noqa: F811
    db, customer, v030 = _world(project)

    cards = runner.cards_to_try(db, customer, v030)

    assert cards.file_reader(EXPORT)(FILE) == b"ISDOC from 0.3.0"


def test_a_name_outside_the_test_set_is_still_refused(project):  # noqa: F811
    db, customer, v030 = _world(project)

    cards = runner.cards_to_try(db, customer, v030)

    assert cards.file_reader(ISDOC)("../UAT_SKUSKA.md") is None


def test_the_run_hands_each_card_its_own_files(project, monkeypatch):  # noqa: F811
    """The run itself — what :func:`runner._load` prepares and the card's tools get — not only :class:`runner.Cards`."""
    db, customer, v030 = _world(project)
    monkeypatch.setattr(runner, "SessionLocal", lambda: _Ctx(db))
    monkeypatch.setattr(runner, "known_secret_values", lambda db, p: [])
    monkeypatch.setattr(fence, "allowed_hosts", lambda db, c, p: [])
    monkeypatch.setattr(fence, "other_apps", lambda db, c, p: {})
    monkeypatch.setattr(deploy, "uat_addresses", lambda c, p: {})
    monkeypatch.setattr(deploy, "manager_urls", lambda db, env: {})
    monkeypatch.setattr(accounts, "doors", lambda db, c, p, emails=None: [])
    run = SkusacRun(customer_id=customer.id, version_id=v030.id, status="queued", cards=[EXPORT, ISDOC], steps=[])
    db.add(run)
    db.flush()

    ctx, cards = runner._load(run.id)

    read = {title: runner._card_session(None, ctx, section).read_file(FILE) for title, section in cards}
    assert read == {EXPORT: b"ISDOC from 0.3.0", ISDOC: b"changed after 0.2.0 was verified"}
