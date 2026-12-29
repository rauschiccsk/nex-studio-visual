"""DEV-1068 — an app deployed before its customer's NEX Manager is named when the Manager arrives, until deployed again.

Chat Desk 0.2.0 went to Tibor's UAT on 24.12.2026, while the customer had no NEX Manager yet (that deploy said so).
NEX Manager 1.12.1 came on 28.12.2026 and its deploy said nothing about Chat Desk: the pairing check counted only the
apps that already had a launch key, and Chat Desk's had come out empty. „Spustiť“ ended in 503 until Chat Desk was
deployed again on 29.12.2026. Director, approving the package 6.3.0: „Súhlasím“.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.services import launch_pairing, uat_provisioner
from tests.test_a_manager_and_its_modules_agree_on_the_ticket import KEY, _write_env
from tests.test_deploy_service import _deploy, _FakeRunner, _make_customer, _make_project, _make_user, _make_version
from tests.test_DEV728_the_walkthrough_offers_the_customers_nex_manager import _row, _world

MANAGER = {"LAUNCH_SIGNING_KEY": KEY, "DEPLOY_SLUG": "uat-mager"}
#: An app rendered while the customer had no NEX Manager: it declares the launch settings, and they came out empty.
BEFORE_THE_MANAGER = {"MANAGER_LAUNCH_SIGNING_KEY": "", "MANAGER_DEPLOY_SLUG": "", "MANAGER_BASE_URL": ""}
PAIRED = {"MANAGER_LAUNCH_SIGNING_KEY": KEY, "MANAGER_DEPLOY_SLUG": "uat-mager", "MANAGER_MODULE_SLUG": "nex-inbox"}

SAID = (
    "Z NEX Managera sa nedá otvoriť: nex-inbox: nasadili ju skôr než NEX Manager, takže s ním ešte nie je prepojená. "
    "Aplikácie bežia — pokazené je otvorenie z NEX Managera; oprav ho tlačidlom „Nasadiť znova“ pri nex-inbox."
)


# --- the comparison --------------------------------------------------------------------------------------------------


def test_an_app_deployed_before_the_manager_is_named_with_the_click_that_pairs_it():
    assert launch_pairing.customer_warning(MANAGER, {"nex-inbox": BEFORE_THE_MANAGER}, redeploy_repairs=True) == SAID


def test_a_paired_app_and_an_app_with_its_own_sign_in_are_not():
    modules = {"nex-inbox": PAIRED, "nex-finance": {"FIN_SMTP_HOST": ""}}

    assert launch_pairing.customer_warning(MANAGER, modules, redeploy_repairs=True) is None


def test_with_a_manager_that_has_no_key_a_redeploy_is_not_offered():
    said = launch_pairing.customer_warning(
        {"DEPLOY_SLUG": "uat-mager"}, {"nex-inbox": BEFORE_THE_MANAGER}, redeploy_repairs=True
    )

    assert said == (
        "Z NEX Managera sa nedá otvoriť: nex-inbox: NEX Manager nemá podpisový kľúč, takže lístok nepodpíše. Aplikácie "
        "bežia — pokazené je otvorenie z NEX Managera; nastavenia treba zladiť (urobí to technický tím)."
    )


def test_a_key_that_differs_is_still_said_as_one_that_differs():
    said = launch_pairing.customer_warning(MANAGER, {"nex-inbox": {**PAIRED, "MANAGER_LAUNCH_SIGNING_KEY": "other"}})

    assert said is not None and launch_pairing.KEY_DIFFERS in said and launch_pairing.NOT_PAIRED_YET not in said


# --- the NEX Manager's deploy says it -------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_the_deploy_of_the_manager_names_the_app_deployed_before_it(db_session, tmp_path, monkeypatch):
    user = _make_user(db_session)
    inbox = _make_project(db_session, user=user, slug="nex-inbox", auth_mode="token")
    manager = _make_project(db_session, user=user, slug="nex-manager", auth_mode="password")
    _make_version(db_session, manager, "0.1.0")
    _make_customer(db_session, inbox, slug="magerstav", subdomain="mager")
    customer = _make_customer(db_session, manager, slug="MAGERSTAV", subdomain="mager")
    monkeypatch.setattr(uat_provisioner, "UAT_ROOT", tmp_path)
    _write_env(tmp_path / "mager" / "nex-manager", MANAGER)
    _write_env(tmp_path / "mager" / "nex-inbox", BEFORE_THE_MANAGER)

    event, _url, _bumped = await _deploy(
        db_session, customer, version_number="0.1.0", environment="uat", actor=user, runner=_FakeRunner()
    )

    assert event.status == "ok"
    assert SAID in event.warnings


# --- the app's row on the UAT page says it until the app is deployed again -------------------------------------------


def _installations(tmp_path: Path, monkeypatch, inbox: dict[str, str]) -> None:
    root = tmp_path / "uat"
    monkeypatch.setattr(uat_provisioner, "UAT_ROOT", root)
    _write_env(root / "mager" / "nex-manager", MANAGER)
    _write_env(root / "mager" / "nex-inbox", inbox)


def test_the_apps_row_says_it_is_not_paired_yet(db_session, monkeypatch, tmp_path):
    w = _world(db_session, monkeypatch, tmp_path)
    _installations(tmp_path, monkeypatch, BEFORE_THE_MANAGER)

    assert _row(db_session, w, "inbox")["uat_launch_pairing"] == SAID


def test_once_deployed_again_the_row_says_nothing(db_session, monkeypatch, tmp_path):
    w = _world(db_session, monkeypatch, tmp_path)
    _installations(tmp_path, monkeypatch, PAIRED)

    assert _row(db_session, w, "inbox")["uat_launch_pairing"] is None


def test_without_the_customers_nex_manager_in_uat_or_for_its_own_sign_in_nothing_is_said(
    db_session, monkeypatch, tmp_path
):
    w = _world(db_session, monkeypatch, tmp_path, manager_uat=False)
    _installations(tmp_path, monkeypatch, BEFORE_THE_MANAGER)

    assert _row(db_session, w, "inbox")["uat_launch_pairing"] is None, "the deploy of the app itself already said it"
    assert _row(db_session, w, "finance")["uat_launch_pairing"] is None
    assert _row(db_session, w, "manager")["uat_launch_pairing"] is None
