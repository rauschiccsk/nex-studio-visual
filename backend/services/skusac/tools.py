"""The tools of Tester UAT for one card: the fenced browser, signing in and the card's result (DEV-980).

The backend serves them on the card's unix socket (:class:`backend.services.poradca.mcp_server.McpServer`); every answer
passes the secret filter, and the browser has already masked the passwords (:mod:`.browser`). A card has a cap of
steps: past it every tool but the result says so — the rule of when to stop is the backend's, not a promise in the
prompt.
"""

from __future__ import annotations

import asyncio
import base64
import json
import re
import textwrap
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional
from urllib.parse import urlsplit

from backend.config.settings import settings
from backend.core.local_time import local_time
from backend.db.models.skusac import (
    BROKEN,
    HUMAN,
    REASON_ACCOUNT,
    REASON_COCKPIT,
    REASON_CONNECTION,
    REASON_DATA,
    REASON_DEVICE,
    REASON_JUDGEMENT,
    REASON_OTHER,
    REASON_OUTSIDE,
    REASON_STATE,
    REASON_STOPPED,
    REASON_TESTER,
    REASON_TIME,
    TESTED,
)
from backend.services import uat_bank, uat_mail_server, uat_mailbox, uat_plane
from backend.services.poradca.mcp_server import Tool, ToolError, ToolOutput
from backend.services.skusac import accounts, step_words

#: What the agent writes as a result, and what it records.
RESULTS = {"vyskusane": TESTED, "nefunguje": BROKEN, "pre_cloveka": HUMAN}
#: DEV-1129 — the kind of reason of a card for a person, as the agent writes it, and what it records. DEV-1270 —
#: „konto“: Tester's own account cannot do the card (it waits for approval, has no rights, cannot sign in). DEV-1331 —
#: no „ine“ any more: each kind says who answers the card — the project's test set (udaje, stav, konto), a person
#: (posudenie, zariadenie), the customer or the world outside the app (napojenie, mimo), the cockpit (tester).
REASONS = {
    "udaje": REASON_DATA,
    "stav": REASON_STATE,
    "konto": REASON_ACCOUNT,
    "posudenie": REASON_JUDGEMENT,
    "zariadenie": REASON_DEVICE,
    "napojenie": REASON_CONNECTION,
    "mimo": REASON_OUTSIDE,
    "tester": REASON_TESTER,
}
#: DEV-1129 — the kind of reason as the Manažér reads it beside the result on the UAT page; DEV-1331 — also the kinds
#: only the runner records, and „iný dôvod“ of the results recorded before.
REASON_SAID = {
    REASON_DATA: "chýbajú údaje či súbor",
    REASON_STATE: "UAT nevie navodiť potrebný stav",
    REASON_ACCOUNT: "konto Testera nemá prístup",
    REASON_JUDGEMENT: "treba posúdenie človekom",
    REASON_DEVICE: "chýba zariadenie",
    REASON_CONNECTION: "chýba napojenie",
    REASON_OUTSIDE: "závisí od niečoho mimo aplikácie",
    # DEV-1385 — the Director 02.01.2027: not „pre človeka“, „pre opravu v novej verzii“ — of NEX Studio Visual.
    REASON_TESTER: "na opravu v novej verzii NEX Studio Visual",
    REASON_COCKPIT: "chyba NEX Studio Visual",
    REASON_TIME: "došiel čas",
    REASON_STOPPED: "beh zastavil Manažér",
    REASON_OTHER: "iný dôvod",
}
NO_REASON = (
    "Pri „pre_cloveka“ povedz aj druh dôvodu (reason): "
    + ", ".join(f"„{word}“" for word in REASONS)
    + " — chýbajúce údaje, stav či konto idú tiketom do rýchlej opravy projektu."
)
#: The accounts the agent asks for, by the role they have in the app — each run has its own two (DEV-1126,
#: :attr:`CardSession.run_accounts`).
ACCOUNT_ROLES = (accounts.ADMIN_ROLE, accounts.USER_ROLE)
#: DEV-1132 — the window's place and size a step names (``window_place``).
PLACE_SIDES = ("left", "top", "width", "height")
#: DEV-983 — the browser language a sign-in's window may speak, as the agent names it.
LANGUAGES = {"sk": "sk-SK", "en": "en-US"}
_EVENTS = {
    "failed_requests": "Neúspešné požiadavky",
    "console_errors": "Chyby v konzole",
    "dialogs": "Dialógy (zatvorené, ak si ich neprijal)",
    "downloads": "Stiahnuté súbory",
    "new_tabs": "Nové karty",
}


def size_words(size: Optional[int]) -> str:
    """A file's size as a person says it — „812 B“, „1,2 kB“, „3,4 MB“."""
    if size is None:
        return "veľkosť neznáma"
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} kB".replace(".", ",")
    return f"{size / (1024 * 1024):.1f} MB".replace(".", ",")


def download_said(item: Any) -> str:
    """DEV-1069 — a downloaded file as the agent reads it: its name, size and kind, then its text when it is text."""
    if not isinstance(item, dict):
        return str(item)
    kind = f", {item['kind']}" if item.get("kind") else ""
    head = f"{item.get('file') or 'súbor bez mena'} ({size_words(item.get('bytes'))}{kind})"
    if item.get("text") is not None:
        part = f", prečítaných prvých {size_words(item['read_bytes'])}" if item.get("read_bytes") else ""
        return f"{head}{part} — obsah:\n{item['text']}"
    if item.get("kind"):
        return f"{head} — obsah nie je text, stroj ho neprečíta"
    return f"{head} — súbor sa nepodarilo prečítať"


#: DEV-1074 — the methods an interface is called with.
API_METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")

#: DEV-1128 — one e-mail address, as an app's mail-settings screen shows its mailbox: no name, no second address,
#: nothing that would end a header.
MAIL_ADDRESS = re.compile(r"[^@\s<>,;\"']+@[^@\s<>,;\"']+")
#: DEV-1128 — the subject and the text of the e-mail ``send_mail`` sends, when the agent gives none.
MAIL_SUBJECT = "Súbor {file} zo skúšobnej sady"
MAIL_TEXT = "V prílohe je súbor {file} zo skúšobnej sady verzie. Poslal ho Tester UAT z NEX Studio Visual."
#: DEV-1286 — ``send_mail`` without an address in an installation whose mailbox no card has proved yet.
NO_MAILBOX = (
    "Schránku, ktorú aplikácia v tejto inštalácii sťahuje, Tester ešte nepozná — žiadna karta na ňu zatiaľ úspešne "
    "neposlala. Nájdi ju na obrazovke nastavení pošty aplikácie a zadaj ju (to)."
)

#: DEV-1073 — a bank tool in an installation the cockpit has not pointed at the test bank of UAT.
NO_BANK = (
    "Aplikácia v UAT nie je napojená na skúšobnú banku UAT — jej nastavenia banky nemajú značku @uat-bank. Kartu, "
    "ktorá banku potrebuje, zapíš „pre_cloveka“ s týmto dôvodom."
)

