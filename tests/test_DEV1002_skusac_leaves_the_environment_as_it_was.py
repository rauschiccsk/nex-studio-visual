"""DEV-1002 — Tester puts back what a card changed in the app's settings and does not change the customer's NEX Manager.

29.12.2026: at MÁGERSTAV, two cards of NEX Finance left a made-up mail server and sender in its UAT settings — the card
ended before its own step „put the original back“; at Tibor's, Tester registered Chat Desk in the customer's NEX
Manager and granted it, to get past a door that was the cockpit's to open. Director, approving the package 6.3.0:
„Súhlasím“.
"""

from __future__ import annotations

import json
import types

import pytest

from backend.db.models.projects import Project
from backend.db.models.skusac import SkusacResult
from backend.services.skusac import accounts, app_settings, browser, runner
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_DEV978_the_fenced_browser_of_skusac import (  # noqa: F401 — the fixture is used by name
    CONFIG,
    _Context,
    worker_module,
)
from tests.test_DEV980_skusac_tries_the_cards import (  # noqa: F401 — the fixture is used by name
    ACCOUNTS,
    MANAGER,
    PASSWORDS,
    FakeBrowser,
    _drive,
    passwords_of,
    wired,
)

ADMIN, PERSON = ACCOUNTS.usernames

MANAGER_HOST = "uat-mager-manager.icc.sk"
OWN = ("7c1e0c52-0000-4000-8000-000000000001", "7c1e0c52-0000-4000-8000-000000000002")
OTHER = "0d6c1f00-0000-4000-8000-0000000000ff"
GROUP, MODULE = "a1b2c3d4-0000-4000-8000-000000000010", "a1b2c3d4-0000-4000-8000-000000000020"


# --- the customer's NEX Manager: read, sign in, open an app, prepare its own accounts — nothing else ---------------


def _allows(module, method: str, path: str, body: object = None) -> bool:
    return module.guard_allows(method, path, None if body is None else json.dumps(body), set(OWN))


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("GET", "/api/v1/modules", None),
        ("GET", "/launcher", None),
        ("POST", "/api/v1/auth/login", {"username": ADMIN, "password": "x"}),
        ("POST", "/api/v1/auth/logout", None),
        ("POST", "/api/v1/module-launch/chat-desk", None),
        ("POST", f"/api/v1/groups/{GROUP}/members", {"user_ids": [OWN[0]]}),
        ("POST", f"/api/v1/groups/{GROUP}/owners", {"user_ids": list(OWN)}),
        ("DELETE", f"/api/v1/groups/{GROUP}/members/{OWN[1]}", None),
        ("POST", f"/api/v1/modules/{MODULE}/grants", {"user_id": OWN[1].upper()}),
        ("DELETE", f"/api/v1/modules/{MODULE}/grants/{OWN[0]}", None),
    ],
)
def test_what_skusac_may_send_to_nex_manager(worker_module, method, path, body) -> None:  # noqa: F811
    assert _allows(worker_module, method, path, body)


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("POST", "/api/v1/modules", {"slug": "chat-desk", "base_url": "https://x"}),  # registering an app
        ("PATCH", f"/api/v1/modules/{MODULE}", {"launch_enabled": True}),
        ("POST", f"/api/v1/modules/{MODULE}/rotate-identity-key", None),
        ("POST", f"/api/v1/modules/{MODULE}/grants", {"user_id": OTHER}),  # another person's grant
        ("DELETE", f"/api/v1/modules/{MODULE}/grants/{OTHER}", None),
        ("POST", f"/api/v1/modules/{MODULE}/group-grants", {"group_id": GROUP}),  # a whole group's grant
        ("POST", f"/api/v1/groups/{GROUP}/members", {"user_ids": [OWN[0], OTHER]}),  # one of them someone else
        ("POST", f"/api/v1/groups/{GROUP}/members", {"user_ids": []}),
        ("POST", f"/api/v1/groups/{GROUP}/members", None),
        ("DELETE", f"/api/v1/groups/{GROUP}/owners/{OTHER}", None),
        ("POST", "/api/v1/groups", {"name": "Tester"}),  # the customer's groups
        ("POST", f"/api/v1/groups/{GROUP}/archive", None),
        ("PATCH", "/api/v1/system-settings/auth_session_hours", {"value": "1"}),  # NEX Manager's settings
        ("POST", "/api/v1/users", {"username": "novy"}),  # another person's account
        ("POST", "/api/v1/auth/change-password", {"new_password": "x"}),
        ("PUT", f"/api/v1/groups/{GROUP}/members", {"user_ids": [OWN[0]]}),
    ],
)
def test_what_skusac_may_not_change_in_nex_manager(worker_module, method, path, body) -> None:  # noqa: F811
    assert not _allows(worker_module, method, path, body)


