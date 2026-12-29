"""DEV-1071 — a card that names Firefox runs in Firefox, in the same image behind the same fence; every other card stays
in Chromium. Firefox gets no stand-in for the window that picks a folder — the card for Firefox tries a browser
without folders.

29.12.2026, Chat Desk at Tibor's: the card „Prehliadač bez priečinkov ponúkne stiahnutie“ („Príprava: Otvor aplikáciu
vo Firefoxe.“) ended „Pre človeka“ — Tester had Chromium only. Measured 29.12.2026 in the browser image (v6.1.0): the
worker in Firefox 146 opens the page, reads its tree, downloads, and has no window for a folder; Firefox, like
Chromium, refuses a self-signed certificate on its own and accepts the fence's with ``ignore_https_errors``. Approved in
the package 6.3.0.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.services import uat_guide
from backend.services.skusac import browser, runner
from tests.test_DEV978_the_fenced_browser_of_skusac import CONFIG, worker_module  # noqa: F401 — fixture

CHARTER = Path(__file__).resolve().parents[1] / "templates" / "skusac-charter.md"
CHAT_DESK = uat_guide.Section(
    title="Prehliadač bez priečinkov ponúkne stiahnutie",
    screen="Chaty",
    preparation=["Otvor aplikáciu vo Firefoxe."],
    steps=["Pri odpovedi Clauda klikni na „Uložiť do súboru“.", "Klikni na tlačidlo „Stiahnuť …“."],
    expected=["Okno povie, že tento prehliadač nevie zapisovať do priečinka, a súbor sa stiahne."],
)
CHROME = uat_guide.Section(title="Detail faktúry v Chrome 109", steps=["Otvor zoznam faktúr."])


@pytest.mark.parametrize(
    "words",
    ["Otvor aplikáciu vo Firefoxe.", "v prehliadači Firefox", "FIREFOXOM", "Firefoxu 128 ESR"],
)
def test_a_card_that_names_firefox_in_any_case_runs_in_it(words: str) -> None:
    assert browser.engine_for(words) == browser.FIREFOX


@pytest.mark.parametrize("words", ["Detail faktúry v Chrome 109", "", "firewall a foxtrot", "Mozilla"])
def test_every_other_card_runs_in_chromium(words: str) -> None:
    assert browser.engine_for(words) == browser.CHROMIUM


def test_the_browser_is_chosen_from_every_line_of_the_card() -> None:
    assert browser.engine_for(runner.card_words(CHAT_DESK)) == browser.FIREFOX
    for line in ("screen", "data", "when", "requires"):
        section = uat_guide.Section(title="Karta", **{line: "vo Firefoxe"})
        assert browser.engine_for(runner.card_words(section)) == browser.FIREFOX, line
    for line in ("preparation", "steps", "expected"):
        section = uat_guide.Section(title="Karta", **{line: ["vo Firefoxe"]})
        assert browser.engine_for(runner.card_words(section)) == browser.FIREFOX, line


def test_the_agent_reads_in_which_browser_the_card_runs() -> None:
    assert "Prehliadač karty: Firefox — karta ho menuje, preto skúšaš v ňom." in runner.card_text(CHAT_DESK, {})
    assert "Prehliadač karty" not in runner.card_text(CHROME, {})


def test_the_browser_of_the_run_gets_the_cards_browser() -> None:
    fenced = browser.FencedBrowser(["uat-tibi-chat-desk.icc.sk"], run="r1", engine=browser.FIREFOX)
    argv = browser.browser_argv(fenced.browser, fenced.run, fenced.network, fenced.hosts, None, fenced.engine)

    assert json.loads(argv[-1])["engine"] == "firefox"
    assert json.loads(browser.browser_argv("n", "r", "net", ["uat-icc-manager.icc.sk"])[-1])["engine"] == "chromium"


def test_the_card_starts_its_browser_by_its_words() -> None:
    source = Path(runner.__file__).read_text(encoding="utf-8")

    assert "FencedBrowser(ctx.hosts, run=token, guard=ctx.guard, engine=engine_for(card_words(section)))" in source


# -- in the worker -----------------------------------------------------------------------------------------------------


def _worker_in(worker_module, engine: str):  # noqa: F811
    contexts = []

    class _Context:
        def __init__(self) -> None:
            self.init_scripts: list[str] = []

        def add_init_script(self, script: str) -> None:
            self.init_scripts.append(script)

        def new_page(self):
            return worker_module.context.new_page()

        def on(self, event: str, handler: object) -> None: ...

    def open_context(locale: str):
        contexts.append(_Context())
        return contexts[-1]

    worker_module.Worker(open_context, {**CONFIG, "engine": engine})
    return contexts


def test_firefox_gets_no_window_for_a_folder_and_chromium_does(worker_module) -> None:  # noqa: F811
    [firefox] = _worker_in(worker_module, "firefox")
    [chromium] = _worker_in(worker_module, "chromium")

    assert firefox.init_scripts == [worker_module.VISIBILITY_SCRIPT]
    assert chromium.init_scripts == [worker_module.VISIBILITY_SCRIPT, worker_module.FOLDER_SCRIPT]


def test_the_worker_launches_each_browser_of_the_image_by_its_name(worker_module) -> None:  # noqa: F811
    assert set(worker_module.ENGINE_ARGS) == {browser.CHROMIUM, browser.FIREFOX} == set(browser.ENGINE_WORDS)
    assert worker_module.ENGINE_ARGS["chromium"] == ["--disable-dev-shm-usage"]
    source = Path(browser.__file__).with_name("browser_worker.py").read_text(encoding="utf-8")
    assert 'browser = getattr(pw, config["engine"]).launch(args=ENGINE_ARGS[config["engine"]])' in source


def test_the_charter_says_a_card_for_firefox_runs_there() -> None:
    text = " ".join(CHARTER.read_text(encoding="utf-8").split())

    assert "Karta, ktorá menuje Firefox, beží vo Firefoxe — riadok „Prehliadač karty“ ti to povie." in text
