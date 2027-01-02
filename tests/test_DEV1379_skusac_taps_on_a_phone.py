"""DEV-1379 — Tester UAT has a phone with a finger: ``sign_in`` with ``touch`` opens the account's window as a phone
(390×844, touch instead of a mouse — the page sees a coarse pointer and no hover), and the tool ``tap`` taps in it.

02.01.2027: NEX Team Calendar „Na telefóne ťuknutie na stretnutie otvorí detail“ went to a new cockpit in the
morning run and to a person in the afternoon one — „Môj prehliadač je ovládaný myšou a dotyk nemá … Dotykový režim
zapnúť neviem.“ The same want of a finger, once the vendor's and once the Manažér's.
"""

from __future__ import annotations

import io
import json
import sys
import types
from pathlib import Path

import pytest

from backend.services.skusac import accounts, browser, step_words, tools
from tests import test_DEV978_the_fenced_browser_of_skusac as stand_in
from tests.test_DEV978_the_fenced_browser_of_skusac import CONFIG, _FakeProcess, worker_module  # noqa: F401

CHARTER = Path(__file__).resolve().parents[1] / "templates" / "skusac-charter.md"
BUTTON = "role=button[name='Stretnutie 10:00']"


def _worker(module, engine: str = "chromium"):
    """The worker on the stand-in, each window a new stand-in context; which windows opened with a finger."""
    opened: list[bool] = []

    def open_context(locale: str, touch: bool = False):
        opened.append(touch)
        return stand_in._Context()

    return module.Worker(open_context, {**CONFIG, "engine": engine}), opened


@pytest.fixture
def taps(monkeypatch):
    monkeypatch.setattr(
        stand_in._Locator, "tap", lambda self: self.page.did.append(("tap", self.selector)), raising=False
    )


def test_a_window_with_touch_is_a_phone_and_takes_a_tap(worker_module, taps) -> None:  # noqa: F811
    worker, opened = _worker(worker_module)

    worker.op_window("skusac-x-pouzivatel", fresh=True, touch=True)
    worker.op_tap(BUTTON)

    assert opened == [False, True], "the first window as always, the account's as a phone"
    assert worker.touch_windows == {"skusac-x-pouzivatel"}
    assert ("tap", BUTTON) in worker.page.did


def test_a_window_without_touch_refuses_a_tap(worker_module, taps) -> None:  # noqa: F811
    worker, opened = _worker(worker_module)
    worker.op_window("skusac-x-pouzivatel", fresh=True, touch=True)

    worker.op_window("skusac-x-pouzivatel", fresh=True)  # the account signs in again, with a mouse
    with pytest.raises(worker_module.Refused) as refused:
        worker.op_tap(BUTTON)

    assert str(refused.value) == worker_module.TAP_REFUSED
    assert worker.touch_windows == set()
    assert ("tap", BUTTON) not in worker.page.did


def test_touch_only_for_a_new_window_of_chromium(worker_module) -> None:  # noqa: F811
    worker, _ = _worker(worker_module)
    worker.op_window("skusac-x", fresh=True)
    with pytest.raises(worker_module.Refused):
        worker.op_window("skusac-x", touch=True)
    firefox, opened = _worker(worker_module, "firefox")
    with pytest.raises(worker_module.Refused) as refused:
        firefox.op_window("skusac-x", fresh=True, touch=True)
    assert str(refused.value) == worker_module.TOUCH_REFUSED
    assert opened == [False], "no window opened"


def test_the_browser_opens_a_phones_window_with_a_finger(worker_module, monkeypatch) -> None:  # noqa: F811
    made: list[dict] = []

    class _Browser:
        version = "145.0"

        def new_context(self, **kwargs: object):
            made.append(kwargs)
            return stand_in._Context()

        def close(self) -> None: ...

    class _Pw:
        chromium = types.SimpleNamespace(launch=lambda args: _Browser())

        def __enter__(self) -> "_Pw":
            return self

        def __exit__(self, *exc: object) -> None: ...

    steps = [{"op": "window", "name": "skusac-x", "fresh": True, "touch": True}, {"op": "close"}]
    monkeypatch.setattr(worker_module, "sync_playwright", _Pw, raising=False)
    monkeypatch.setattr(sys, "stdin", io.StringIO("".join(json.dumps(s) + "\n" for s in steps)))
    monkeypatch.setattr(sys, "stdout", io.StringIO())
    monkeypatch.setattr(sys, "argv", ["-c", json.dumps({**CONFIG, "engine": "chromium"})])

    worker_module.main()

    first, phone = made
    assert "has_touch" not in first and "is_mobile" not in first
    assert (phone["has_touch"], phone["is_mobile"]) == (True, True)
    assert phone["viewport"] == {"width": 390, "height": 844}


async def test_sign_in_with_touch_opens_the_accounts_window_as_a_phone() -> None:
    fenced = browser.FencedBrowser(["uat-icc-calendar.icc.sk"])
    fenced._proc = _FakeProcess([{"ok": True}] * 7)  # type: ignore[assignment]
    run = accounts.for_project("nex-team-calendar")
    door = accounts.Door(
        "https://uat-icc-calendar.icc.sk", {u: f"heslo-{i}-skuska" for i, u in enumerate(run.usernames)}
    )
    card = tools.CardSession(fenced, [door], [], lambda name: None, run_accounts=run)
    [sign_in] = [t for t in tools.build_tools(card) if t.name == "sign_in"]

    await sign_in.handler({"account": "user", "touch": True})

    window = fenced._proc.steps[0]  # type: ignore[attr-defined]
    assert window == {"op": "window", "name": run.person.username, "fresh": True, "locale": "sk-SK", "touch": True}
    assert sign_in.target({"account": "user", "touch": True}).endswith(" v dotykovom okne telefónu")


async def test_sign_in_without_touch_opens_a_window_with_a_mouse() -> None:
    fenced = browser.FencedBrowser(["uat-icc-calendar.icc.sk"])
    fenced._proc = _FakeProcess([{"ok": True}] * 7)  # type: ignore[assignment]
    run = accounts.for_project("nex-team-calendar")
    door = accounts.Door(
        "https://uat-icc-calendar.icc.sk", {u: f"heslo-{i}-skuska" for i, u in enumerate(run.usernames)}
    )
    card = tools.CardSession(fenced, [door], [], lambda name: None, run_accounts=run)
    [sign_in] = [t for t in tools.build_tools(card) if t.name == "sign_in"]

    await sign_in.handler({"account": "user"})

    assert "touch" not in fenced._proc.steps[0]  # type: ignore[attr-defined]


async def test_the_tool_tap_is_a_step_of_the_card() -> None:
    fenced = browser.FencedBrowser(["uat-icc-calendar.icc.sk"])
    fenced._proc = _FakeProcess([{"ok": True}])  # type: ignore[assignment]
    card = tools.CardSession(fenced, [], [], lambda name: None)
    [tap] = [t for t in tools.build_tools(card) if t.name == "tap"]

    await tap.handler({"selector": BUTTON})

    assert fenced._proc.steps == [{"op": "tap", "selector": BUTTON}]  # type: ignore[attr-defined]
    assert card.steps == 1
    assert step_words.of("tap")({"selector": BUTTON}).startswith("ťukne na ")


def test_the_charter_gives_tester_its_phone_and_narrows_the_device_reason() -> None:
    charter = CHARTER.read_text(encoding="utf-8")

    assert "`sign_in` s `touch` otvorí okno telefónu (390×844) s dotykom namiesto myši" in charter
    assert "dotyk nie je dôvod `zariadenie`" in charter
    assert "treba telefón, tlačiareň" not in charter
