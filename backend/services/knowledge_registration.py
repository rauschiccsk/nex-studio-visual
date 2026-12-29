"""DEV-508 — the key an app reads its customer's NEX Knowledge with is asked of that NEX Knowledge at the deploy.

**Why.** 24.11.2026 NEX HelpDesk on ICC's UAT got 401 from the UAT NEX Knowledge: its key came from the customer's card
(``@customer-secret``), and the card holds one set of secrets for UAT and PROD, while UAT and PROD NEX Knowledge are two
installations, each issuing its own keys. With NEX Manager the cockpit never had this: it asks the Manager for the
app's key with its machine key (ICCINT-59, DEV-330). NEX Knowledge 1.2.0 takes the same machine key (DEV-507,
``X-Provisioning-Token`` on ``/api/v1/client-apps``). Director 24.11.2026: „Súhlasím“.

**What holds.**

1. A new installation: the app is found in the NEX Knowledge of its environment by its slug, or registered there, and
   the key it gets is written into ``NEX_KNOWLEDGE_APP_KEY``.
2. A key NEX Knowledge accepts is never changed. NEX Knowledge shows every application's key only as its hint (the
   prefix and four characters); a key whose hint an active application carries is the one it accepts — under any slug,
   so an application registered by hand (NEX HelpDesk on ICC's PROD) keeps its working key. A new key is asked for only
   where the installation has none, or one NEX Knowledge does not know.
3. The key is never shown nor said; the deploy says in a sentence that it registered the app or renewed its key.
4. A NEX Knowledge without the machine key (before 1.2.0, or none set): the deploy goes on and says what is missing.
5. Which areas the app reads stays the NEX Knowledge administrator's decision; the cockpit lends none.

Best effort, like the Manager's registration: every failure is a sentence, never a failed deploy.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import httpx

from backend.services.deploy_notices import information, warning

#: The setting the app reads its key from — the cockpit's to write, never the customer's card's.
KEY_ENV = "NEX_KNOWLEDGE_APP_KEY"
#: NEX Knowledge's own setting that holds the cockpit's machine key.
TOKEN_ENV = "PROVISIONING_TOKEN"
HEADER = "X-Provisioning-Token"
KEY_PREFIX = "nkapp_"
#: How much of a key NEX Knowledge shows as its hint (its ``app/client_apps/keys.py``: the prefix and four characters).
HINT_LENGTH = len(KEY_PREFIX) + 4
TIMEOUT_S = 10.0

REGISTERED = (
    "Prepojenie s NEX Knowledge: NEX Studio Visual aplikáciu zaregistrovalo v NEX Knowledge zákazníka a zapísalo jej "
    "kľúč — ktoré oblasti bude čítať, určí správca NEX Knowledge."
)
RENEWED = (
    "Prepojenie s NEX Knowledge: {why} — NEX Studio Visual si od NEX Knowledge vypýtalo nový kľúč aplikácie a "
    "zapísalo ho."
)
HAD_NONE = "inštalácia kľúč aplikácie nemala"
NOT_KNOWN = "NEX Knowledge kľúč inštalácie nepozná"
NO_ADDRESS = (
    "Prepojenie s NEX Knowledge: NEX Studio Visual nenašlo adresu, na ktorej NEX Knowledge zákazníka odpovedá — kľúč "
    "aplikácie si nevypýtalo; aplikácia ostáva s kľúčom, ktorý má."
)
NO_TOKEN = (
    "Prepojenie s NEX Knowledge: NEX Knowledge zákazníka nemá nastavený strojový kľúč NEX Studio Visual "
    "(PROVISIONING_TOKEN) — kľúč aplikácie si NEX Studio Visual vypýtať nevie; po jeho nastavení nasaď aplikáciu znova."
)
REFUSED = (
    "Prepojenie s NEX Knowledge: NEX Knowledge strojový kľúč NEX Studio Visual neprijala ({code}) — je staršia ako "
    "1.2.0 alebo má nastavený iný kľúč; aplikácia ostáva s kľúčom, ktorý má."
)
REVOKED = (
    "Prepojenie s NEX Knowledge: aplikácia '{slug}' je v NEX Knowledge zrušená — nový kľúč jej NEX Studio Visual "
    "nevypýta; o ďalšom rozhodne správca NEX Knowledge."
)
TAKEN = (
    "Prepojenie s NEX Knowledge: NEX Knowledge aplikáciu '{slug}' nezaregistrovala ({why}) — správca NEX Knowledge "
    "zistí, ktorá aplikácia to meno má."
)
FAILED = (
    "Prepojenie s NEX Knowledge: kľúč aplikácie sa od NEX Knowledge nepodarilo vypýtať ({why}); aplikácia ostáva "
    "s kľúčom, ktorý má."
)
#: Point 6 — an app that keeps its key under another name; it renames it in its next version.
OTHER_NAME = (
    "Prepojenie s NEX Knowledge: aplikácia má kľúč NEX Knowledge pod menom {names} — NEX Studio Visual ho zapisuje do "
    "NEX_KNOWLEDGE_APP_KEY; aplikácia ho v najbližšej verzii premenuje, dovtedy kľúč zadáva zákazník."
)


@dataclass(frozen=True)
class Knowledge:
    """The customer's NEX Knowledge the app reads: its ``.env`` and where the cockpit asks it (``api_url``)."""

    env: dict[str, str] = field(repr=False)
    api_url: Optional[str] = None
    #: Why it could not be read on its machine — then nothing is asked.
    error: Optional[str] = None