#: DEV-1304 — the tool ``plane`` in a run without the test Plane of UAT.
NO_PLANE = (
    "Skúšobný Plane UAT pre túto inštaláciu v tomto behu nie je — kontext ho v časti Plane nemenuje. Kartu, ktorá "
    "potrebuje Plane, zapíš „pre_cloveka“ s týmto dôvodom."
)


def api_url(path: str, addresses: list[str]) -> str:
    """The address an interface is called on: a path on the app's main address, or a whole address of the app itself."""
    if path.startswith("/") and addresses:
        return addresses[0].rstrip("/") + path
    own = {urlsplit(a).hostname for a in addresses}
    if path.startswith(("https://", "http://")) and urlsplit(path).hostname in own:
        return path
    raise ToolError("Rozhranie volám len na adrese skúšanej aplikácie: " + (", ".join(addresses) or "žiadna") + ".")


def folder_said(entries: list[dict[str, Any]]) -> str:
    """DEV-1070 — the test folders as the agent reads them: each folder, and each file like a downloaded one."""
    if not entries:
        return "Skúšobné priečinky sú prázdne — aplikácia ešte priečinok nevybrala alebo doň nič nezapísala."
    said = [e["path"] if "bytes" not in e else download_said({**e, "file": e["path"]}) for e in entries]
    return "Skúšobné priečinky:\n" + "\n".join(f"- {line}" for line in said)


@dataclass
class Shot:
    png: bytes
    url: Optional[str]


@dataclass
class Mailbox:
    """DEV-1286 — the mailbox the app's UAT installation downloads, as a card proved it (:class:`SkusacMailbox`): the
    card that sent a file there and passed, and when."""

    address: str
    item: str
    at: datetime

    def proved(self) -> str:
        """„overila ju karta „Faktúra poslaná e-mailom“ 31.12.2026“ — where the address comes from."""
        return f"overila ju karta „{self.item}“ {local_time(self.at).strftime('%d.%m.%Y')}"


@dataclass
class CardResult:
    outcome: str
    said: str
    quote: Optional[str]
    screenshot: Optional[bytes]
    url: Optional[str]
    #: DEV-1129 — of a card for a person, the kind of reason (``REASON_*``); ``None`` for any other outcome.
    reason: Optional[str] = None


@dataclass
class ComeBack:
    """DEV-1088 — a card put off to a later time: when the run comes back to it (UTC), what it checks then and what
    the agent did and found until now, which the session that finishes the card is told."""

    at: datetime
    check: str
    so_far: str


def clock(at: datetime) -> str:
    """„00:05“ — a moment on the local clock, as the agent and a person read it."""
    return local_time(at).strftime("%H:%M")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _when(at: object) -> str:
    """„31.12.2026 13:05“ — Plane's ISO time on the local clock; as it is when it is no time."""
    try:
        return local_time(datetime.fromisoformat(str(at).replace("Z", "+00:00"))).strftime("%d.%m.%Y %H:%M")
    except ValueError:
        return str(at)


def plane_text(found: dict) -> str:
    """DEV-1304 — the installation's workspace in the test Plane of UAT as the agent reads it
    (:func:`uat_plane.read`)."""
    issues = found.get("issues") or []
    lines = [
        f"Skúšobný Plane UAT — pracovný priestor {found.get('workspace')}, projekt {found.get('project')}",
        f"Stavy: {', '.join(found.get('states') or [])}",
        f"Štítky: {', '.join(found.get('labels') or [])}",
        f"Tikety ({len(issues)}):" if issues else "Tikety: žiadne",
    ]
    for issue in issues:
        labels = ", ".join(issue.get("labels") or []) or "žiadne"
        lines.append(
            f"- {issue.get('key')} „{issue.get('name')}“ · stav {issue.get('state')} · priorita "
            f"{issue.get('priority')} · štítky: {labels} · založený {_when(issue.get('created_at'))}"
        )
        if issue.get("description"):
            lines.append(textwrap.indent(f"Popis: {issue['description']}", "  "))
        for comment in issue.get("comments") or []:
            lines.append(textwrap.indent(f"Komentár {_when(comment.get('created_at'))}: {comment.get('text')}", "  "))
    return "\n".join(lines)


def come_back_at(text: str, now: datetime, until: datetime) -> datetime:
    """DEV-1088 — the moment „HH:MM“ (the local clock) next comes after *now*: refused when it is not a time, sooner
    than a minute from now, or past *until* — the latest the run can come back."""
    found = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", text.strip())
    if found is None:
        raise ToolError("Čas napíš ako HH:MM na miestnych hodinách (napríklad 00:05).")
    here = local_time(now)
    moment = here.replace(hour=int(found[1]), minute=int(found[2]), second=0, microsecond=0)
    if moment <= here:
        moment += timedelta(days=1)
    at = moment.astimezone(timezone.utc)
    if at - now < timedelta(minutes=1):
        raise ToolError(f"Teraz je {clock(now)} — kartu odlož aspoň o minútu neskôr.")
    if at > until:
        raise ToolError(
            f"Teraz je {clock(now)}, ku karte sa najneskôr vrátim o {clock(until)}. Čo sa ukáže až neskôr, zapíš "
            "„pre_cloveka“ s dôvodom."
        )
    return at


