"""DEV-1132 — the window of Tester UAT may copy to the clipboard and read it, and Tester moves the window and changes
its size as a person drags it.

30.12.2026: Author Asistent 1.2.0 „Verziu z Navrhni inak si skopíruješ…“ and NEX Team Calendar 0.4.1 „Odber
kalendára…“ ended for a person — „kopírovanie do schránky v testovacom prehliadači nemá povolenie“; NEX DualBook 0.8.3
„Okno z NEX Managera si pamätá polohu a veľkosť“ — „Skúšobný prehliadač je jedno pevné okno 1440×900 s polohou 0,0 a
okno nemá ako presunúť ani zmeniť“. Director: „Poďme analyzovať čo máme a ideme implementovať pretože čas ide a my
nejako stojíme na mieste.“
"""

from __future__ import annotations

import io
import json
import sys
import types

import pytest

from backend.services.poradca.mcp_server import ToolError
from backend.services.skusac import step_words, tools
from tests.test_DEV978_the_fenced_browser_of_skusac import (  # noqa: F401 — the fixture is used by name
    CONFIG,
    _Context,
    _worker,
    worker_module,
)
from tests.test_DEV980_skusac_tries_the_cards import _call, _card

COPIED = "webcal://uat-icc-team-calendar.icc.sk/ics/abc"
PLACED = {"left": 200, "top": 120, "width": 1000, "height": 700}


def _engine(worker_module, engine: str):  # noqa: F811
    """A worker of *engine* on the stand-in for Playwright."""
    worker_module.contexts = []

    def open_context(locale: str) -> _Context:
        context = _Context()
        worker_module.contexts.append(context)
        return context

    return worker_module.Worker(open_context, {**CONFIG, "engine": engine})


# --- the clipboard ---------------------------------------------------------------------------------------------------


def _first_window(worker_module, monkeypatch, engine: str) -> dict:  # noqa: F811
    """The worker started for *engine* and closed at once — the options its first window was made with."""
    made: dict = {}

    class _Browser:
        version = "145.0"

        def new_context(self, **kwargs: object) -> _Context:
            made.update(kwargs)
            return _Context()

        def close(self) -> None: ...

    class _Pw:
        chromium = firefox = types.SimpleNamespace(launch=lambda args: _Browser())

        def __enter__(self) -> "_Pw":
            return self

        def __exit__(self, *exc: object) -> None: ...

    monkeypatch.setattr(worker_module, "sync_playwright", _Pw, raising=False)
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"op": "close"}) + "\n"))
    monkeypatch.setattr(sys, "stdout", io.StringIO())
    monkeypatch.setattr(sys, "argv", ["-c", json.dumps({**CONFIG, "engine": engine})])
    worker_module.main()
    return made


def test_a_window_of_chromium_may_write_and_read_the_clipboard(worker_module, monkeypatch) -> None:  # noqa: F811
    """Measured 30.12.2026 on Chromium 145 without a screen: without both permissions a copy by a click is refused
    (NotAllowedError); with them it goes through and the page reads it back."""
    assert _first_window(worker_module, monkeypatch, "chromium").get("permissions") == [
        "clipboard-read",
        "clipboard-write",
    ]


def test_firefox_is_asked_for_no_permission_playwright_does_not_have_for_it(worker_module, monkeypatch) -> None:  # noqa: F811
    """Playwright knows no clipboard permission of Firefox — asked for one, the window would not open."""
    assert _first_window(worker_module, monkeypatch, "firefox").get("permissions") == []
    assert set(worker_module.ENGINE_PERMISSIONS) == set(worker_module.ENGINE_ARGS), "every browser of the image"


def test_tester_reads_what_was_copied(worker_module) -> None:  # noqa: F811
    worker = _worker(worker_module)
    asked: list[str] = []
    worker.page.evaluate = lambda expression, arg=None: asked.append(expression) or COPIED

    assert worker.op_clipboard() == {"clipboard": worker_module.clip(COPIED, CONFIG["text_limit"])}
    assert asked == ["() => navigator.clipboard.readText()"]
    worker.page.evaluate = lambda expression, arg=None: ""
    assert worker.op_clipboard() == {"clipboard": ""}


def test_firefox_does_not_read_a_clipboard_it_may_not(worker_module) -> None:  # noqa: F811
    worker = _engine(worker_module, "firefox")
    worker.page.evaluate = lambda expression, arg=None: pytest.fail("the page was asked")

    with pytest.raises(worker_module.Refused, match="Chromium"):
        worker.op_clipboard()


# --- the window's place on the screen -------------------------------------------------------------------------------


