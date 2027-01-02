"""DEV-1381 — Tester UAT puts the password of its own account into a form ``sign_in`` does not fill: the app's web and
a sign-in under another name with its account's password. The agent never sees the password; the browser puts it
only into a field that hides what is typed.

02.01.2027, Orthodox Register 0.4.0: four cards went „na opravu v novej verzii NEX Studio Visual“ — three on the web
(e-mail and password of the writer; DEV-1381, DEV-1382, DEV-1391) and one that signs in as the activated replacement
account with the administrator's password (DEV-1383). ``sign_in`` answered „Prihlásiť sa dá len na …-admin…“ and
no tool could put a password anywhere else.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.services.poradca.mcp_server import ToolError
from backend.services.skusac import accounts, browser, tools
from tests.test_DEV978_the_fenced_browser_of_skusac import _FakeProcess, _worker, worker_module  # noqa: F401

CHARTER = Path(__file__).resolve().parents[1] / "templates" / "skusac-charter.md"
RUN = accounts.for_project("orthodox-register")
ADMIN, PERSON = RUN.usernames
ADMIN_PASSWORD, PERSON_PASSWORD = "heslo-spravcu-skuska-1", "heslo-pouzivatela-skuska-2"  # made up
ADMINISTRATION = "https://uat-mpe-orthodox-register-admin.icc.sk"
WEB = "https://uat-mpe-orthodox-register.icc.sk"
FIELD = "input[type='password']"


def _card(answer: dict, doors=None, url: str = WEB + "/prihlasenie") -> tuple[tools.CardSession, _FakeProcess]:
    fenced = browser.FencedBrowser(["uat-mpe-orthodox-register-admin.icc.sk", "uat-mpe-orthodox-register.icc.sk"])
    fenced._proc = _FakeProcess([answer])  # type: ignore[assignment]
    doors = doors or [accounts.Door(ADMINISTRATION, {ADMIN: ADMIN_PASSWORD, PERSON: PERSON_PASSWORD})]
    for door in doors:
        fenced.hide(*door.passwords.values())  # as the run hides them for the whole run
    card = tools.CardSession(fenced, doors, [], lambda name: None, run_accounts=RUN)
    card.url = url
    return card, fenced._proc  # type: ignore[return-value]


def _tool(card: tools.CardSession):
    [tool] = [t for t in tools.build_tools(card) if t.name == "fill_password"]
    return tool


async def test_the_persons_password_goes_into_the_webs_field_and_never_comes_back() -> None:
    # a page that shows what was typed, as a careless form could
    card, proc = _card({"ok": True, "url": WEB + "/prihlasenie", "text": f"Heslo: {PERSON_PASSWORD}"})
    args = {"selector": FIELD, "account": "user"}

    said = await _tool(card).handler(args)

    assert proc.steps == [{"op": "fill_password", "selector": FIELD, "value": PERSON_PASSWORD}]
    assert PERSON_PASSWORD not in said and "Heslo: ••••••" in said
    assert _tool(card).target(args) == "vkladá heslo konta bežného používateľa", "the step says whose, never the value"
    assert card.steps == 1, "a step of the card like any other"


async def test_the_administrators_password_for_another_name() -> None:
    card, proc = _card({"ok": True, "url": ADMINISTRATION + "/login"}, url=ADMINISTRATION + "/login")

    await _tool(card).handler({"selector": FIELD, "account": "admin"})

    assert proc.steps == [{"op": "fill_password", "selector": FIELD, "value": ADMIN_PASSWORD}]


async def test_the_password_is_of_the_door_of_the_page() -> None:
    passwords = {ADMIN: "heslo-v-manageri-3", PERSON: "heslo-v-manageri-4"}
    manager = accounts.Door("https://uat-mpe-manager.icc.sk", passwords)
    app = accounts.Door(ADMINISTRATION, {ADMIN: ADMIN_PASSWORD, PERSON: PERSON_PASSWORD})
    card, proc = _card({"ok": True}, doors=[manager, app], url=ADMINISTRATION + "/login")

    await _tool(card).handler({"selector": FIELD, "account": "user"})

    assert proc.steps[0]["value"] == PERSON_PASSWORD, "the installation of the page, not the first door"


async def test_a_page_of_no_door_takes_the_first_door_that_has_the_account() -> None:
    manager = accounts.Door("https://uat-mpe-manager.icc.sk", {ADMIN: "heslo-v-manageri-3"})
    app = accounts.Door(ADMINISTRATION, {ADMIN: ADMIN_PASSWORD, PERSON: PERSON_PASSWORD})
    card, proc = _card({"ok": True}, doors=[manager, app])

    await _tool(card).handler({"selector": FIELD, "account": "user"})

    assert proc.steps[0]["value"] == PERSON_PASSWORD


async def test_an_account_the_run_has_no_password_of_is_refused_before_the_browser() -> None:
    card, proc = _card({"ok": True}, doors=[accounts.Door(ADMINISTRATION, {ADMIN: ADMIN_PASSWORD})])

    with pytest.raises(ToolError) as refused:
        await _tool(card).handler({"selector": FIELD, "account": "user"})
    assert str(refused.value) == f"Heslo konta {PERSON} Tester v tomto behu nemá."
    with pytest.raises(ToolError):
        await _tool(card).handler({"selector": FIELD, "account": "nahradny-admin"})
    assert proc.steps == []


def test_the_browser_puts_a_password_only_into_a_field_that_hides_it(worker_module) -> None:  # noqa: F811
    worker = _worker(worker_module)

    with pytest.raises(worker_module.Refused) as refused:
        worker.op_fill_password("label=Poznámka", PERSON_PASSWORD)
    assert str(refused.value) == worker_module.PASSWORD_FIELD_ONLY
    assert worker.page.typed == []

    worker.op_fill_password(FIELD, PERSON_PASSWORD)
    assert worker.page.did == [("fill", FIELD, PERSON_PASSWORD)]
    assert PERSON_PASSWORD in worker.hidden, "hidden from every later answer of the browser"


def test_the_charter_tells_tester_where_its_password_goes() -> None:
    charter = CHARTER.read_text(encoding="utf-8")

    assert "nástrojom `fill_password` (konto `admin` alebo `user`)" in charter
    assert "prihlásenie na web aplikácie (e-mail vyplníš `fill`, heslo `fill_password`)" in charter