@dataclass
class CardSession:
    """One card's browser, accounts and files, and what the agent did with them."""

    browser: Any
    doors: list[accounts.Door]
    #: The card's files of the version's test set, by the name the card gives them.
    files: list[str]
    read_file: Callable[[str], Optional[bytes]]
    steps: int = 0
    url: Optional[str] = None
    shots: list[Shot] = field(default_factory=list)
    result: Optional[CardResult] = None
    #: DEV-1074 — the interface keys of the customer's UAT installation of the app, by their setting's name (values
    #: never go to the agent), and the app's own addresses an interface is called on.
    api_keys: dict[str, str] = field(default_factory=dict)
    app_addresses: list[str] = field(default_factory=list)
    #: DEV-1017 — the e-mail addresses of Tester's accounts in the test mailbox of UAT, by username; empty when the
    #: mailbox is not ready, and then why.
    mail_addresses: dict[str, str] = field(default_factory=dict)
    mailbox_problem: str = ""
    #: DEV-1088 — the latest the run can come back to a card put off (``None``: it cannot) and the card put off now.
    #: DEV-1094 — the parts of the card before this session, each put off (``settings.skusac_come_backs_per_card`` at
    #: most): a session that finishes a card may put it off again while the cap allows.
    come_back_until: Optional[datetime] = None
    come_back: Optional[ComeBack] = None
    parts: list[ComeBack] = field(default_factory=list)
    #: DEV-1126 — the run's two accounts (:func:`accounts.for_project`): the agent names them by their role.
    run_accounts: Optional[accounts.Accounts] = None
    #: DEV-1286 — the mailbox the installation downloads, as a card proved it (``None``: no card has yet), which
    #: ``send_mail`` sends to when the agent gives no address; and where this card sent last — remembered when it
    #: passes.
    mailbox: Optional[Mailbox] = None
    mailed_to: Optional[str] = None
    #: DEV-1073 — the installation's technical user in the test bank of UAT; empty when the app is not pointed at it.
    bank_user: str = ""
    #: DEV-1304 — the installation's workspace in the test Plane of UAT; empty when the run has none.
    plane_workspace: str = ""

    def file(self, name: Optional[str]) -> bytes:
        """The card's file *name* from the version's test set, as the card names it on its line ``Súbor`` — the one way
        a tool takes a file it hands on (``upload``; DEV-1128 ``send_mail``)."""
        if name not in self.files:
            raise ToolError(
                f"Súbor {name} karta nemenuje; smieš použiť len "
                + (", ".join(self.files) if self.files else "nič — karta súbor nemá")
                + "."
            )
        data = self.read_file(name)
        if data is None:
            raise ToolError(f"Súbor {name} v skúšobnej sade overeného commitu verzie nie je.")
        if len(data) > settings.skusac_upload_mb * 1024 * 1024:
            raise ToolError(f"Súbor {name} je väčší než {settings.skusac_upload_mb} MB.")
        return data

    def username(self, role: Any) -> str:
        """The run's account with *role* as the agent names it — „admin“ or „user“."""
        if role not in ACCOUNT_ROLES:
            raise ToolError("Konto je „admin“ (správca) alebo „user“ (bežný používateľ).")
        if self.run_accounts is None:
            raise ToolError("Tester v tomto behu nemá kontá.")
        return self.run_accounts.username(role)

    def password(self, username: str) -> str:
        """DEV-1381 — the password of the run's account *username* for ``fill_password``: of the door whose address is
        the page's host, else of the first door that has the account (the app's web signs in with the password of its
        administration). Never said to the agent."""
        holding = [d for d in self.doors if username in d.passwords]
        if not holding:
            raise ToolError(f"Heslo konta {username} Tester v tomto behu nemá.")
        host = urlsplit(self.url or "").hostname
        return next((d for d in holding if urlsplit(d.address).hostname == host), holding[0]).passwords[username]

    def count(self) -> None:
        if self.result is not None:
            raise ToolError("Výsledok karty je už zapísaný — skúška tejto karty sa skončila.")
        if self.come_back is not None:
            raise ToolError(f"Karta je odložená do {clock(self.come_back.at)} — teraz už nič nerob.")
        self.steps += 1
        if self.steps > settings.skusac_card_steps:
            raise ToolError(
                f"Strop {settings.skusac_card_steps} krokov na kartu je minutý. Zapíš výsledok (record_result): "
                "čo si zistil, a keď to na rozhodnutie nestačí, „pre_cloveka“ s dôvodom."
            )

    async def step(self, op: str, **params: Any) -> dict[str, Any]:
        self.count()
        answer = await self.browser.step(op, **params)
        if answer.get("url"):
            self.url = str(answer["url"])
        return answer

    async def shot(self, *, full_page: bool = False, selector: Optional[str] = None) -> tuple[int, dict[str, Any]]:
        params: dict[str, Any] = {"full_page": full_page}
        if selector:
            params["selector"] = selector
        answer = await self.step("screenshot", **params)
        if not answer.get("ok") or not answer.get("png"):
            return 0, answer
        self.shots.append(Shot(base64.b64decode(answer["png"]), self.url))
        return len(self.shots), answer


def print_said(printed: dict[str, Any]) -> str:
    """DEV-1392 — a downloaded file printed, as the agent reads it beside the pictures of its pages."""
    pages, first, last = printed.get("pages") or 0, printed.get("first") or 1, printed.get("last") or 0
    shown = f"strana {first}" if first == last else f"strany {first}–{last}"
    lines = [f"Výtlačok súboru {printed.get('file')}: strán {pages}, ukazujem {shown}."]
    asked = printed.get("asked_fonts") or []
    if asked:
        lines.append("Písma, ktoré dokument žiada: " + ", ".join(asked) + ".")
    fonts = [
        f"{f.get('name')} ({', '.join(filter(None, [f.get('type'), 'vložené' if f.get('embedded') else 'nevložené']))})"
        for f in printed.get("fonts") or []
    ]
    lines.append("Písma výtlačku: " + ("; ".join(fonts) if fonts else "žiadne — strany sú len obrázky") + ".")
    if asked:
        lines.append(
            "Dokument vytlačil LibreOffice na stroji Testera; písmo, ktoré tu nie je, nahradil podobným — o písme "
            "dokumentu rozhoduje, čo žiada."
        )
    if last < pages:
        lines.append(f"Ďalšie strany ukáže print_file s first {last + 1}.")
    return "\n".join(lines)


def said(answer: dict[str, Any], run_accounts: Optional[accounts.Accounts] = None) -> str:
    """A browser's answer as the agent reads it — the page, its tabs, what happened on it, and its tree; a window of
    one of the run's accounts (*run_accounts*) by the account's role."""
    lines = []
    if not answer.get("ok"):
        lines.append(f"Krok sa nepodaril: {answer.get('error') or 'bez dôvodu'}")
    if answer.get("url"):
        lines.append(f"Adresa: {answer['url']}")
    if answer.get("title"):
        lines.append(f"Nadpis stránky: {answer['title']}")
    windows = answer.get("windows") or []
    if len(windows) > 1:
        current = answer.get("window")
        listed = ", ".join(f"{_role(w, run_accounts)}{' (toto)' if w == current else ''}" for w in windows)
        lines.append(f"Okná prehliadača (každé konto má svoje): {listed}")
    tabs = answer.get("tabs") or []
    if len(tabs) > 1:
        current = answer.get("tab", 0)
        listed = ", ".join(f"{i}{' (táto)' if i == current else ''} {url}" for i, url in enumerate(tabs))
        lines.append(f"Karty prehliadača: {listed}")
    for key, label in _EVENTS.items():
        if key == "downloads" and answer.get(key):
            lines.append(f"{label}:\n" + "\n".join(f"- {download_said(item)}" for item in answer[key]))
        elif answer.get(key):
            lines.append(f"{label}: " + "; ".join(str(item) for item in answer[key]))
    for key, label in (("signed_in", "Prihlásený"), ("failed_step", "Zlyhal krok"), ("viewport", "Okno")):
        if key in answer:
            lines.append(f"{label}: {answer[key]}")
    if isinstance(answer.get("placed"), dict):  # DEV-1132
        placed = answer["placed"]
        where = (
            f"poloha {placed.get('left')}, {placed.get('top')}; veľkosť {placed.get('width')}×{placed.get('height')}"
        )
        lines.append(f"Okno na obrazovke: {where}")
    if "clipboard" in answer:  # DEV-1132
        lines.append(f"Schránka: {answer['clipboard']}" if answer["clipboard"] else "Schránka je prázdna.")
    if "folder" in answer:
        lines.append(folder_said(answer["folder"]))
    if "api" in answer:
        reply = answer["api"]
        kind = f" ({reply['type']})" if reply.get("type") else ""
        lines.append(f"Odpoveď rozhrania: HTTP {reply.get('status')}{kind}\n{reply.get('body') or ''}".rstrip())
    if "accept_next_dialog" in answer:
        lines.append("Najbližší dialóg prijmem." if answer["accept_next_dialog"] else "Najbližší dialóg zatvorím.")
    if "result" in answer:
        lines.append(f"Výsledok: {answer['result']}")
    if answer.get("text"):
        lines.append(f"Text:\n{answer['text']}")
    if answer.get("tree"):
        lines.append(f"Obrazovka (strom prístupnosti):\n{answer['tree']}")
    if answer.get("tree_error"):
        lines.append(f"Strom obrazovky sa nepodarilo prečítať: {answer['tree_error']}")
    return "\n".join(lines) or "Hotovo."