class _GuardedContext(_Context):
    def route(self, matcher, handler) -> None:
        self.routed = (matcher, handler)


class _Route:
    def __init__(self) -> None:
        self.went_on, self.answered = False, None

    def continue_(self) -> None:
        self.went_on = True

    def fulfill(self, **answer) -> None:
        self.answered = answer


def _guarded_worker(module):
    config = {**CONFIG, "guard": {"host": MANAGER_HOST, "own": list(OWN)}}
    module.contexts = []

    def open_context(locale: str) -> _GuardedContext:
        context = _GuardedContext()
        module.contexts.append(context)
        return context

    return module.Worker(open_context, config)


def test_every_window_answers_a_refused_write_as_nex_manager_answers_a_refusal(worker_module) -> None:  # noqa: F811
    worker = _guarded_worker(worker_module)
    worker.op_window("skusac-pouzivatel", fresh=True)
    assert len(worker_module.contexts) == 2
    for context in worker_module.contexts:
        matcher, _handler = context.routed
        assert matcher(f"https://{MANAGER_HOST}/api/v1/modules") is True
        assert matcher("https://uat-mager-inbox.icc.sk/api/v1/settings") is False, "the app tried is not guarded"

    refused, allowed = _Route(), _Route()
    write = types.SimpleNamespace(method="POST", url=f"https://{MANAGER_HOST}/api/v1/modules", post_data="{}")
    launch = types.SimpleNamespace(method="POST", url=f"https://{MANAGER_HOST}/api/v1/module-launch/x", post_data=None)
    worker._guard(refused, write)
    worker._guard(allowed, launch)

    assert allowed.went_on and allowed.answered is None
    assert not refused.went_on and refused.answered["status"] == 403
    said = json.loads(refused.answered["body"])
    assert said == {
        "code": worker_module.GUARD_CODE,
        "message": worker_module.GUARD_REFUSED,
        "detail": worker_module.GUARD_REFUSED,
    }
    assert worker._drain()["refused_writes"] == ["POST /api/v1/modules"], "the card's agent is told what was refused"


def test_without_a_guard_no_window_is_routed(worker_module) -> None:  # noqa: F811
    worker_module.contexts = []

    def open_context(locale: str) -> _GuardedContext:
        context = _GuardedContext()
        worker_module.contexts.append(context)
        return context

    worker_module.Worker(open_context, CONFIG)
    assert not hasattr(worker_module.contexts[0], "routed")


def test_the_guard_travels_in_the_browsers_configuration() -> None:
    argv = browser.browser_argv("b", "r", "n", [MANAGER_HOST], browser.Guard(MANAGER_HOST, OWN))
    config = json.loads(argv[-1])
    assert config["guard"] == {"host": MANAGER_HOST, "own": list(OWN)}
    assert "guard" not in json.loads(browser.browser_argv("b", "r", "n", [MANAGER_HOST])[-1])


def test_nex_manager_is_guarded_unless_it_is_the_app_tried() -> None:
    door = accounts.Door(f"https://{MANAGER_HOST}", dict(PASSWORDS), {ADMIN: OWN[0], PERSON: OWN[1]})
    inbox = types.SimpleNamespace(slug="nex-inbox")
    assert runner._guard(inbox, [door], f"https://{MANAGER_HOST}/") == browser.Guard(MANAGER_HOST, OWN)
    assert runner._guard(types.SimpleNamespace(slug="nex-manager"), [door], f"https://{MANAGER_HOST}") is None
    assert runner._guard(inbox, [], None) is None
    assert runner._guard(inbox, [], f"https://{MANAGER_HOST}") == browser.Guard(MANAGER_HOST, ()), "none of its own"


# --- the app's settings: what a card changed goes back -------------------------------------------------------------


SMTP = app_settings.Setting("", "Server pošty (SMTP)", None)
SENDER = app_settings.Setting("", "Odosielateľ e-mailov", None)
SECRET = "smtp.vymysleny.invalid"


class _App:
    """The app's container as the programs meet it: its settings, and what was asked to be put back."""

    def __init__(self, before: dict, after: dict, *, refuse: frozenset = frozenset(), unreadable: bool = False):
        self.reads = [before, after]
        self.refuse, self.unreadable = refuse, unreadable
        self.put: list[dict] = []

    def run(self, container: str, program: str, payload: dict) -> dict:
        if program == app_settings.READ:
            if self.unreadable and len(self.reads) == 1:
                raise accounts.AccountsUnavailable("program v kontajneri c skončil chybou: ImportError")
            settings = self.reads.pop(0)
            rows = [{"key": k, "value": s.value, "label": s.label, "by": s.by} for k, s in settings.items()]
            return {"ok": True, "settings": rows}
        assert program == app_settings.PUT_BACK
        self.put.append(payload)
        done = [k for k in payload["values"] if k not in self.refuse]
        return {"ok": True, "done": done, "failed": [k for k in payload["values"] if k in self.refuse]}


