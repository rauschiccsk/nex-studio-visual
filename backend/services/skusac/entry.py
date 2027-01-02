"""Can Tester UAT get into the app at all? (DEV-1067) — asked before the first card and, DEV-1385, after every card.

29.12.2026, Chat Desk 0.2.0 at Tibor's: the first run never got into the app — „Spustiť“ in NEX Manager ended on the
app's page „Aplikácia ešte nie je prepojená s NEX Managerom“ — and still went through all 59 cards in 45 minutes:
52 „Nefunguje“ and 52 tickets, one of them true. A closed door is one cause, not a fault of every card.

Tester gets in the way a person does, as each of its two accounts: it signs in where the app is signed in to — NEX
Manager of the customer for an app it opens, the app itself for one with its own password — and an app that opens
from NEX Manager is opened from there with the ticket NEX Manager issues (the same request and form its tile sends).
In = the template's ``/api/v1/auth/me`` answers on the app's own address with that account. The ticket stays in the
page; nothing here reads or keeps it.

DEV-1385 — 02.01.2027, Orthodox Register 0.4.0: a card took Tester's person out of the management to leave one approved
member, the app let the account in no more, and eight minutes later the run ended „Tester sa do aplikácie nedostane“
with a ticket for the Manažér, after 46 of 103 cards. Which account is locked out (:func:`locked`) tells a door closed
to Tester (its administrator cannot get in) from an account a card took the way in from (only the person cannot) — that
one the administrator gives back (``runner``).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Optional
from urllib.parse import urlsplit

from backend.services.skusac import accounts

#: The template's own question „who is signed in here“ (nex-app-kit ``GET /api/v1/auth/me``).
WHO_PATH = "/api/v1/auth/me"
#: Where an app takes NEX Manager's ticket (nex-app-kit ``POST /api/v1/launch``); a launch that worked leaves it (303).
LAUNCH_PATH = "/api/v1/launch"
#: The button of the launch form Tester puts into NEX Manager's page.
LAUNCH_BUTTON = "skusac-entry-launch"
#: How many times the question „who is signed in“ is asked while a page may still be loading.
WHO_TRIES = 3
#: How much of a page's own words a sentence quotes.
QUOTE_CHARS = 300
#: The sentence of the template's launch page (nex-app-kit ``launch_page``: a heading, then the sentence in ``<p>``).
LAUNCH_PAGE_SENTENCE = "main p"

#: The run's one cause — ``{why}`` ends with a full stop.
CLOSED = (
    "Tester sa do aplikácie nedostane — {why} Karty preto neskúšal (nevznikli ani falošné „Nefunguje“); keď to "
    "opravíš, spusti ho znova."
)
#: DEV-1385 — the same cause met after a card: the card is named, the cards before it were tried.
CLOSED_AFTER = (
    "Tester sa do aplikácie nedostane od karty „{card}“ — {why} Ďalšie karty preto neskúšal (nevznikli ani falošné "
    "„Nefunguje“); keď to opravíš, spusti ho znova."
)
NO_DOOR = "u zákazníka nie je v UAT NEX Manager, z ktorého sa aplikácia otvára, ani jej vlastné prihlásenie."
SIGN_IN_FAILED = "prihlásenie do {where} ako {username} neprešlo; stránka hovorí: „{said}“."
LAUNCH_REFUSED = "NEX Manager aplikáciu {app} pre {username} neotvoril (odpoveď {status}): „{said}“."
TICKET_REFUSED = "aplikácia {app} neprijala prihlásenie z NEX Managera pre {username}; stránka hovorí: „{said}“."
NOT_IN = "aplikácia {app} po otvorení nehlási prihláseného {username} (adresa {host}, odpoveď {status})."

#: NEX Manager's request behind „Spustiť“, and the form it sends the ticket with — left in the page for a click, so the
#: browser follows the navigation the way it follows a person's. ``__SLUG__`` and ``__BUTTON__`` are JSON strings.
_LAUNCH_FORM = """async () => {
  const response = await fetch("/api/v1/module-launch/" + encodeURIComponent(__SLUG__), {
    method: "POST", credentials: "same-origin", headers: {Accept: "application/json"},
  });
  let body = null;
  try { body = await response.json(); } catch (e) { body = null; }
  if (!response.ok || !body || !body.launch_url || !body.launch_token) {
    const said = body && (body.message || body.detail);
    return {status: response.status, said: said ? String(said) : null};
  }
  const form = document.createElement("form");
  form.method = "POST";
  form.action = body.launch_url;
  form.style.cssText = "position:fixed;top:0;left:0;z-index:2147483647";
  const ticket = document.createElement("input");
  ticket.type = "hidden";
  ticket.name = "lt";
  ticket.value = body.launch_token;
  const button = document.createElement("button");
  button.type = "submit";
  button.id = __BUTTON__;
  button.textContent = "Spustiť";
  form.append(ticket, button);
  document.body.append(form);
  return {status: response.status};
}"""

_WHO = """async () => {
  const response = await fetch(__PATH__, {credentials: "same-origin", headers: {Accept: "application/json"}});
  let body = null;
  try { body = await response.json(); } catch (e) { body = null; }
  return {status: response.status, username: body && body.username ? String(body.username) : null, host: location.host};
}"""


@dataclass(frozen=True)
class Way:
    """How a person gets into the app of one run: where they sign in, and — for an app that opens from NEX Manager —
    the app's name there."""

    app_name: str
    app_address: str
    door: Optional[accounts.Door]
    #: The app's slug in NEX Manager when it opens from there (the project slug the cockpit registers); else ``None``.
    launch_slug: Optional[str] = None