def _role(username: str, run_accounts: Optional[accounts.Accounts]) -> str:
    """DEV-983 — a window or an address of one of the run's accounts by the account's role, as the agent names it."""
    return (run_accounts.role_of(username) if run_accounts else None) or username


def mail_said(
    mails: list[uat_mailbox.Mail], addresses: dict[str, str], run_accounts: Optional[accounts.Accounts] = None
) -> str:
    """DEV-1017 — the e-mails that came to Tester's accounts as the agent reads them: who sent them, to whom, the
    subject, the attachments, where they lead and the text."""
    whose = ", ".join(f"{_role(name, run_accounts)} {address}" for name, address in addresses.items())
    if not mails:
        return (
            f"Na adresy kont Testera ({whose}) zatiaľ neprišiel žiadny e-mail. Aplikácia ho môže posielať chvíľu — "
            "pozri sa znova o pár sekúnd."
        )
    lines = [f"E-maily na adresy kont Testera ({whose}), najnovší prvý — {len(mails)}:"]
    for number, mail in enumerate(mails, 1):
        copy = f" · kópia: {', '.join(mail.cc)}" if mail.cc else ""
        lines.append(f"{number}. {mail.at} · od: {mail.sender or '—'} · komu: {', '.join(mail.to) or '—'}{copy}")
        lines.append(f"   Predmet: {mail.subject or '(bez predmetu)'}")
        if mail.attachments:
            listed = "; ".join(f"{a.name or '(bez mena)'} ({a.kind}, {a.size} B)" for a in mail.attachments)
            lines.append(f"   Prílohy: {listed}")
        if mail.links:
            lines.append("   Odkazy: " + " ".join(mail.links))
        lines.append("   Text:\n" + textwrap.indent(mail.text or "(prázdny)", "   "))
    return "\n".join(lines)


def _text(args: dict, key: str, *, required: bool = True) -> Optional[str]:
    value = args.get(key)
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise ToolError(f"Chýba „{key}“.")
        return None
    if not isinstance(value, str):
        raise ToolError(f"„{key}“ je text.")
    return value


def _selector_schema(extra: Optional[dict] = None, required: tuple[str, ...] = ("selector",)) -> dict:
    props = {
        "selector": {
            "type": "string",
            "description": "Prvok, ako ho vidí človek: role=button[name='Uložiť'], label=Heslo, placeholder=Hľadať, "
            "text=Faktúry, alebo CSS (input[type='email']).",
        }
    }
    props.update(extra or {})
    return {"type": "object", "properties": props, "required": list(required), "additionalProperties": False}


