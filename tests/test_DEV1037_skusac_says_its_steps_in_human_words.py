"""DEV-1037 — every step of Tester UAT is said as a sentence about the screen, never as the browser command.

29.12.2026 the panel of Tester on the UAT page listed „click role=row[name~='BAV-2026-01-00012'] >> role=button[name=
'Otvoriť']“ and „evaluate (()=>{const r=document.querySelector('tbody tr');…“. Director: „tam kde beží práca agenta
chcel by som aby vyzerala tak ako máme urobenú "ŽIVÚ KOMUNIKÁCIU" agenta v Riadiacom centre.“ — approved in the
package 6.3.0.
"""

from __future__ import annotations

import asyncio
import re

import pytest

from backend.services.poradca.mcp_server import McpServer
from backend.services.poradca.secrets_filter import REDACTED, SecretFilter
from backend.services.skusac import step_words, tools
from tests.test_DEV980_skusac_tries_the_cards import _card

#: What a sentence must never carry: a selector, a script or an address of an element in the page's code.
CODE = re.compile(
    r"role=|>>|=>|[{}\[\]]|querySelector|xpath|css=|:has-text|document\.|nth=|#[a-z]|\b(?:sign_in|record_result|None)\b"
)

#: The selectors the agent wrote in the runs of 28 and 29.12.2026, and the other forms it may write.
SELECTORS = [
    "role=row[name~='BAV-2026-01-00012'] >> role=button[name='Otvoriť']",
    "role=button[name='Spustiť'] >> nth=1",
    'role=dialog >> role=button[name="Zrušiť"i]',
    "role=link[name=/Faktúry/i]",
    "role=textbox >> nth=3",
    "role=main",
    "text=Uložiť",
    'button:has-text("Pridať")',
    'button "Spustiť" >> nth=0',
    "label=Meno",
    "placeholder=dd.mm.rrrr >> nth=1",
    "input[placeholder='Hľadať']",
    "css=input[type='number'] >> nth=0",
    "css=#a-from",
    "css=[role=tabpanel]",
    "#root > div.card:nth-child(2) > button.btn-primary",
    "xpath=//h2[text()='NEX Finance']/following::button[normalize-space()='Spustiť'][1]",
    "xpath=//code[text()='fin_smtp_host']/ancestor::div[.//input][1]//input",
    "xpath=(//button[normalize-space()='Uložiť' and not(@disabled)])[last()]",
    "",
]
EXPRESSIONS = [
    "(()=>{const r=document.querySelector('tbody tr');return getComputedStyle(r).backgroundColor})()",
    "document.title",
    "[...document.querySelectorAll('tr')].length",
]


def _built() -> dict:
    _card_session, _browser, built = _card()
    return built


def _arguments() -> list[dict]:
    """Every argument a tool may get, in the shapes the agent writes them."""
    some = [{"selector": s} for s in SELECTORS]
    some += [{"selector": s, "value": "EUR", "state": state} for s in SELECTORS for state in ("visible", "hidden")]
    some += [{"expression": e} for e in EXPRESSIONS]
    some += [
        {},
        {"url": "https://uat-mager-finance.icc.sk/bank/statements?from=2026-01-01"},
        {"account": "admin", "address": "https://uat-mager-manager.icc.sk/login", "language": "en"},
        {"account": "user"},
        {"key": "Enter", "selector": SELECTORS[0]},
        {"ms": 2500},
        {"full_page": True},
        {"width": 390, "height": 844},
        {"index": 1},
        {"accept": False},
        {"file": "faktury/BAV-2026-01-00012.pdf", "selector": "input[type=file]"},
        {"result": "pre_cloveka", "said": "x"},
        {"checked": False, "selector": SELECTORS[0]},
    ]
    return some


# --- one sentence for every tool, in one place ------------------------------------------------------------------------


def test_every_tool_of_skusac_takes_its_sentence_from_one_place() -> None:
    built = _built()

    assert set(step_words.SENTENCES) == set(built), "a sentence for each tool, and no sentence of a tool that is gone"
    assert all(tool.target is step_words.of(name) for name, tool in built.items())


def test_a_tool_without_a_sentence_is_not_built(monkeypatch) -> None:
    monkeypatch.delitem(step_words.SENTENCES, "click")

    with pytest.raises(KeyError, match="click"):
        _built()


def test_no_sentence_carries_a_selector_or_a_script() -> None:
    leaks = [
        (name, args, said)
        for name in step_words.SENTENCES
        for args in _arguments()
        if (said := step_words.of(name)(args)) and CODE.search(said)
    ]

    assert leaks == []
    assert all(step_words.of(name)({}) for name in step_words.SENTENCES), "every tool says something without arguments"


