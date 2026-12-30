"""What Tester UAT changed in the settings of the app it tries is put back after each card (DEV-1002).

29.12.2026, NEX Finance at MÁGERSTAV: the card „Sprievodca a skúšobný e-mail“ wrote down the empty mail server, set a
made-up one and ended before its step „put the original back“; the next card filled in the sender too — and the UAT
kept both. A card's own steps cannot be relied on to put things back: a card ends early by „nefunguje“, by its time
limit or by a stop.

So the backend does it, around every card: the app's settings (the template's ``kit.settings`` — every app NEX Studio
Visual builds keeps them there) are read before the card and again after it, and each one that changed — unless a
person changed it meanwhile — is set back by the app's own code, in the name of Tester's administrator, so the app's
record of changes says who and when. The card's result then says what was put back, or what could not be. Values
travel only between the backend and the app's container, never into a result or a log.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any, Optional

from backend.services.skusac import accounts

logger = logging.getLogger(__name__)

#: Runs inside the app's backend: every setting as the app lists it — key, value, its label in Slovak (as the panel
#: Nastavenia shows it) and who changed it last.
READ = r"""
import json
from app.kit import kit
try:
    from nex_app_kit.system_settings import said_in
except ImportError:
    def said_in(language, row):
        return row
with kit._session_factory() as db:
    rows = [said_in("sk", row) for row in kit.settings.list(db)]
print(json.dumps({"ok": True, "settings": [
    {"key": r["key"], "value": r["value"], "label": r["label"], "by": r["updated_by_username"]} for r in rows
]}))
"""

#: Runs inside the app's backend: sets each value back through the app's own update, as Tester's administrator.
PUT_BACK = r"""
import json, sys
from sqlalchemy import select
from app.kit import kit
from nex_app_kit import User
wanted = json.load(sys.stdin)
done, failed = [], []
with kit._session_factory() as db:
    user = db.scalars(select(User).where(User.username == wanted["username"])).first()
    for key, value in wanted["values"].items():
        try:
            kit.settings.update(db, key, value, user)
            db.commit()
            done.append(key)
        except Exception:
            db.rollback()
            failed.append(key)
print(json.dumps({"ok": True, "done": done, "failed": failed}))
"""


PUT_BACK_SAID = "Po karte Tester vrátil nastavenia aplikácie na pôvodné hodnoty: {labels}."
NOT_PUT_BACK = (
    "Nastavenia aplikácie {labels} Tester po karte vrátiť nevedel — ostali zmenené; vráť ich v nastaveniach aplikácie."
)
UNREAD_AFTER = (
    "Nastavenia aplikácie Tester po karte prečítať nevedel ({why}) — či ich karta zmenila, over v nastaveniach "
    "aplikácie."
)


@dataclass(frozen=True)
class Setting:
    value: str
    label: str
    by: Optional[str] = None


def _run(container: str, program: str, payload: dict[str, Any]) -> dict[str, Any]:
    """One program in the app's container and its answer. A seam for the tests."""
    line = accounts.run_in_container(container, program, payload)
    try:
        answer = json.loads(line)
    except ValueError as exc:
        raise accounts.AccountsUnavailable(f"program v kontajneri {container} odpovedal nezrozumiteľne") from exc
    if not isinstance(answer, dict) or not answer.get("ok"):
        raise accounts.AccountsUnavailable(f"program v kontajneri {container} neodpovedal")
    return answer


def read(container: str) -> dict[str, Setting]:
    """The app's settings now. Raises :class:`accounts.AccountsUnavailable` when the app cannot say."""
    rows = _run(container, READ, {}).get("settings")
    if not isinstance(rows, list):
        raise accounts.AccountsUnavailable(f"program v kontajneri {container} nastavenia nevrátil")
    return {
        str(r["key"]): Setting(str(r["value"]), str(r.get("label") or r["key"]), r.get("by"))
        for r in rows
        if isinstance(r, dict) and "key" in r and "value" in r
    }


def not_a_person(run_accounts: accounts.Accounts) -> set[Optional[str]]:
    """Who may have changed a setting during a card without a person being behind it: nobody named, or one of the run's
    own accounts (DEV-1126 — each run has its own, :func:`accounts.for_project`)."""
    return {None, *run_accounts.usernames}


def changed(
    before: dict[str, Setting], after: dict[str, Setting], run_accounts: accounts.Accounts
) -> dict[str, Setting]:
    """The settings to put back: changed since *before* and not by a person — ``{key: the setting before}``."""
    who = not_a_person(run_accounts)
    return {
        key: was
        for key, was in before.items()
        if key in after and after[key].value != was.value and after[key].by in who
    }


def put_back(container: str, before: dict[str, Setting], run_accounts: accounts.Accounts) -> str:
    """Put back what a card changed in the app's settings, as the run's administrator (*run_accounts*) — the sentence
    for the card's result; ``""`` when nothing changed. Never raises: what cannot be done is said."""
    try:
        to_put = changed(before, read(container), run_accounts)
    except accounts.AccountsUnavailable as exc:
        return UNREAD_AFTER.format(why=exc)
    if not to_put:
        return ""
    payload = {"username": run_accounts.admin.username, "values": {key: was.value for key, was in to_put.items()}}
    try:
        answer = _run(container, PUT_BACK, payload)
        done = {str(k) for k in answer.get("done") or ()}
    except accounts.AccountsUnavailable:
        logger.warning("skusac: the settings %s could not be put back in %s", sorted(to_put), container)
        done = set()
    said = []
    labels_done = [was.label for key, was in to_put.items() if key in done]
    labels_left = [was.label for key, was in to_put.items() if key not in done]
    if labels_done:
        said.append(PUT_BACK_SAID.format(labels=", ".join(labels_done)))
    if labels_left:
        said.append(NOT_PUT_BACK.format(labels=", ".join(labels_left)))
    return " ".join(said)
