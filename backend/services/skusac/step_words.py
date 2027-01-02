"""What Tester UAT does at each step, said as a sentence about the screen — never as the browser command (DEV-1037).

29.12.2026 the panel of Tester on the UAT page listed its steps as it sent them to the browser — „click role=row[name~=
'BAV-2026-01-00012'] >> role=button[name='Otvoriť']“, „evaluate (()=>{const r=document.querySelector('tbody tr');…“.
Director: „tam kde beží práca agenta chcel by som aby vyzerala tak ako máme urobenú "ŽIVÚ KOMUNIKÁCIU" agenta
v Riadiacom centre.“ Each tool of :mod:`.tools` has its sentence here, in one place: a tool without one is not built
(:func:`of`). The sentence is made of the step's arguments only, and it passes the same secret filter as before.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable, Optional
from urllib.parse import urlsplit

#: The longest name of a thing on the screen a sentence quotes.
NAME_CHARS = 60


@dataclass(frozen=True)
class _Word:
    """A thing on the screen in the three forms a sentence needs."""

    nominative: str
    accusative: str
    locative: str


_ELEMENT = _Word("prvok", "prvok", "prvku")
_FIELD = _Word("pole", "pole", "poli")
_LIST = _Word("zoznam", "zoznam", "zozname")
_CELL = _Word("bunka", "bunku", "bunke")
_SWITCH = _Word("prepínač", "prepínač", "prepínači")
_TAB = _Word("záložka", "záložku", "záložke")
_MENU = _Word("ponuka", "ponuku", "ponuke")
_DIALOG = _Word("dialóg", "dialóg", "dialógu")
_TABLE = _Word("tabuľka", "tabuľku", "tabuľke")
_MESSAGE = _Word("hlásenie", "hlásenie", "hlásení")
_PART = _Word("časť obrazovky", "časť obrazovky", "časti obrazovky")

#: The roles of the accessibility tree the agent names things by (``role=button[name='Uložiť']``).
_ROLES: dict[str, _Word] = {
    "button": _Word("tlačidlo", "tlačidlo", "tlačidle"),
    "link": _Word("odkaz", "odkaz", "odkaze"),
    "row": _Word("riadok", "riadok", "riadku"),
    "cell": _CELL,
    "gridcell": _CELL,
    "columnheader": _Word("hlavička stĺpca", "hlavičku stĺpca", "hlavičke stĺpca"),
    "textbox": _FIELD,
    "spinbutton": _FIELD,
    "searchbox": _Word("pole hľadania", "pole hľadania", "poli hľadania"),
    "combobox": _LIST,
    "listbox": _LIST,
    "list": _LIST,
    "option": _Word("možnosť", "možnosť", "možnosti"),
    "listitem": _Word("položka", "položku", "položke"),
    "checkbox": _Word("políčko", "políčko", "políčku"),
    "radio": _SWITCH,
    "switch": _SWITCH,
    "tab": _TAB,
    "tabpanel": _TAB,
    "menuitem": _Word("položka ponuky", "položku ponuky", "položke ponuky"),
    "menu": _MENU,
    "menubar": _MENU,
    "navigation": _MENU,
    "dialog": _DIALOG,
    "alertdialog": _DIALOG,
    "heading": _Word("nadpis", "nadpis", "nadpise"),
    "main": _Word("obrazovka", "obrazovku", "obrazovke"),
    "table": _TABLE,
    "grid": _TABLE,
    "img": _Word("obrázok", "obrázok", "obrázku"),
    "alert": _MESSAGE,
    "status": _MESSAGE,
    "form": _Word("formulár", "formulár", "formulári"),
    "region": _PART,
    "article": _PART,
    "group": _Word("skupina", "skupinu", "skupine"),
    "toolbar": _Word("panel nástrojov", "panel nástrojov", "paneli nástrojov"),
    "banner": _Word("hlavička", "hlavičku", "hlavičke"),
    "slider": _Word("posuvník", "posuvník", "posuvníku"),
    "tooltip": _Word("bublina", "bublinu", "bubline"),
    "paragraph": _Word("odsek", "odsek", "odseku"),
}
#: The HTML elements a CSS selector may start with, by the role they have.
_TAGS = {
    "button": "button",
    "a": "link",
    "tr": "row",
    "td": "cell",
    "th": "columnheader",
    "input": "textbox",
    "textarea": "textbox",
    "select": "combobox",
    "option": "option",
    "table": "table",
    "img": "img",
    "li": "listitem",
    "ul": "list",
    "ol": "list",
    "dialog": "dialog",
    "nav": "navigation",
    "form": "form",
    "main": "main",
    **{f"h{n}": "heading" for n in range(1, 7)},
}

_QUOTED = r"""(?:"([^"]*)"|'([^']*)'|/([^/]*)/[a-z]*)"""
_ROLE = re.compile(r"^(?:internal:)?role=([a-z]+)")
_NAME = re.compile(r"\[\s*name\s*[~*^$|]?=\s*" + _QUOTED + r"\s*[is]?\s*\]")
_BY_TEXT = re.compile(r"^(?:internal:)?(text|label|placeholder|title|alt)\s*=\s*(?:" + _QUOTED + r"|(.+))$")
_HAS_TEXT = re.compile(r":(?:has-text|text-is|text)\(\s*" + _QUOTED + r"\s*\)")
_ATTRIBUTE = re.compile(
    r"\[\s*(aria-label|placeholder|title|alt|name)\s*[~*^$|]?=\s*(?:" + _QUOTED + r"|([^\]\s]+))\s*[is]?\s*\]"
)
_TAG = re.compile(r"^([a-z][a-z0-9]*)\b")
#: ``button "Spustiť"`` — a role and its name, as the accessibility tree reads them.
_ROLE_AND_NAME = re.compile(r'^([a-z]+)\s+"([^"]*)"')
_ROLE_ATTRIBUTE = re.compile(r"""\[\s*role\s*=\s*["']?([a-z]+)""")
#: Which of several alike things (``>> nth=1``) — the position, not a thing of its own.
_NTH = re.compile(r"^nth=(-?\d+)$")
_XPATH_TAG = re.compile(r"/(?:[a-z-]+::)?([a-z][a-z0-9]*)")
_XPATH_NAME = re.compile(
    r"""(?:text\(\)|normalize-space\(\.?\)|@aria-label|@placeholder|@title)\s*=\s*["']([^"']*)["']"""
    r"""|contains\(\s*(?:\.|text\(\)|@aria-label)\s*,\s*["']([^"']*)["']\s*\)"""
)