# --- what the Manažér reads -------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("tool", "args", "said"),
    [
        ("click", {"selector": SELECTORS[0]}, "klikne na tlačidlo „Otvoriť“ pri „BAV-2026-01-00012“"),
        ("click", {"selector": SELECTORS[1]}, "klikne na 2. tlačidlo „Spustiť“"),
        ("click", {"selector": SELECTORS[2]}, "klikne na tlačidlo „Zrušiť“ v dialógu"),
        ("click", {"selector": SELECTORS[3]}, "klikne na odkaz „Faktúry“"),
        ("click", {"selector": SELECTORS[6]}, "klikne na „Uložiť“"),
        ("click", {"selector": SELECTORS[15]}, "klikne na prvok na obrazovke"),
        ("click", {"selector": SELECTORS[16]}, "klikne na tlačidlo „Spustiť“"),
        ("fill", {"selector": SELECTORS[9], "value": "tajné-heslo-123"}, "vypĺňa pole „Meno“"),
        ("fill", {"selector": SELECTORS[17], "value": "smtp"}, "vypĺňa pole „fin_smtp_host“"),
        ("fill", {"selector": SELECTORS[10], "value": "1.1.2026"}, "vypĺňa 2. pole „dd.mm.rrrr“"),
        ("read", {"selector": "role=main"}, "číta obrazovku"),
        ("read", {"selector": "css=main"}, "číta obrazovku"),
        ("fill", {"selector": SELECTORS[12], "value": "3"}, "vypĺňa 1. pole"),
        ("read", {}, "číta obrazovku"),
        ("evaluate", {"expression": EXPRESSIONS[0]}, "kontroluje vzhľad na stránke (farby, písmo)"),
        ("evaluate", {"expression": EXPRESSIONS[1]}, "zisťuje na stránke, čo obrazovka neukáže"),
        ("screenshot", {}, "robí snímku obrazovky"),
        ("screenshot", {"full_page": True}, "robí snímku celej stránky"),
        ("sign_in", {"account": "admin"}, "prihlasuje sa ako správca"),
        (
            "sign_in",
            {"account": "user", "address": "https://uat-mager-manager.icc.sk/login", "language": "en"},
            "prihlasuje sa ako používateľ na uat-mager-manager.icc.sk v anglickom prehliadači",
        ),
        (
            "open",
            {"url": "https://uat-mager-finance.icc.sk/bank/statements?x=1"},
            "otvára uat-mager-finance.icc.sk/bank/statements",
        ),
        ("select", {"selector": "role=combobox[name='Mena']", "value": "EUR"}, "vyberá „EUR“ v zozname „Mena“"),
        ("press", {"key": "Enter", "selector": "role=textbox[name='Hľadať']"}, "stlačí kláves Enter v poli „Hľadať“"),
        ("check", {"selector": "role=checkbox[name='Aktívny']", "checked": False}, "odškrtáva políčko „Aktívny“"),
        ("hover", {"selector": "role=cell[name='12,50 €'] >> role=img"}, "ukazuje myšou na obrázok pri „12,50 €“"),
        ("wait", {"selector": "role=dialog", "state": "hidden"}, "čaká, kým zmizne dialóg"),
        ("wait", {"ms": 2500}, "čaká 2,5 s"),
        ("viewport", {"width": 390, "height": 844}, "mení veľkosť okna na 390×844 (ako mobil)"),
        ("tab", {"index": 1}, "prepína na kartu prehliadača č. 2"),
        ("window", {"account": "user"}, "prepína do okna používateľa"),
        ("dialog", {"accept": False}, "najbližší dialóg zatvorí"),
        ("upload", {"file": "faktury/BAV-2026-01-00012.pdf"}, "nahráva súbor BAV-2026-01-00012.pdf"),
        ("record_result", {"result": "nefunguje", "said": "x"}, "zapisuje výsledok: nefunguje"),
        ("back", {}, "vracia sa o krok späť"),
        ("reload", {}, "obnovuje stránku"),
    ],
)
def test_a_step_is_said_as_what_happens_on_the_screen(tool, args, said) -> None:
    assert step_words.of(tool)(args) == said


def test_what_is_typed_into_a_field_is_never_said() -> None:
    said = step_words.of("fill")({"selector": "label=Heslo", "value": "tajne-heslo-123"})

    assert said == "vypĺňa pole „Heslo“"


# --- the server records the sentence, through the same secret filter --------------------------------------------------


def test_the_step_recorded_for_the_panel_is_the_sentence_with_secrets_hidden(tmp_path) -> None:
    built = _built()
    recorded: list[tuple[str, str]] = []

    async def on_step(tool: str, target: str) -> None:
        recorded.append((tool, target))

    server = McpServer(str(tmp_path / "s.sock"), list(built.values()), SecretFilter(["Heslo-Prihlasenia-42"]), on_step)
    asyncio.run(server._call("click", {"selector": SELECTORS[0]}))
    asyncio.run(server._call("click", {"selector": "role=button[name='Heslo-Prihlasenia-42']"}))

    assert recorded == [
        ("click", "klikne na tlačidlo „Otvoriť“ pri „BAV-2026-01-00012“"),
        ("click", f"klikne na tlačidlo „{REDACTED}“"),
    ]


def test_the_tools_module_says_no_step_on_its_own() -> None:
    source = open(tools.__file__, encoding="utf-8").read()

    assert "lambda a:" not in source, "a step's words live in step_words, not beside a tool"
