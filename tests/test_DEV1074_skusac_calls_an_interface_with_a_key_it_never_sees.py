"""DEV-1074 — Tester UAT calls the tried app's interface with a key of its UAT installation: the agent names the key's
setting, NEX Studio Visual puts the value in the header X-Api-Key, the request goes through the run's fence to the app
only, and the key shows nowhere — not in the step, the answer or the record.

29.12.2026, NEX DualBook 0.8.2 at MÁGERSTAV: the card „Začiatok evidencie pre NEX Inbox a NEX Finance“ calls the
interfaces with the keys of NEX Inbox and NEX Finance and ended „Pre človeka“ — the browser could not put a key in a
header and had none. Measured 29.12.2026 in the browser image: through the browser the call with the key answers 200,
without it and with a wrong one 401, a body arrives whole, a redirect is answered and not followed. Approved in the
package 6.3.0.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.services import uat_provisioner
from backend.services.poradca.mcp_server import ToolError
from backend.services.skusac import browser, runner, step_words, tools
from tests.test_DEV978_the_fenced_browser_of_skusac import CONFIG, _FakeProcess, _worker, worker_module  # noqa: F401

CHARTER = Path(__file__).resolve().parents[1] / "templates" / "skusac-charter.md"
KEY = "skusobny-kluc-skusobny-kluc"  # a made-up value, no key anywhere
APP = "https://uat-mager-dualbook.icc.sk"
STATUS = "/api/v1/ext/nex-inbox/status"


def _card(answer: dict) -> tuple[tools.CardSession, _FakeProcess]:
    fenced = browser.FencedBrowser(["uat-mager-dualbook.icc.sk"], run="r1")
    fenced._proc = _FakeProcess([answer])  # type: ignore[assignment]
    card = tools.CardSession(
        fenced,
        [],
        [],
        lambda name: None,
        api_keys={"NEX_INBOX_API_KEY": KEY, "NEX_FINANCE_API_KEY": "kluc-kluc-kluc"},
        app_addresses=[APP, f"{APP.replace('dualbook', 'dualbook-admin')}"],
    )
    return card, fenced._proc  # type: ignore[return-value]


def _api(card: tools.CardSession):
    [tool] = [t for t in tools.build_tools(card) if t.name == "api"]
    return tool


# -- the key never shows ----------------------------------------------------------------------------------------------


async def test_the_key_goes_only_to_the_browser_and_never_comes_back() -> None:
    # an app that echoes the key it got, as a careless interface could
    card, proc = _card({"ok": True, "api": {"status": 200, "type": "application/json", "body": f'{{"got": "{KEY}"}}'}})
    args = {"path": STATUS, "key": "NEX_INBOX_API_KEY"}

    said = await _api(card).handler(args)

    assert proc.steps == [
        {"op": "api", "method": "GET", "url": APP + STATUS, "key": KEY, "body": None},
    ], "the value goes to the fenced browser, which puts it in the header"
    assert said == 'Odpoveď rozhrania: HTTP 200 (application/json)\n{"got": "••••••"}'
    assert KEY not in _api(card).target(args), "the step's sentence names the key's setting, never its value"


async def test_without_a_key_the_interface_is_called_without_one() -> None:
    card, proc = _card({"ok": True, "api": {"status": 401, "type": "application/json", "body": "{}"}})

    await _api(card).handler({"path": STATUS, "method": "post", "body": {"invoices": []}})

    assert proc.steps == [{"op": "api", "method": "POST", "url": APP + STATUS, "key": None, "body": '{"invoices": []}'}]


async def test_a_key_the_installation_has_not_is_said_by_the_names_it_has() -> None:
    card, proc = _card({"ok": True})

    with pytest.raises(ToolError) as refused:
        await _api(card).handler({"path": STATUS, "key": "NEX_GENESIS_API_KEY"})

    assert str(refused.value) == (
        "Kľúč NEX_GENESIS_API_KEY inštalácia UAT nemá; jej kľúče: NEX_FINANCE_API_KEY, NEX_INBOX_API_KEY."
    )
    assert proc.steps == []


async def test_only_the_tried_app_is_called_and_only_with_known_methods() -> None:
    card, proc = _card({"ok": True, "api": {"status": 200, "body": ""}})
    for args in (
        {"path": "https://uat-mager-manager.icc.sk/api/v1/groups", "key": "NEX_INBOX_API_KEY"},
        {"path": "api/v1/ext/nex-inbox/status"},
        {"path": STATUS, "method": "TRACE"},
    ):
        with pytest.raises(ToolError):
            await _api(card).handler(args)
    assert proc.steps == []

    await _api(card).handler({"path": APP + STATUS})
    assert proc.steps[0]["url"] == APP + STATUS


# -- the keys of the run ----------------------------------------------------------------------------------------------


def test_the_run_takes_the_set_interface_keys_of_the_customers_uat_installation(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(uat_provisioner, "UAT_ROOT", tmp_path)
    folder = tmp_path / "mager" / "nex-dualbook"
    folder.mkdir(parents=True)
    (folder / ".env").write_text(
        f"NEX_INBOX_API_KEY={KEY}\nNEX_FINANCE_API_KEY=\nDB_PASSWORD=tajne\nNEX_MANAGER_API_KEY_FILE=/x\n",
        encoding="utf-8",
    )
    customer = SimpleNamespace(slug="MAGER", subdomain=None)
    project = SimpleNamespace(slug="nex-dualbook")

    assert runner.api_keys(customer, project) == {"NEX_INBOX_API_KEY": KEY}  # type: ignore[arg-type]
    assert runner.api_keys(SimpleNamespace(slug="icc", subdomain=None), project) == {}  # type: ignore[arg-type]


def test_each_card_gets_the_keys_and_the_apps_addresses() -> None:
    ctx = SimpleNamespace(
        doors=[],
        file_readers={"Karta": lambda name: None},
        api_keys={"NEX_INBOX_API_KEY": KEY},
        addresses={"": APP, "web": APP + "-web", "admin": APP},
        mail_addresses={},
        mailbox_problem="",
        run_accounts=None,
        bank_user="",  # DEV-1073 — the session also carries the installation's user in the test bank of UAT
        plane={},  # DEV-1304 — and the installation's workspace in the test Plane of UAT
    )

    card = runner._card_session(object(), ctx, runner.uat_guide.Section(title="Karta"))  # type: ignore[arg-type]

    assert (card.api_keys, card.app_addresses) == ({"NEX_INBOX_API_KEY": KEY}, [APP, APP + "-web"])


# -- in the browser ---------------------------------------------------------------------------------------------------


class _Request:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    def fetch(self, url: str, **kwargs):
        self.calls.append((url, kwargs))
        return SimpleNamespace(status=200, headers={"content-type": "application/json"}, text=lambda: '{"ok": true}')


def test_the_browser_puts_the_key_in_the_header_and_follows_no_redirect(worker_module) -> None:  # noqa: F811
    worker = _worker(worker_module)
    request = _Request()
    worker.context.request = request
    url = "https://uat-mager-inbox.icc.sk/api/v1/ext/x"

    answer = worker.op_api("POST", url, key=KEY, body="{}")

    assert request.calls == [
        (
            url,
            {
                "method": "POST",
                "headers": {"X-Api-Key": KEY, "Content-Type": "application/json"},
                "data": "{}",
                "max_redirects": 0,
                "timeout": CONFIG["step_ms"],
            },
        )
    ]
    assert answer == {"api": {"status": 200, "type": "application/json", "body": '{"ok": true}'}}


def test_the_browser_calls_no_address_out_of_the_fence_nor_the_guarded_nex_manager(worker_module) -> None:  # noqa: F811
    worker = _worker(worker_module)
    worker.context.request = _Request()
    worker.guarded = "uat-icc-manager.icc.sk"
    worker.allowed.add(worker.guarded)  # the fence lets the browser open NEX Manager; its interface stays closed

    for url in ("https://www.google.com/", "https://uat-icc-manager.icc.sk/api/v1/groups", "file:///etc/passwd"):
        with pytest.raises(worker_module.Refused):
            worker.op_api("GET", url, key=KEY)
    assert worker.context.request.calls == []


# -- the words --------------------------------------------------------------------------------------------------------


def test_the_step_is_said_with_the_keys_name() -> None:
    say = step_words.of("api")

    assert say({"path": STATUS, "key": "NEX_INBOX_API_KEY"}) == (
        "volá rozhranie aplikácie GET /api/v1/ext/nex-inbox/status s kľúčom NEX_INBOX_API_KEY"
    )
    assert say({"path": APP + STATUS, "method": "post"}) == (
        "volá rozhranie aplikácie POST /api/v1/ext/nex-inbox/status bez kľúča"
    )


def test_the_charter_says_the_agent_never_sees_the_key() -> None:
    text = " ".join(CHARTER.read_text(encoding="utf-8").split())

    assert "zavoláš nástrojom `api`" in text
    assert "hodnotu kľúča doplní NEX Studio Visual a ty ju neuvidíš ani nezapíšeš" in text


# -- the protocol ---------------------------------------------------------------------------------------------------


def test_every_step_of_the_worker_is_in_its_protocol(worker_module) -> None:  # noqa: F811
    """DEV-1070, DEV-1074 — the worker answers a step only by its table; a step method missing from it is refused as
    unknown in a real run. The steps „folder“ and „api“ were committed without it — the dead-code guard found them."""
    steps = {name.removeprefix("op_") for name in vars(worker_module.Worker) if name.startswith("op_")}

    assert set(worker_module.OPERATIONS) == steps
    assert {"folder", "api"} <= steps