def way(
    app_name: str,
    project_slug: str,
    auth_mode: str,
    doors: list[accounts.Door],
    app_address: str,
    manager_address: Optional[str],
) -> Way:
    """The way into the app from the run's doors (:func:`accounts.doors`)."""
    by_address = {d.address.rstrip("/"): d for d in doors}
    manager = by_address.get((manager_address or "").rstrip("/")) if manager_address else None
    if project_slug == accounts.launch_pairing.MANAGER_PROJECT:
        return Way(app_name, app_address, manager)
    if auth_mode == "password":
        return Way(app_name, app_address, by_address.get(app_address.rstrip("/")))
    return Way(app_name, app_address, manager, launch_slug=project_slug)


def _quote(text: Any) -> str:
    """A page's words for a sentence that quotes them: one line, not too long, without its own last full stop."""
    said = " ".join(str(text or "").split())
    if len(said) > QUOTE_CHARS:
        return said[:QUOTE_CHARS] + "…"
    return said.rstrip(".") or "bez textu"


async def _page_sentence(browser: Any) -> str:
    """What the page an app's launch ended on says — the template's sentence, else the whole page (a proxy's error)."""
    sentence = await browser.step("read", selector=LAUNCH_PAGE_SENTENCE)
    if sentence.get("ok") and str(sentence.get("text") or "").strip():
        return str(sentence["text"])
    return str((await browser.step("read")).get("text") or "")


def _result(answer: dict[str, Any]) -> Optional[dict[str, Any]]:
    """What a script returned — the browser hands it over as JSON text."""
    if not answer.get("ok"):
        return None
    try:
        found = json.loads(str(answer.get("result")))
    except ValueError:
        return None
    return found if isinstance(found, dict) else None


async def _who(browser: Any) -> dict[str, Any]:
    """Who the app signed in — asked again while the page that just opened may still be loading."""
    found: Optional[dict[str, Any]] = None
    for attempt in range(WHO_TRIES):
        found = _result(await browser.step("evaluate", expression=_WHO.replace("__PATH__", json.dumps(WHO_PATH))))
        if found is not None:
            return found
        if attempt + 1 < WHO_TRIES:
            await browser.step("wait", ms=1000)
    return {"status": "bez odpovede", "username": None, "host": "?"}


async def _get_in(browser: Any, way: Way, username: str) -> Optional[str]:
    """``None`` when *username* gets into the app the way a person would; else why not."""
    door = way.door
    assert door is not None
    where = "NEX Managera zákazníka" if way.launch_slug or door.address != way.app_address else "aplikácie"
    signed = await accounts.sign_in(browser, door.address, username, door.passwords)
    if not signed.get("signed_in"):
        return SIGN_IN_FAILED.format(where=where, username=username, said=_quote(signed.get("text")))
    if way.launch_slug:
        script = _LAUNCH_FORM.replace("__SLUG__", json.dumps(way.launch_slug)).replace(
            "__BUTTON__", json.dumps(LAUNCH_BUTTON)
        )
        asked = _result(await browser.step("evaluate", expression=script))
        if asked is None or asked.get("status") != 200:
            status = asked.get("status") if asked else "bez odpovede"
            said = _quote(asked.get("said") if asked else None)
            return LAUNCH_REFUSED.format(app=way.app_name, username=username, status=status, said=said)
        opened = await browser.step("click", selector=f"#{LAUNCH_BUTTON}")
        if not opened.get("ok") or urlsplit(str(opened.get("url") or "")).path.rstrip("/").endswith(LAUNCH_PATH):
            said = _quote(await _page_sentence(browser))
            return TICKET_REFUSED.format(app=way.app_name, username=username, said=said)
    who = await _who(browser)
    app_host = urlsplit(way.app_address).netloc
    if who.get("status") != 200 or who.get("username") != username or who.get("host") != app_host:
        return NOT_IN.format(app=way.app_name, username=username, host=who.get("host"), status=who.get("status"))
    return None


@dataclass(frozen=True)
class Locked:
    """DEV-1385 — the first of Tester's accounts the app does not let in, and why (a sentence that ends with a full
    stop); ``account`` is ``None`` when the app has no door at all."""

    account: Optional[accounts.Account]
    why: str

    @property
    def given_back_by_admin(self) -> bool:
        """Only Tester's person is locked out: its administrator got in (it is asked first) and can give it back."""
        return self.account is not None and self.account.role == accounts.USER_ROLE


async def locked(browser: Any, way: Way, run_accounts: accounts.Accounts) -> Optional[Locked]:
    """``None`` when both of Tester's accounts of the run (*run_accounts*, DEV-1126) get into the app; else the first
    that does not — the administrator is asked first."""
    if way.door is None:
        return Locked(None, NO_DOOR)
    for account in run_accounts:
        why = await _get_in(browser, way, account.username)
        if why is not None:
            return Locked(account, why)
    return None


async def closed(browser: Any, way: Way, run_accounts: accounts.Accounts) -> Optional[str]:
    """``None`` when both of Tester's accounts get into the app; else the run's one sentence (:data:`CLOSED`)."""
    found = await locked(browser, way, run_accounts)
    return CLOSED.format(why=found.why) if found is not None else None