class _Session:
    """The DevTools protocol of the page's window as Chromium answers it."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, object]] = []
        self.detached = False

    def send(self, method: str, params: object = None) -> dict:
        self.sent.append((method, params))
        return {"windowId": 7} if method == "Browser.getWindowForTarget" else {}

    def detach(self) -> None:
        self.detached = True


def _placeable(worker_module, engine: str = "chromium"):  # noqa: F811
    worker = _engine(worker_module, engine)
    session = _Session()
    worker.context.new_cdp_session = lambda page: session if page is worker.page else pytest.fail("another page")
    worker.page.viewport_size = {"width": 1440, "height": 900}
    worker.page.evaluate = (
        lambda expression, arg=None: dict(PLACED) if expression == worker_module.WINDOW_SEEN else None
    )
    return worker, session


def test_the_window_moves_and_changes_size_as_a_person_drags_it(worker_module) -> None:  # noqa: F811
    """Measured 30.12.2026 on Chromium 145 without a screen: the window's bounds move what the page sees (screenX,
    outerWidth), the size of the page follows and the page hears a resize — an app that keeps its window's place saves
    it then."""
    worker, session = _placeable(worker_module)

    assert worker.op_window_place(**PLACED) == {"placed": PLACED}

    assert session.sent == [
        ("Browser.getWindowForTarget", None),
        ("Browser.setWindowBounds", {"windowId": 7, "bounds": {"windowState": "normal"}}),
        ("Browser.setWindowBounds", {"windowId": 7, "bounds": PLACED}),
    ]
    assert worker.page.did == [("viewport", {"width": 1000, "height": 700})]
    assert session.detached


def test_a_move_alone_leaves_the_size_of_the_page(worker_module) -> None:  # noqa: F811
    worker, session = _placeable(worker_module)

    worker.op_window_place(left=333, top=222)

    assert session.sent[-1] == ("Browser.setWindowBounds", {"windowId": 7, "bounds": {"left": 333, "top": 222}})
    assert worker.page.did == []
    worker.op_window_place(width=800)
    assert worker.page.did == [("viewport", {"width": 800, "height": 900})], "the other side of the page stays"


@pytest.mark.parametrize(
    "asked",
    [{}, {"left": -1}, {"top": 2401}, {"width": 319}, {"height": 2401}, {"left": "kúsok"}],
)
def test_a_place_off_any_screen_or_none_is_refused_before_anything_moves(worker_module, asked) -> None:  # noqa: F811
    worker, session = _placeable(worker_module)

    with pytest.raises(worker_module.Refused):
        worker.op_window_place(**asked)
    assert session.sent == [] and worker.page.did == []


def test_firefox_has_no_window_tester_can_move(worker_module) -> None:  # noqa: F811
    worker, session = _placeable(worker_module, "firefox")

    with pytest.raises(worker_module.Refused, match="Chromium"):
        worker.op_window_place(**PLACED)
    assert session.sent == []


def test_the_steps_are_in_the_protocol(worker_module) -> None:  # noqa: F811
    assert worker_module.OPERATIONS["clipboard"] is worker_module.Worker.op_clipboard
    assert worker_module.OPERATIONS["window_place"] is worker_module.Worker.op_window_place


# --- the tools -------------------------------------------------------------------------------------------------------


def test_the_clipboard_tool_reads_through_the_browser_and_says_it() -> None:
    _card_, browser, by_name = _card()

    _call(by_name["clipboard"])

    assert browser.steps == [("clipboard", {})]
    assert tools.said({"ok": True, "clipboard": COPIED}).splitlines() == [f"Schránka: {COPIED}"]
    assert tools.said({"ok": True, "clipboard": ""}).splitlines() == ["Schránka je prázdna."]
    assert step_words.of("clipboard")({}) == "číta schránku"


def test_the_window_tool_places_the_window_and_says_where_it_is() -> None:
    _card_, browser, by_name = _card()

    _call(by_name["window_place"], left=200, top=120)
    _call(by_name["window_place"], **PLACED)

    assert browser.steps == [("window_place", {"left": 200, "top": 120}), ("window_place", PLACED)]
    assert tools.said({"ok": True, "placed": PLACED}).splitlines() == [
        "Okno na obrazovke: poloha 200, 120; veľkosť 1000×700"
    ]
    words = step_words.of("window_place")
    assert words(PLACED) == "presúva okno na 200, 120 a mení jeho veľkosť na 1000×700"
    assert words({"left": 200, "top": 120}) == "presúva okno na 200, 120"
    assert words({"width": 1000, "height": 700}) == "mení veľkosť okna na 1000×700"
    assert words({}) == "presúva okno"
    with pytest.raises(ToolError, match="poloh"):
        _call(by_name["window_place"])


def test_the_window_tool_says_what_the_browser_does_not_do() -> None:
    """The browser without a screen does not do the app's own moveTo and resizeTo — measured 30.12.2026: a window opened
    as NEX Manager opens an app stayed at 0,0 and 800×600. A card that checks the app restoring its window is for a
    person; the tool says so instead of a false „Nefunguje“."""
    _card_, _browser, by_name = _card()

    description = by_name["window_place"].description

    assert "window.moveTo" in description and "window.resizeTo" in description and "pre_cloveka" in description