def _put_back(monkeypatch, app: _App) -> str:
    monkeypatch.setattr(app_settings, "_run", app.run)
    before = app_settings.read("c")
    return app_settings.put_back("c", before, ACCOUNTS)


def test_what_skusac_changed_goes_back_in_its_administrators_name(monkeypatch) -> None:
    """DEV-1126 — the run's own administrator, of the project it tries."""
    after = {
        "fin_smtp_host": app_settings.Setting(SECRET, SMTP.label, ADMIN),
        "fin_smtp_from": app_settings.Setting("skusac@uat.invalid", SENDER.label, PERSON),
    }
    app = _App({"fin_smtp_host": SMTP, "fin_smtp_from": SENDER}, after)

    said = _put_back(monkeypatch, app)

    assert app.put == [{"username": ADMIN, "values": {"fin_smtp_host": "", "fin_smtp_from": ""}}]
    assert said == app_settings.PUT_BACK_SAID.format(labels="Server pošty (SMTP), Odosielateľ e-mailov")
    assert SECRET not in said


def test_a_persons_change_during_the_card_stays(monkeypatch) -> None:
    after = {"fin_smtp_host": app_settings.Setting("smtp.icc.sk", SMTP.label, "zoltan")}
    app = _App({"fin_smtp_host": SMTP}, after)

    assert _put_back(monkeypatch, app) == ""
    assert app.put == []


def test_nothing_changed_nothing_is_said_or_written(monkeypatch) -> None:
    app = _App({"fin_smtp_host": SMTP}, {"fin_smtp_host": SMTP})

    assert _put_back(monkeypatch, app) == ""
    assert app.put == []


def test_a_setting_the_app_would_not_take_back_is_named(monkeypatch) -> None:
    after = {
        "fin_smtp_host": app_settings.Setting(SECRET, SMTP.label, ADMIN),
        "fin_smtp_from": app_settings.Setting("x@uat.invalid", SENDER.label, ADMIN),
    }
    app = _App({"fin_smtp_host": SMTP, "fin_smtp_from": SENDER}, after, refuse=frozenset({"fin_smtp_from"}))

    said = _put_back(monkeypatch, app)

    assert said == " ".join(
        [
            app_settings.PUT_BACK_SAID.format(labels="Server pošty (SMTP)"),
            app_settings.NOT_PUT_BACK.format(labels="Odosielateľ e-mailov"),
        ]
    )


def test_settings_that_cannot_be_read_after_the_card_are_said(monkeypatch) -> None:
    app = _App({"fin_smtp_host": SMTP}, {}, unreadable=True)

    said = _put_back(monkeypatch, app)

    assert said == app_settings.UNREAD_AFTER.format(why="program v kontajneri c skončil chybou: ImportError")
    assert app.put == []


# --- in a run ------------------------------------------------------------------------------------------------------


def test_a_card_puts_back_what_it_changed_and_its_result_says_so(wired, monkeypatch) -> None:  # noqa: F811
    slug = wired.db.get(Project, wired.customer.project_id).slug
    tried = accounts.for_project(slug)
    before = {"fin_smtp_host": SMTP}
    changed = {"fin_smtp_host": app_settings.Setting(SECRET, SMTP.label, tried.admin.username)}
    reads = [before, before, changed, before, changed]  # the run's question, then before and after each card
    put: list[dict] = []

    def run(container, program, payload):
        if program == app_settings.READ:
            settings = reads.pop(0)
            return {
                "ok": True,
                "settings": [{"key": k, "value": s.value, "label": s.label, "by": s.by} for k, s in settings.items()],
            }
        put.append(payload)
        return {"ok": True, "done": list(payload["values"]), "failed": []}

    monkeypatch.setattr(app_settings, "_run", run)
    monkeypatch.setattr(accounts, "backend_container", lambda folder: "uat-magerstav-supis-backend")
    door = accounts.Door(MANAGER, passwords_of(slug), dict(zip(tried.usernames, OWN)))
    monkeypatch.setattr(accounts, "doors", lambda db, c, p, emails=None: [door])
    run_row = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)

    _drive(run_row.id)

    results = wired.db.query(SkusacResult).filter(SkusacResult.run_id == run_row.id).all()
    sentence = app_settings.PUT_BACK_SAID.format(labels="Server pošty (SMTP)")
    assert len(results) == 2 and all(r.said.endswith(f" {sentence}") for r in results), [r.said for r in results]
    assert put == [{"username": tried.admin.username, "values": {"fin_smtp_host": ""}}] * 2
    assert reads == []
    assert all(b.guard == browser.Guard("uat-magerstav-manager.icc.sk", OWN) for b in FakeBrowser.made)