def hint(key: Optional[str]) -> Optional[str]:
    """The part of a key NEX Knowledge shows — ``None`` for anything that is no NEX Knowledge key."""
    if not key or not key.startswith(KEY_PREFIX) or len(key) <= HINT_LENGTH:
        return None
    return key[:HINT_LENGTH]


def other_names(example_keys: set[str]) -> list[str]:
    """Point 6 — the settings that look like the app's NEX Knowledge key under another name."""
    return sorted(
        k
        for k in example_keys
        if k != KEY_ENV and k.startswith("NEX_KNOWLEDGE_") and k.lower().endswith(("_key", "_token", "_secret"))
    )


def _refusal(answer: httpx.Response) -> str:
    try:
        detail = answer.json().get("detail") or answer.json().get("message")
    except ValueError:
        detail = None
    return str(detail)[:120] if isinstance(detail, str) and detail else f"odpoveď {answer.status_code}"


def ensure(
    knowledge: Knowledge, *, slug: str, name: str, current: Optional[str]
) -> tuple[Optional[str], Optional[str]]:
    """``(the new key to write, the sentence for the deploy)`` — ``(None, None)`` when the installation's key stays
    as it is, unsaid. The key is returned only when NEX Knowledge has just issued it (it shows a key once)."""
    if knowledge.error:
        return None, warning(FAILED.format(why=knowledge.error[:120]))
    if not knowledge.api_url:
        return None, warning(NO_ADDRESS)
    token = knowledge.env.get(TOKEN_ENV) or ""
    if not token:
        return None, warning(NO_TOKEN)
    headers = {HEADER: token}
    api = f"{knowledge.api_url.rstrip('/')}/api/v1/client-apps"
    try:
        with httpx.Client(timeout=TIMEOUT_S) as client:
            listed = client.get(api, headers=headers)
            if listed.status_code in (401, 403):
                return None, warning(REFUSED.format(code=listed.status_code))
            listed.raise_for_status()
            apps = [a for a in listed.json().get("apps", []) if isinstance(a, dict)]
            own_hint = hint(current)
            if own_hint and any(a.get("status") == "active" and a.get("key_hint") == own_hint for a in apps):
                return None, None
            mine = next((a for a in apps if a.get("slug") == slug), None)
            if mine is None:
                created = client.post(api, headers=headers, json={"name": name, "slug": slug})
                if created.status_code == 409:
                    return None, warning(TAKEN.format(slug=slug, why=_refusal(created)))
                created.raise_for_status()
                return str(created.json()["key"]), information(REGISTERED)
            if mine.get("status") != "active":
                return None, warning(REVOKED.format(slug=slug))
            rotated = client.post(f"{api}/{mine['id']}/rotate-key", headers=headers)
            rotated.raise_for_status()
            return str(rotated.json()["key"]), information(RENEWED.format(why=NOT_KNOWN if current else HAD_NONE))
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        return None, warning(FAILED.format(why=type(exc).__name__))