def _first(match: re.Match[str]) -> str:
    return next((g for g in match.groups() if g is not None), "")


def _name(text: str) -> Optional[str]:
    text = " ".join(text.split())
    if not text:
        return None
    return text if len(text) <= NAME_CHARS else text[: NAME_CHARS - 1] + "…"


def _role_word(name: str) -> _Word:
    return _ROLES.get(name) or _ROLES.get(_TAGS.get(name, ""), _ELEMENT)


def _xpath(expression: str) -> tuple[_Word, Optional[str]]:
    """An XPath as its last element and the last text it names (``//h2[…]/following::button[text()='Spustiť']``)."""
    tags = _XPATH_TAG.findall(expression)
    names = [next(g for g in found if g) for found in _XPATH_NAME.findall(expression) if any(found)]
    return (_role_word(tags[-1]) if tags else _ELEMENT), (_name(names[-1]) if names else None)


def _part(part: str) -> tuple[_Word, Optional[str]]:
    """One link of a selector (``role=row[name~='X']``, ``text=Uložiť``, ``button:has-text("OK")``) as a thing."""
    part = part.strip()
    if part.startswith("css="):
        part = part[len("css=") :].strip()
    if part.startswith(("xpath=", "//", "(//")):
        return _xpath(part.removeprefix("xpath="))
    if role_and_name := _ROLE_AND_NAME.match(part):
        return _role_word(role_and_name.group(1)), _name(role_and_name.group(2))
    if role := _ROLE.match(part):
        named = _NAME.search(part)
        return _ROLES.get(role.group(1), _ELEMENT), _name(_first(named)) if named else None
    if by_text := _BY_TEXT.match(part):
        said = next((g for g in by_text.groups()[1:] if g is not None), "")
        return (_FIELD if by_text.group(1) in ("label", "placeholder") else _ELEMENT), _name(said.strip("\"'"))
    tag = _TAG.match(part)
    word = _ROLES[_TAGS[tag.group(1)]] if tag and tag.group(1) in _TAGS else _ELEMENT
    if word is _ELEMENT and (role_attribute := _ROLE_ATTRIBUTE.search(part)):
        word = _ROLES.get(role_attribute.group(1), _ELEMENT)
    if has_text := _HAS_TEXT.search(part):
        return word, _name(_first(has_text))
    if attribute := _ATTRIBUTE.search(part):
        kind = attribute.group(1)
        said = next((g for g in attribute.groups()[1:] if g is not None), "")
        return (_FIELD if kind == "placeholder" and word is _ELEMENT else word), _name(said)
    return word, None