def build_tools(card: CardSession) -> list[Tool]:
    """The card's tools — each answer is what the browser saw after the step."""

    async def browse(op: str, args: dict, **params: Any) -> str:
        return said(await card.step(op, **params), card.run_accounts)

    async def open_(args: dict) -> str:
        return await browse("open", args, url=_text(args, "url"))

    async def click(args: dict) -> str:
        return await browse("click", args, selector=_text(args, "selector"))

    async def fill(args: dict) -> str:
        return await browse("fill", args, selector=_text(args, "selector"), value=str(args.get("value", "")))

    async def print_file(args: dict) -> "str | ToolOutput":
        answer = await card.step("print_file", name=_text(args, "file"), first=int(args.get("first") or 1))
        if not answer.get("ok"):
            return said(answer, card.run_accounts)
        pictures = tuple(("image/png", png) for png in answer.get("pngs") or ())
        return ToolOutput(print_said(answer.get("print") or {}), images=pictures)

    async def tap(args: dict) -> str:
        return await browse("tap", args, selector=_text(args, "selector"))

    async def fill_password(args: dict) -> str:
        password = card.password(card.username(args.get("account")))
        return await browse("fill_password", args, selector=_text(args, "selector"), value=password)

    async def press(args: dict) -> str:
        return await browse("press", args, key=_text(args, "key"), selector=_text(args, "selector", required=False))

    async def select(args: dict) -> str:
        return await browse("select", args, selector=_text(args, "selector"), value=_text(args, "value"))

    async def check(args: dict) -> str:
        return await browse("check", args, selector=_text(args, "selector"), checked=bool(args.get("checked", True)))

    async def hover(args: dict) -> str:
        return await browse("hover", args, selector=_text(args, "selector"))

    async def read(args: dict) -> str:
        return await browse("read", args, selector=_text(args, "selector", required=False))

    async def wait(args: dict) -> str:
        selector = _text(args, "selector", required=False)
        if selector:
            return await browse("wait", args, selector=selector, state=args.get("state") or "visible")
        return await browse("wait", args, ms=int(args.get("ms") or 1000))

    async def viewport(args: dict) -> str:
        return await browse("viewport", args, width=args.get("width"), height=args.get("height", 900))

    async def window_place(args: dict) -> str:
        """DEV-1132 — the window's place and size, as a person drags it."""
        placed = {side: args[side] for side in PLACE_SIDES if args.get(side) is not None}
        if not placed:
            raise ToolError("Povedz polohu okna (left, top), jeho veľkosť (width, height) alebo oboje.")
        return await browse("window_place", args, **placed)

    async def clipboard(args: dict) -> str:
        return await browse("clipboard", args)

    async def back(args: dict) -> str:
        return await browse("back", args)

    async def reload(args: dict) -> str:
        return await browse("reload", args)

    async def tab(args: dict) -> str:
        return await browse("tab", args, index=args.get("index", 0))

    async def window(args: dict) -> str:
        if args.get("account") not in ACCOUNT_ROLES:
            raise ToolError("Okno je „admin“ (správca) alebo „user“ (bežný používateľ).")
        return await browse("window", args, name=card.username(args["account"]))

    async def dialog(args: dict) -> str:
        return await browse("dialog", args, accept=bool(args.get("accept", True)))

    async def evaluate(args: dict) -> str:
        return await browse("evaluate", args, expression=_text(args, "expression"))

    async def upload(args: dict) -> str:
        name = _text(args, "file")
        encoded = base64.b64encode(card.file(name)).decode("ascii")
        return await browse("upload", args, selector=_text(args, "selector"), name=name, data=encoded)

    async def send_mail(args: dict) -> str:
        """DEV-1128 — a card's file by e-mail into the mailbox the app downloads in UAT: through the mail server of UAT,
        which keeps every e-mail and relays none, never another host."""
        name = _text(args, "file")
        data = card.file(name)
        given = str(_text(args, "to", required=False) or "").strip()
        known = card.mailbox
        if not given and known is None:
            raise ToolError(NO_MAILBOX)
        to = given or known.address
        if not MAIL_ADDRESS.fullmatch(to):
            raise ToolError(
                "Adresa je jedna e-mailová adresa schránky, ktorú aplikácia sťahuje, ako ju ukazuje obrazovka "
                "nastavení pošty aplikácie (napríklad faktury@firma.sk)."
            )
        file_name = str(name).rsplit("/", 1)[-1]
        subject = _text(args, "subject", required=False) or MAIL_SUBJECT.format(file=file_name)
        text = _text(args, "text", required=False) or MAIL_TEXT.format(file=file_name)
        card.count()
        ready, problem = await asyncio.to_thread(uat_mail_server.ensure)
        if not ready:
            raise ToolError(
                f"E-mail neodišiel — {problem.rstrip('. ')}. Kartu, ktorá ho potrebuje, zapíš „pre_cloveka“ s týmto "
                "dôvodom."
            )
        try:
            await asyncio.to_thread(uat_mail_server.send, to, str(name), data, subject, text)
        except uat_mail_server.MailServerUnavailable as exc:
            raise ToolError(str(exc)) from exc
        card.mailed_to = to
        said = f"Poslané na {to} s prílohou {file_name} — aplikácia si ho stiahne pri najbližšom načítaní."
        if known is None or to == known.address:
            return said if given or known is None else f"{said} Je to schránka aplikácie — {known.proved()}."
        return (
            f"{said} Pozor: aplikácia v tejto inštalácii sťahuje schránku {known.address} ({known.proved()}); e-mail "
            f"na {to} si stiahne, len keď sťahuje aj túto schránku."
        )

    async def bank_statement(args: dict) -> str:
        """DEV-1073 — a card's statement into today's folder of the installation in the test bank of UAT, which the
        app downloads from as from BusinessNet Connect."""
        if not card.bank_user:
            raise ToolError(NO_BANK)
        name = _text(args, "file")
        data = card.file(name)
        card.count()
        try:
            path = await asyncio.to_thread(uat_bank.put_statement, card.bank_user, str(name), data)
        except uat_bank.BankUnavailable as exc:
            raise ToolError(f"{exc} Kartu, ktorá banku potrebuje, zapíš „pre_cloveka“ s týmto dôvodom.") from exc
        return (
            f"Výpis {str(name).rsplit('/', 1)[-1]} je v skúšobnej banke UAT (dnešný priečinok, {path}) — aplikácia "
            "ho stiahne pri najbližšom sťahovaní z banky."
        )

    async def bank_sign(args: dict) -> str:
        """DEV-1073 — the installation's newest payment file signed as a person signs it in the bank."""
        if not card.bank_user:
            raise ToolError(NO_BANK)
        card.count()
        try:
            signed = await asyncio.to_thread(uat_bank.sign, card.bank_user)
        except uat_bank.BankUnavailable as exc:
            raise ToolError(str(exc)) from exc
        return (
            f"Skúšobná banka UAT podpísala príkaz {signed} — v priečinku stavových súborov je nový súbor bez "
            "čakajúcich podpisov; aplikácia ho prečíta pri najbližšom čítaní stavu z banky."
        )

    async def plane(args: dict) -> str:
        """DEV-1304 — what the app really wrote in the installation's workspace of the test Plane of UAT."""
        if not card.plane_workspace:
            raise ToolError(NO_PLANE)
        card.count()
        try:
            found = await asyncio.to_thread(uat_plane.read, card.plane_workspace)
        except uat_plane.PlaneUnavailable as exc:
            raise ToolError(f"{exc} Kartu, ktorá Plane potrebuje, zapíš „pre_cloveka“ s týmto dôvodom.") from exc
        return plane_text(found)

    async def api(args: dict) -> str:
        method = str(args.get("method") or "GET").upper()
        if method not in API_METHODS:
            raise ToolError("Metóda je " + ", ".join(API_METHODS) + ".")
        url = api_url(_text(args, "path"), card.app_addresses)
        value = None
        if args.get("key"):
            name = str(args["key"])
            if name not in card.api_keys:
                known = ", ".join(sorted(card.api_keys)) or "žiadne"
                raise ToolError(f"Kľúč {name} inštalácia UAT nemá; jej kľúče: {known}.")
            value = card.api_keys[name]
            card.browser.hide(value)
        body = args.get("body")
        if body is not None and not isinstance(body, str):
            body = json.dumps(body, ensure_ascii=False)
        return await browse("api", args, method=method, url=url, key=value, body=body)

    async def folder(args: dict) -> str:
        if args.get("text") is None:
            return await browse("folder", args)
        return await browse(
            "folder", args, folder=_text(args, "folder"), path=_text(args, "path"), text=str(args["text"])
        )

    async def mail(args: dict) -> str:
        account = args.get("account")
        if account is not None and account not in ACCOUNT_ROLES:
            raise ToolError("Konto je „admin“ (správca) alebo „user“ (bežný používateľ); bez neho čítam poštu oboch.")
        if not card.mail_addresses:
            why = card.mailbox_problem.rstrip(". ") or "skúšobná schránka pošty UAT nie je pripravená"
            raise ToolError(
                f"Kontá Testera v tomto behu e-mailovú adresu nemajú — {why}. Kartu, ktorá chce overiť e-mail, zapíš "
                "„pre_cloveka“ s týmto dôvodom."
            )
        wanted = {
            name: address
            for name, address in card.mail_addresses.items()
            if account is None or name == card.username(account)
        }
        card.count()
        try:
            mails = await uat_mailbox.read(list(wanted.values()))
        except uat_mailbox.MailboxUnavailable as exc:
            raise ToolError(str(exc)) from exc
        return str(card.browser.mask(mail_said(mails, wanted, card.run_accounts)))

    async def screenshot(args: dict) -> "str | ToolOutput":
        number, answer = await card.shot(
            full_page=bool(args.get("full_page", False)), selector=_text(args, "selector", required=False)
        )
        if not number:
            return said(answer)
        where = f" ({card.url})" if card.url else ""
        return ToolOutput(f"Snímka č. {number}{where}.", images=(("image/png", answer["png"]),))

    async def sign_in(args: dict) -> str:
        username = card.username(args.get("account"))
        if not card.doors:
            raise ToolError("Tester v tomto behu nemá kde sa prihlásiť — u zákazníka nie je NEX Manager v UAT.")
        address = args.get("address") or card.doors[0].address
        door = next((d for d in card.doors if d.address.rstrip("/") == str(address).rstrip("/")), None)
        if door is None:
            raise ToolError("Prihlásiť sa dá len na " + ", ".join(d.address for d in card.doors) + ".")
        language = args.get("language") or "sk"
        if language not in LANGUAGES:
            raise ToolError("Jazyk prehliadača je „sk“ alebo „en“.")
        card.count()
        answer = await accounts.sign_in(
            card.browser, door.address, username, door.passwords, LANGUAGES[language], touch=bool(args.get("touch"))
        )
        if answer.get("url"):
            card.url = str(answer["url"])
        return said(answer, card.run_accounts)

    async def come_back(args: dict) -> str:
        if card.result is not None:
            raise ToolError("Výsledok karty je už zapísaný.")
        if card.come_back is not None:
            raise ToolError(f"Karta je už odložená do {clock(card.come_back.at)}.")
        if len(card.parts) >= settings.skusac_come_backs_per_card:
            raise ToolError(
                f"Túto kartu si odložil už {len(card.parts)}-krát, viac sa nedá — teraz zapíš jej výsledok "
                "(record_result)."
            )
        if card.come_back_until is None:
            raise ToolError("V tomto behu sa ku karte vrátiť nedá — zapíš výsledok (record_result).")
        at = come_back_at(_text(args, "at"), _now(), card.come_back_until)
        card.come_back = ComeBack(at, _text(args, "check"), _text(args, "so_far"))
        return (
            f"Karta je odložená do {clock(at)}. Medzitým sa skúšajú ďalšie karty; potom ju otvorím znova s tým, čo si "
            "napísal, a dokončíš ju. Nastavenia aplikácie, ktoré si zmenil, ostanú, kým karta neskončí. Teraz už nič "
            "nerob."
        )

    async def record_result(args: dict) -> str:
        if card.result is not None:
            raise ToolError("Výsledok karty je už zapísaný.")
        if card.come_back is not None:
            raise ToolError(f"Karta je odložená do {clock(card.come_back.at)} — výsledok zapíšeš, keď ju dokončíš.")
        outcome = RESULTS.get(str(args.get("result")))
        if outcome is None:
            raise ToolError("Výsledok je „vyskusane“, „nefunguje“ alebo „pre_cloveka“.")
        # DEV-1129 — a card for a person says the kind of its reason: missing data or a file file a ticket.
        reason = REASONS.get(str(args.get("reason"))) if outcome == HUMAN else None
        if outcome == HUMAN and reason is None:
            raise ToolError(NO_REASON)
        text = _text(args, "said")
        quote = _text(args, "quote", required=outcome != HUMAN)
        number = args.get("screenshot")
        if number is not None:
            if not isinstance(number, int) or not 1 <= number <= len(card.shots):
                raise ToolError(f"Snímka č. {number} v tejto karte nie je; urobil si {len(card.shots)}.")
            shot: Optional[Shot] = card.shots[number - 1]
        elif outcome == HUMAN:
            shot = card.shots[-1] if card.shots else None
        else:
            # The evidence of a result is the screen at the moment it is written — taken now when none was named.
            taken, answer = await card.shot()
            if not taken:
                raise ToolError("Snímku na dôkaz sa nepodarilo urobiť: " + said(answer))
            shot = card.shots[-1]
        card.result = CardResult(
            outcome, text or "", quote, shot.png if shot else None, (shot.url if shot else None) or card.url, reason
        )
        return "Výsledok je zapísaný. Skúška karty sa skončila — už nič nerob."

    selector_only = _selector_schema()
    return [
        Tool(
            "sign_in",
            "Prihlási Testera jeho kontom cez prihlasovací formulár aplikácie (heslo nikdy neuvidíš), v novom okne "
            "toho konta — okno, ktoré konto malo, sa zavrie. Bez adresy na prvú z adries prihlásenia v zadaní karty — "
            "v NEX Manageri zákazníka, odkiaľ sa aplikácie spúšťajú tlačidlom „Spustiť“.",
            {
                "type": "object",
                "properties": {
                    "account": {"type": "string", "enum": list(ACCOUNT_ROLES), "description": "admin = správca"},
                    "address": {"type": "string", "description": "Adresa prihlásenia zo zadania karty."},
                    "language": {
                        "type": "string",
                        "enum": list(LANGUAGES),
                        "description": "Jazyk prehliadača v novom okne: sk (predvolený) alebo en — karta pre "
                        "anglický prehliadač.",
                    },
                    "touch": {
                        "type": "boolean",
                        "description": "Nové okno ako telefón s prstom namiesto myši (390×844, dotyk, bez prejdenia "
                        "myšou) — karta, ktorá chce na telefóne ťuknúť; ťukáš nástrojom tap.",
                    },
                },
                "required": ["account"],
                "additionalProperties": False,
            },
            sign_in,
            step_words.of("sign_in"),
        ),
        Tool(
            "open",
            "Otvorí adresu (len adresy UAT tohto zákazníka zo zadania karty).",
            {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]},
            open_,
            step_words.of("open"),
        ),
        Tool("click", "Klikne na prvok.", selector_only, click, step_words.of("click")),
        Tool(
            "print_file",
            "Vytlačí stiahnutý súbor (PDF, ODT, DOCX, ODS, XLSX), ako ho tlačí človek: písma, ktoré súbor žiada, písma "
            "výtlačku a strany ako obrázky — po štyroch, ďalšie od first.",
            {
                "type": "object",
                "properties": {
                    "file": {"type": "string", "description": "Meno stiahnutého súboru, ako ho povedala odpoveď."},
                    "first": {"type": "integer", "minimum": 1, "description": "Prvá ukázaná strana (predvolene 1)."},
                },
                "required": ["file"],
                "additionalProperties": False,
            },
            print_file,
            step_words.of("print_file"),
        ),
        Tool(
            "tap",
            "Ťukne prstom na prvok — len v dotykovom okne telefónu (sign_in s touch).",
            selector_only,
            tap,
            step_words.of("tap"),
        ),
        Tool(
            "fill",
            "Vyplní pole (predošlý obsah nahradí).",
            _selector_schema({"value": {"type": "string"}}, ("selector", "value")),
            fill,
            step_words.of("fill"),
        ),
        Tool(
            "fill_password",
            "Vloží heslo tvojho konta (admin alebo user) do poľa na heslo, ktoré sign_in nevyplní — prihlásenie na web "
            "aplikácie, prihlásenie iným menom s heslom tvojho konta. Heslo neuvidíš; vloží ho len do poľa, ktoré "
            "písané skrýva.",
            _selector_schema({"account": {"type": "string", "enum": list(ACCOUNT_ROLES)}}, ("selector", "account")),
            fill_password,
            step_words.of("fill_password"),
        ),
        Tool(
            "press",
            "Stlačí kláves (Enter, Escape, Tab, ArrowDown, Control+A …), voliteľne v prvku.",
            _selector_schema({"key": {"type": "string"}}, ("key",)),
            press,
            step_words.of("press"),
        ),
        Tool(
            "select",
            "Vyberie možnosť v rozbaľovacom zozname podľa jej textu alebo hodnoty.",
            _selector_schema({"value": {"type": "string"}}, ("selector", "value")),
            select,
            step_words.of("select"),
        ),
        Tool(
            "check",
            "Zaškrtne alebo odškrtne políčko či prepínač.",
            _selector_schema({"checked": {"type": "boolean"}}),
            check,
            step_words.of("check"),
        ),
        Tool(
            "hover",
            "Prejde myšou nad prvok (bublina, ponuka).",
            selector_only,
            hover,
            step_words.of("hover"),
        ),
        Tool(
            "read",
            "Prečíta text stránky alebo prvku tak, ako ho vidí človek.",
            _selector_schema(required=()),
            read,
            step_words.of("read"),
        ),
        Tool(
            "wait",
            "Počká, kým sa prvok objaví (state visible), zmizne (hidden, detached) — alebo najviac 10 s (ms).",
            _selector_schema(
                {
                    "state": {"type": "string", "enum": ["visible", "hidden", "attached", "detached"]},
                    "ms": {"type": "integer"},
                },
                (),
            ),
            wait,
            step_words.of("wait"),
        ),
        Tool(
            "screenshot",
            "Urobí snímku obrazovky (alebo prvku či celej stránky) a ukáže ti ju. Snímka je dôkaz — jej číslo "
            "uvedieš vo výsledku.",
            _selector_schema({"full_page": {"type": "boolean"}}, ()),
            screenshot,
            step_words.of("screenshot"),
        ),
        Tool(
            "viewport",
            "Zmení veľkosť okna — napríklad 390×844 ako mobil; na začiatku je 1440×900.",
            {
                "type": "object",
                "properties": {"width": {"type": "integer"}, "height": {"type": "integer"}},
                "required": ["width"],
            },
            viewport,
            step_words.of("viewport"),
        ),
        Tool(
            "window_place",
            "Presunie okno prehliadača na obrazovke alebo zmení jeho veľkosť, ako keď ho človek potiahne myšou — "
            "left a top sú poloha ľavého horného rohu, width a height veľkosť v px. Vráti, kde okno je, ako to vidí "
            "stránka; či si aplikácia polohu a veľkosť uložila, prečítaš nástrojom evaluate. Prehliadač Testera "
            "nevykoná, keď aplikácia sama presúva alebo zväčšuje svoje okno (window.moveTo, window.resizeTo): kartu, "
            "ktorá overuje, že aplikácia okno pri ďalšom otvorení sama vráti na uložené miesto, zapíš „pre_cloveka“ "
            "s týmto dôvodom.",
            {
                "type": "object",
                "properties": {side: {"type": "integer"} for side in PLACE_SIDES},
                "additionalProperties": False,
            },
            window_place,
            step_words.of("window_place"),
        ),
        Tool(
            "clipboard",
            "Prečíta text v schránke prehliadača — čo aplikácia skopírovala, napríklad tlačidlom „Kopírovať“. Vložiť "
            "ho do poľa vieš klávesmi Control+V (nástroj press).",
            {"type": "object", "properties": {}},
            clipboard,
            step_words.of("clipboard"),
        ),
        Tool(
            "back",
            "Krok späť v histórii prehliadača.",
            {"type": "object", "properties": {}},
            back,
            step_words.of("back"),
        ),
        Tool("reload", "Obnoví stránku.", {"type": "object", "properties": {}}, reload, step_words.of("reload")),
        Tool(
            "tab",
            "Prepne na kartu prehliadača podľa poradia (0 = prvá); nová karta sa stane aktívnou sama.",
            {"type": "object", "properties": {"index": {"type": "integer"}}, "required": ["index"]},
            tab,
            step_words.of("tab"),
        ),
        Tool(
            "window",
            "Prepne do okna konta. Každé konto má vlastné okno so svojím prihlásením a kartami — otvorí ho sign_in; "
            "v druhom okne ostane prvé konto prihlásené, takže kartu pre dvoch ľudí naraz vyskúšaš oboma.",
            {
                "type": "object",
                "properties": {
                    "account": {"type": "string", "enum": list(ACCOUNT_ROLES), "description": "admin = správca"}
                },
                "required": ["account"],
                "additionalProperties": False,
            },
            window,
            step_words.of("window"),
        ),
        Tool(
            "dialog",
            "Povie, či najbližší dialóg prehliadača (potvrdenie „Naozaj vymazať?“) prijať; inak ho prehliadač zatvorí.",
            {"type": "object", "properties": {"accept": {"type": "boolean"}}, "required": ["accept"]},
            dialog,
            step_words.of("dialog"),
        ),
        Tool(
            "evaluate",
            "Vyhodnotí výraz JavaScriptu na stránke a vráti výsledok — len na čítanie toho, čo obrazovka "
            "neukáže (napríklad farbu prvku); kroky karty rob ako človek, klikaním.",
            {"type": "object", "properties": {"expression": {"type": "string"}}, "required": ["expression"]},
            evaluate,
            step_words.of("evaluate"),
        ),
        Tool(
            "upload",
            "Nahrá do poľa na súbor súbor zo skúšobnej sady verzie, ktorý karta menuje (riadok Súbor).",
            _selector_schema({"file": {"type": "string"}}, ("selector", "file")),
            upload,
            step_words.of("upload"),
        ),
        Tool(
            "api",
            "Zavolá rozhranie skúšanej aplikácie (napríklad rozhranie pre inú aplikáciu) s kľúčom inštalácie UAT v "
            "hlavičke X-Api-Key. key je MENO nastavenia s kľúčom (napríklad NEX_INBOX_API_KEY) — hodnotu doplním ja a "
            "ty ju neuvidíš; bez key volám bez kľúča. path je cesta na adrese aplikácie (/api/v1/…). Vráti kód "
            "odpovede, jej druh a telo.",
            {
                "type": "object",
                "properties": {
                    "method": {"type": "string", "enum": list(API_METHODS)},
                    "path": {"type": "string", "description": "/api/v1/… alebo celá adresa skúšanej aplikácie"},
                    "key": {"type": "string", "description": "meno nastavenia s kľúčom, napríklad NEX_INBOX_API_KEY"},
                    "body": {"description": "telo požiadavky (JSON) pre POST, PUT a PATCH"},
                },
                "required": ["path"],
            },
            api,
            step_words.of("api"),
        ),
        Tool(
            "folder",
            "Skúšobný priečinok: okno aplikácie na výber priečinka v počítači vyberie nový prázdny skúšobný priečinok "
            "(„Priečinok 1“, „Priečinok 2“ …). Bez text prečíta, čo je v skúšobných priečinkoch otvorenej aplikácie — "
            "cesty, veľkosti a obsah textových súborov; s folder, path a text tam vopred zapíše textový súbor, ktorý "
            "karta potrebuje (napríklad existujúci súbor, ktorý sa nemá prepísať).",
            {
                "type": "object",
                "properties": {
                    "folder": {"type": "string", "description": "Priečinok 1, Priečinok 2 …"},
                    "path": {"type": "string", "description": "cesta v priečinku, napríklad zapisky/swarm.md"},
                    "text": {"type": "string"},
                },
            },
            folder,
            step_words.of("folder"),
        ),
        Tool(
            "mail",
            "Prečíta e-maily, ktoré prišli na adresy kont Testera do skúšobnej schránky pošty UAT — od koho, komu, "
            "predmet, prílohy, odkazy a text, najnovší prvý. account = „admin“ alebo „user“ len pre jedno konto; bez "
            "neho oboch.",
            {
                "type": "object",
                "properties": {"account": {"type": "string", "enum": list(ACCOUNT_ROLES)}},
                "additionalProperties": False,
            },
            mail,
            step_words.of("mail"),
        ),
        Tool(
            "send_mail",
            "Pošle e-mail so súborom zo skúšobnej sady verzie, ktorý karta menuje (riadok Súbor), v prílohe — do "
            "skúšobného poštového servera UAT, odkiaľ si aplikácia v UAT sťahuje poštu. to = adresa schránky, ktorú "
            "aplikácia sťahuje: keď ju kontext v časti Pošta už menuje, nezadávaj ju — nástroj pošle tam; inak ju "
            "zadaj, ako ju ukazuje obrazovka nastavení pošty aplikácie. subject a text sú nepovinné. E-mail neodíde "
            "nikam mimo UAT.",
            {
                "type": "object",
                "properties": {
                    "file": {"type": "string", "description": "súbor z riadku Súbor karty"},
                    "to": {
                        "type": "string",
                        "description": "adresa schránky, ktorú aplikácia sťahuje — nepovinná, keď ju kontext menuje",
                    },
                    "subject": {"type": "string"},
                    "text": {"type": "string"},
                },
                "required": ["file"],
                "additionalProperties": False,
            },
            send_mail,
            step_words.of("send_mail"),
        ),
        Tool(
            "bank_statement",
            "Vloží súbor výpisu zo skúšobnej sady verzie, ktorý karta menuje (riadok Súbor), do skúšobnej banky UAT — "
            "do dnešného priečinka výpisov inštalácie, odkiaľ ho aplikácia stiahne pri najbližšom sťahovaní z banky "
            "ako z BusinessNet Connect. Každé vloženie je nový súbor. Len v aplikácii napojenej na skúšobnú banku UAT "
            "(kontext ju v časti Banka menuje).",
            {
                "type": "object",
                "properties": {"file": {"type": "string", "description": "súbor výpisu z riadku Súbor karty"}},
                "required": ["file"],
                "additionalProperties": False,
            },
            bank_statement,
            step_words.of("bank_statement"),
        ),
        Tool(
            "bank_sign",
            "Podpíše v skúšobnej banke UAT posledný príkaz, ktorý aplikácia odovzdala, ako ho podpíše človek "
            "v BusinessNet — banka zapíše nový stavový súbor bez čakajúcich podpisov. Len v aplikácii napojenej na "
            "skúšobnú banku UAT.",
            {"type": "object", "properties": {}, "additionalProperties": False},
            bank_sign,
            step_words.of("bank_sign"),
        ),
        Tool(
            "plane",
            "Prečíta pracovný priestor inštalácie v skúšobnom Plane UAT — projekt, jeho stavy a štítky a každý tiket s "
            "kľúčom, stavom, štítkami, popisom a komentármi —, aby si overil, čo aplikácia v Plane naozaj založila či "
            "zmenila. Len v behu so skúšobným Plane UAT (kontext ho menuje v časti Plane).",
            {"type": "object", "properties": {}, "additionalProperties": False},
            plane,
            step_words.of("plane"),
        ),
        Tool(
            "come_back",
            "Odloží poslednú kontrolu karty na neskôr — na to, čo aplikácia urobí až o čas (ďalšie spustenie rozvrhu, "
            "pripomienka, vypršanie). Medzitým sa skúšajú ďalšie karty, potom kartu otvorím znova a dokončíš ju "
            "výsledkom. at = čas na miestnych hodinách HH:MM (najbližší taký čas, s rezervou na beh aplikácie); check "
            "= čo vtedy overíš; so_far = čo si v karte urobil a zistil doteraz, aj čo si v aplikácii zmenil. Pred "
            "odložením priprav všetko, čo sa má ukázať pri tej istej udalosti. Kartu odložíš najviac "
            f"{settings.skusac_come_backs_per_card}-krát, aj pri jej dokončení; nastavenia aplikácie ostanú, kým "
            "karta neskončí.",
            {
                "type": "object",
                "properties": {
                    "at": {"type": "string", "description": "HH:MM na miestnych hodinách, napríklad 00:05."},
                    "check": {"type": "string"},
                    "so_far": {"type": "string"},
                },
                "required": ["at", "check", "so_far"],
                "additionalProperties": False,
            },
            come_back,
            step_words.of("come_back"),
        ),
        Tool(
            "record_result",
            "Zapíše výsledok karty a skúšku karty ukončí. vyskusane = funguje, ako karta hovorí; nefunguje = "
            "nefunguje (said: čo si urobil a čo sa stalo, quote: doslovné slová z obrazovky); pre_cloveka = stroj to "
            "vyskúšať nevie (said: prečo, reason: druh dôvodu — udaje = v UAT chýbajú údaje či súbor, ktoré karta "
            "potrebuje; stav = karta potrebuje stav, ktorý UAT navodiť nevie (výpadok iného systému, varovania z "
            "ostrých údajov za mesiace); konto = tvoje konto kartu neurobí — v aplikácii čaká na schválenie, nemá "
            "práva alebo sa neprihlási; posudenie = kartu musí posúdiť človek (ako vyzerá, znie či pôsobí); "
            "zariadenie = treba telefón, tlačiareň či papier; napojenie = chýba napojenie na iný systém; mimo = karta "
            "závisí od niečoho mimo aplikácie a UAT (konto u tretej strany, telefónne číslo, rozhodnutie zákazníka); "
            "tester = človek by to v prehliadači urobil, ale tvoj nástroj či prehliadač nie). screenshot = číslo "
            "snímky na dôkaz; bez neho urobím snímku teraz.",
            {
                "type": "object",
                "properties": {
                    "result": {"type": "string", "enum": list(RESULTS)},
                    "said": {"type": "string"},
                    "reason": {"type": "string", "enum": list(REASONS)},
                    "quote": {"type": "string"},
                    "screenshot": {"type": "integer"},
                },
                "required": ["result", "said"],
                "additionalProperties": False,
            },
            record_result,
            step_words.of("record_result"),
        ),
    ]