@dataclass(frozen=True)
class _Thing:
    """What a selector points at, and where on the screen."""

    word: _Word
    name: Optional[str]
    within: str
    #: Which of several alike things, counted from 0 (``>> nth=1``); ``None`` when the selector does not say.
    nth: Optional[int] = None

    def form(self, case: str) -> str:
        """The thing in *case* (``nominative``, ``accusative``, ``locative``), with where it is."""
        quoted = f"„{self.name}“"
        if self.word is _ELEMENT:
            said = quoted if self.name else f"{getattr(_ELEMENT, case)} na obrazovke"
        else:
            said = f"{getattr(self.word, case)} {quoted}" if self.name else getattr(self.word, case)
        order = f"{self.nth + 1}. " if self.nth is not None and self.nth >= 0 else ""
        return order + said + self.within


def _thing(selector: Any) -> _Thing:
    parts: list[tuple[_Word, Optional[str]]] = []
    nth: Optional[int] = None
    for raw in str(selector or "").split(">>"):
        raw = raw.strip()
        if position := _NTH.match(raw):
            nth = int(position.group(1))
        elif raw and not raw.startswith("visible="):
            parts.append(_part(raw))
            nth = None
    if not parts:
        return _Thing(_ELEMENT, None, "")
    word, name = parts[-1]
    within = ""
    for outer_word, outer_name in reversed(parts[:-1]):
        if outer_name:
            within = f" pri „{outer_name}“"
            break
        if outer_word is not _ELEMENT and not within:
            within = f" v {outer_word.locative}"
    return _Thing(word, name, within, nth)


_WHO = {"admin": "ako správca", "user": "ako používateľ"}
_WINDOW = {"admin": "okna správcu", "user": "okna používateľa"}
_RESULTS = {"vyskusane": "funguje", "nefunguje": "nefunguje", "pre_cloveka": "pre človeka"}


def _address(url: Any) -> str:
    parts = urlsplit(str(url or ""))
    return f"{parts.hostname or ''}{parts.path if parts.path not in ('', '/') else ''}" or "stránku"


def _sign_in(a: dict) -> str:
    said = " ".join(filter(None, ["prihlasuje sa", _WHO.get(str(a.get("account")), "")]))
    host = urlsplit(str(a.get("address") or "")).hostname
    if host:
        said += f" na {host}"
    said += " v anglickom prehliadači" if a.get("language") == "en" else ""
    return said + (" v dotykovom okne telefónu" if a.get("touch") else "")


def _come_back(a: dict) -> str:
    """DEV-1088 — „odkladá kartu na 00:05“."""
    at = _name(str(a.get("at") or ""))
    return f"odkladá kartu na {at}" if at else "odkladá kartu na neskôr"


def _press(a: dict) -> str:
    said = f"stlačí kláves {_name(str(a.get('key') or '')) or ''}".rstrip()
    return said + (f" v {_thing(a['selector']).form('locative')}" if a.get("selector") else "")


def _select(a: dict) -> str:
    thing = _thing(a.get("selector"))
    value = _name(str(a.get("value") or ""))
    said = f"vyberá „{value}“" if value else "vyberá možnosť"
    where = thing.form("locative") if thing.name or thing.word is not _ELEMENT else "zozname" + thing.within
    return f"{said} v {where}"


def _wait(a: dict) -> str:
    if not a.get("selector"):
        try:
            seconds = max(int(a.get("ms") or 1000), 0) / 1000
        except (TypeError, ValueError):
            seconds = 1
        return f"čaká {seconds:g} s".replace(".", ",")
    thing = _thing(a["selector"])
    if a.get("state") in ("hidden", "detached"):
        return f"čaká, kým zmizne {thing.form('nominative')}"
    return f"čaká na {thing.form('accusative')}"


def _screenshot(a: dict) -> str:
    if a.get("selector"):
        return f"robí snímku — {_thing(a['selector']).form('nominative')}"
    return "robí snímku celej stránky" if a.get("full_page") else "robí snímku obrazovky"


def _viewport(a: dict) -> str:
    width, height = a.get("width"), a.get("height") or 900
    if not isinstance(width, int):
        return "mení veľkosť okna"
    return f"mení veľkosť okna na {width}×{height}" + (" (ako mobil)" if width < 768 else "")


def _window_place(a: dict) -> str:
    """DEV-1132 — „presúva okno na 200, 120 a mení jeho veľkosť na 1000×700“."""

    def side(name: str) -> str:
        return str(a[name]) if isinstance(a.get(name), int) else "…"

    moved = isinstance(a.get("left"), int) or isinstance(a.get("top"), int)
    sized = isinstance(a.get("width"), int) or isinstance(a.get("height"), int)
    where, size = f"{side('left')}, {side('top')}", f"{side('width')}×{side('height')}"
    if moved and sized:
        return f"presúva okno na {where} a mení jeho veľkosť na {size}"
    if sized:
        return f"mení veľkosť okna na {size}"
    return f"presúva okno na {where}" if moved else "presúva okno"


def _tab(a: dict) -> str:
    index = a.get("index")
    return f"prepína na kartu prehliadača č. {index + 1}" if isinstance(index, int) else "prepína kartu prehliadača"


def _evaluate(a: dict) -> str:
    expression = str(a.get("expression") or "")
    if re.search(r"getComputedStyle|\.style\b|color|font", expression, re.IGNORECASE):
        return "kontroluje vzhľad na stránke (farby, písmo)"
    return "zisťuje na stránke, čo obrazovka neukáže"


def _upload(a: dict) -> str:
    name = _name(str(a.get("file") or "").rsplit("/", 1)[-1])
    return f"nahráva súbor {name}" if name else "nahráva súbor"


def _folder(a: dict) -> str:
    if a.get("text") is None:
        return "číta skúšobný priečinok"
    name = _name(str(a.get("path") or "").replace("\\", "/").rsplit("/", 1)[-1])
    return f"pripravuje v skúšobnom priečinku súbor {name}" if name else "pripravuje súbor v skúšobnom priečinku"


def _api(a: dict) -> str:
    """DEV-1074 — the key by its name only; its value the tool never takes from the agent."""
    method = str(a.get("method") or "GET").upper()
    path = urlsplit(str(a.get("path") or "")).path or "/"
    key = f"s kľúčom {a['key']}" if a.get("key") else "bez kľúča"
    return f"volá rozhranie aplikácie {method} {path} {key}"


def _send_mail(a: dict) -> str:
    """DEV-1128 — „posiela e-mailom súbor 2612501.pdf do schránky faktury@firma.sk“; DEV-1286 — without an address
    to the mailbox the app downloads, which a card proved."""
    name = _name(str(a.get("file") or "").rsplit("/", 1)[-1])
    to = _name(str(a.get("to") or ""))
    said = f"posiela e-mailom súbor {name}" if name else "posiela e-mail so súborom"
    if to:
        return f"{said} do schránky {to}"
    return f"{said} do schránky aplikácie" if name else said


def _bank_statement(a: dict) -> str:
    """DEV-1073 — „vkladá výpis vypis_0084.xml do skúšobnej banky UAT“."""
    name = _name(str(a.get("file") or "").rsplit("/", 1)[-1])
    return f"vkladá výpis {name} do skúšobnej banky UAT" if name else "vkladá výpis do skúšobnej banky UAT"


#: DEV-1017 — whose mail the tool ``mail`` reads.
_MAIL = {"admin": "číta poštu konta správcu", "user": "číta poštu konta bežného používateľa"}
#: DEV-1381 — whose password ``fill_password`` puts into a field.
_ACCOUNT_OF = {"admin": "konta správcu", "user": "konta bežného používateľa"}


#: Every tool of Tester and its sentence — the arguments in, a sentence about the screen out.
SENTENCES: dict[str, Callable[[dict], str]] = {
    "sign_in": _sign_in,
    "open": lambda a: f"otvára {_address(a.get('url'))}",
    "click": lambda a: f"klikne na {_thing(a.get('selector')).form('accusative')}",
    "tap": lambda a: f"ťukne na {_thing(a.get('selector')).form('accusative')}",
    "print_file": lambda a: f"tlačí súbor {_name(str(a.get('file') or '')) or ''}".rstrip(),
    "fill": lambda a: f"vypĺňa {_thing(a.get('selector')).form('accusative')}",
    "fill_password": lambda a: f"vkladá heslo {_ACCOUNT_OF.get(str(a.get('account')), 'svojho konta')}",
    "press": _press,
    "select": _select,
    "check": lambda a: (
        f"{'zaškrtáva' if a.get('checked', True) else 'odškrtáva'} {_thing(a.get('selector')).form('accusative')}"
    ),
    "hover": lambda a: f"ukazuje myšou na {_thing(a.get('selector')).form('accusative')}",
    "read": lambda a: f"číta {_thing(a['selector']).form('accusative')}" if a.get("selector") else "číta obrazovku",
    "wait": _wait,
    "screenshot": _screenshot,
    "viewport": _viewport,
    "window_place": _window_place,
    "clipboard": lambda a: "číta schránku",
    "back": lambda a: "vracia sa o krok späť",
    "reload": lambda a: "obnovuje stránku",
    "tab": _tab,
    "window": lambda a: f"prepína do {_WINDOW.get(str(a.get('account')), 'iného okna')}",
    "dialog": lambda a: "najbližší dialóg prijme" if a.get("accept", True) else "najbližší dialóg zatvorí",
    "evaluate": _evaluate,
    "upload": _upload,
    "folder": _folder,
    "api": _api,
    "mail": lambda a: _MAIL.get(str(a.get("account")), "číta poštu kont Testera"),
    "send_mail": _send_mail,
    "bank_statement": _bank_statement,
    "bank_sign": lambda a: "podpisuje v skúšobnej banke UAT posledný odovzdaný príkaz",
    "plane": lambda a: "číta tikety v skúšobnom Plane UAT",
    "come_back": _come_back,
    "record_result": lambda a: (
        f"zapisuje výsledok: {_RESULTS[str(a.get('result'))]}" if a.get("result") in _RESULTS else "zapisuje výsledok"
    ),
}


def of(tool: str) -> Callable[[dict], str]:
    """The sentence of *tool* — a :class:`KeyError` for a tool without one, so it cannot be built."""
    return SENTENCES[tool]
