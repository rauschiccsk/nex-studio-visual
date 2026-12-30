"""DEV-1017 — Tester UAT reads the e-mail an app in UAT sends: a test mailbox that passes nothing on, addresses of its
accounts in it, and the tool ``mail``.

29.12.2026 Tester UAT tried NEX Finance at MÁGERSTAV and marked the card „Sprievodca a skúšobný e-mail“ „Nefunguje“,
though the app worked: its accounts had no e-mail address, and there was nowhere to see whether an e-mail came — UAT had
no mail server. Director: „…môj cieľ aby náš teszter v UAT-e všetko vedel otesztovať.“
"""

from __future__ import annotations

import asyncio
import io
import json
import sys
import types
import uuid
from datetime import datetime, timezone
from typing import Any

import httpx
import pytest
from sqlalchemy import Boolean, DateTime, Integer, String, Uuid, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from backend.config.settings import settings
from backend.services import deploy, uat_mailbox
from backend.services.poradca.mcp_server import ToolError
from backend.services.skusac import accounts, browser, fence, runner, step_words, tools
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_DEV980_skusac_tries_the_cards import _Ctx
from tests.test_DEV995_the_version_on_uat_and_the_cards_carried_into_it import EXPORT
from tests.test_DEV1064_a_carried_card_gets_its_own_test_files import _world

RUN = uuid.UUID("1a2b3c4d-0000-4000-8000-000000000001")
ADMIN_MAIL = f"skusac.magerstav.1a2b3c4d@{settings.uat_mailbox_name}"
PERSON_MAIL = f"skusac-pouzivatel.magerstav.1a2b3c4d@{settings.uat_mailbox_name}"
STARTED = "2026-12-29T08:00:00.123456789Z"
#: 2026-12-29T08:00:00Z — a certificate written then is not newer than the start above.
STARTED_EPOCH = 1798531200
#: The module's own ``_name`` — taken when the tests are collected, before the suite's default fixture replaces it.
_REAL_NAME = uat_mailbox._name


# --- the mailbox -----------------------------------------------------------------------------------------------------


def _pairs(argv: list[str]) -> list[tuple[str, str]]:
    return list(zip(argv, argv[1:]))


def test_the_mailbox_takes_mail_under_its_name_with_its_certificate_and_passes_none_on() -> None:
    argv = uat_mailbox.start_argv()
    pairs = _pairs(argv)
    name = settings.uat_mailbox_name
    live, archive = f"/etc/letsencrypt/live/{name}", f"/etc/letsencrypt/archive/{name}"

    assert argv[:2] == ["run", "-d"]
    assert ("--network", settings.this_machine.network) in pairs and ("--network-alias", name) in pairs
    assert ("--mount", f"type=bind,source={live},target={live},readonly") in pairs
    assert ("--mount", f"type=bind,source={archive},target={archive},readonly") in pairs
    assert ("--smtp-tls-cert", f"{live}/fullchain.pem") in pairs and ("--smtp-tls-key", f"{live}/privkey.pem") in pairs
    assert "--smtp-auth-accept-any" in argv
    assert ("--allowed-hosts", f"{name},{settings.uat_mailbox_container}") in pairs
    assert not [a for a in argv if "relay" in a.lower()], "nothing sent in UAT may reach a real person"
    assert ("--label", f"traefik.http.routers.uat-mailbox.rule=Host(`{name}`)") in pairs
    assert ("--label", "traefik.http.routers.uat-mailbox.entrypoints=web") in pairs
    assert ("--label", "traefik.http.services.uat-mailbox.loadbalancer.server.port=8025") in pairs
    assert ("--label", f"{uat_mailbox.LABEL}={uat_mailbox.spec()}") in pairs
    assert argv.index(settings.uat_mailbox_image) > argv.index(f"{uat_mailbox.LABEL}={uat_mailbox.spec()}")


class _Docker:
    """Docker as the mailbox sees it: what ``inspect`` answers, the certificate's time, what a start says."""

    def __init__(
        self, inspect: tuple[int, str], *, certificate: int = STARTED_EPOCH - 60, start: tuple[int, str] = (0, "id")
    ):
        self.inspect, self.certificate, self.start = inspect, certificate, start
        self.calls: list[tuple[str, ...]] = []

    def __call__(self, *args: str, timeout: float = 0) -> tuple[int, str]:
        self.calls.append(args)
        if args[0] == "inspect":
            return self.inspect
        if args[0] == "exec":
            return 0, str(self.certificate)
        if args[0] == "run":
            return self.start
        return 0, ""

    @property
    def verbs(self) -> list[str]:
        return [call[0] for call in self.calls]


def _running(spec: str = "", running: str = "true") -> tuple[int, str]:
    return 0, f"{spec or uat_mailbox.spec()}|{running}|{STARTED}"


def test_a_missing_mailbox_is_started(monkeypatch) -> None:
    docker = _Docker((1, "Error: No such object: uat-mailbox"))
    monkeypatch.setattr(uat_mailbox, "_docker", docker)

    assert uat_mailbox.ensure() == (True, "")
    assert docker.verbs == ["inspect", "rm", "run"]
    assert list(docker.calls[-1]) == uat_mailbox.start_argv()


@pytest.mark.parametrize("state", [_running(spec="started-by-an-older-version"), _running(running="false")])
def test_a_mailbox_started_otherwise_or_stopped_is_started_again(monkeypatch, state) -> None:
    docker = _Docker(state)
    monkeypatch.setattr(uat_mailbox, "_docker", docker)

    assert uat_mailbox.ensure() == (True, "")
    assert docker.verbs == ["inspect", "rm", "run"]


def test_a_mailbox_running_as_wanted_is_left_alone(monkeypatch) -> None:
    docker = _Docker(_running())
    monkeypatch.setattr(uat_mailbox, "_docker", docker)

    assert uat_mailbox.ensure() == (True, "")
    assert docker.verbs == ["inspect", "exec"]


def test_a_certificate_renewed_since_the_start_restarts_the_mailbox(monkeypatch) -> None:
    """Mailpit reads its certificate once; certbot renews it ~30 days before it ends."""
    docker = _Docker(_running(), certificate=STARTED_EPOCH + 60)
    monkeypatch.setattr(uat_mailbox, "_docker", docker)

    assert uat_mailbox.ensure() == (True, "")
    assert docker.verbs == ["inspect", "exec", "restart"]
    assert docker.calls[1][-1] == f"/etc/letsencrypt/live/{settings.uat_mailbox_name}/fullchain.pem"


def test_a_mailbox_that_does_not_start_says_why(monkeypatch) -> None:
    refused = "Error response from daemon: invalid mount config: bind source path does not exist: /etc/letsencrypt/x"
    docker = _Docker((1, "Error: No such object: uat-mailbox"), start=(125, f"docker: {refused}"))
    monkeypatch.setattr(uat_mailbox, "_docker", docker)

    assert uat_mailbox.ensure() == (False, f"Skúšobná schránka pošty UAT sa nespustila: docker: {refused}")


def test_docker_that_does_not_answer_is_not_a_missing_mailbox(monkeypatch) -> None:
    docker = _Docker((1, "Docker neodpovedal: FileNotFoundError"))
    monkeypatch.setattr(uat_mailbox, "_docker", docker)

    assert uat_mailbox.ensure() == (
        False,
        "Skúšobná schránka pošty UAT sa nedá overiť: Docker neodpovedal: FileNotFoundError",
    )
    assert docker.verbs == ["inspect"]


def test_a_name_without_its_record_keeps_only_the_page_from_people(monkeypatch) -> None:
    monkeypatch.setattr(uat_mailbox, "_docker", _Docker(_running()))
    monkeypatch.setattr(
        uat_mailbox,
        "_name",
        lambda: (
            False,
            "Verejné DNS na meno uat-mailbox.icc.sk neodpovedá (timeout) — nasadenie nezačalo; skús ho o chvíľu znova.",
        ),
    )

    assert uat_mailbox.ensure() == (
        True,
        f"Stránka skúšobnej schránky pošty {settings.uat_mailbox_name} sa ľuďom neotvorí: Verejné DNS na meno "
        "uat-mailbox.icc.sk neodpovedá (timeout).",
    )


def test_the_name_of_the_page_is_made_by_the_cockpit_for_this_machine(monkeypatch) -> None:
    from backend.services import installation_names

    asked: list = []
    monkeypatch.setattr(
        installation_names, "ensure_names", lambda names, host, owner: asked.append((names, host, owner)) or (True, "")
    )

    assert _REAL_NAME() == (True, "")
    assert asked == [([settings.uat_mailbox_name], None, uat_mailbox.OWNER)]


def test_an_address_is_one_per_account_customer_and_run() -> None:
    other = uuid.UUID("99999999-0000-4000-8000-000000000001")

    assert uat_mailbox.address("skusac", "magerstav", RUN) == ADMIN_MAIL
    assert uat_mailbox.address("skusac", "magerstav", other) != ADMIN_MAIL
    assert uat_mailbox.address("skusac", "icc", RUN) != ADMIN_MAIL


# --- reading it ------------------------------------------------------------------------------------------------------


def _message(mid: str, to: str, subject: str, created: str, **more: Any) -> dict[str, Any]:
    return {
        "ID": mid,
        "Created": created,
        "Date": created,
        "From": {"Name": "NEX Finance", "Address": "finance@uat.invalid"},
        "To": [{"Name": "", "Address": to}],
        "Cc": [],
        "Subject": subject,
        "Text": more.get("Text", ""),
        "HTML": more.get("HTML", ""),
        "Attachments": more.get("Attachments", []),
    }


def _mailpit(messages: list[dict[str, Any]], asked: list[str]) -> httpx.AsyncClient:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/search":
            query = request.url.params["query"]
            asked.append(query)
            wanted = query.removeprefix('addressed:"').removesuffix('"')
            found = [m for m in messages if wanted in [p["Address"] for p in m["To"] + m["Cc"]]]
            return httpx.Response(
                200, json={"messages": [{k: m[k] for k in ("ID", "Created", "Subject")} for m in found]}
            )
        mid = request.url.path.rsplit("/", 1)[-1]
        return httpx.Response(200, json=next(m for m in messages if m["ID"] == mid))

    return httpx.AsyncClient(base_url="http://uat-mailbox:8025", transport=httpx.MockTransport(handle))


MESSAGES = [
    _message("old", ADMIN_MAIL, "Výkaz za november", "2026-12-29T10:00:00Z", Text="Výkaz v prílohe."),
    _message(
        "new",
        PERSON_MAIL,
        "Skúšobný e-mail",
        "2026-12-29T11:00:00Z",
        HTML='<p>Dobrý deň,</p><p>toto je <b>skúšobný</b> e-mail.</p><a href="https://uat-mager-finance.icc.sk/potvrd?a=1&amp;b=2">Potvrdiť</a>',
        Attachments=[{"FileName": "vykaz.pdf", "ContentType": "application/pdf", "Size": 2048}],
    ),
    _message("elsewhere", "niekto@uat.invalid", "Cudzí", "2026-12-29T12:00:00Z", Text="nie pre Testera"),
]


def test_reading_asks_for_each_address_and_gives_the_newest_first(monkeypatch) -> None:
    asked: list[str] = []
    monkeypatch.setattr(uat_mailbox, "_client", lambda: _mailpit(MESSAGES, asked))

    mails = asyncio.run(uat_mailbox.read([ADMIN_MAIL, PERSON_MAIL]))

    assert asked == [f'addressed:"{ADMIN_MAIL}"', f'addressed:"{PERSON_MAIL}"'], "To, Cc and Bcc — one query each"
    assert [m.subject for m in mails] == ["Skúšobný e-mail", "Výkaz za november"]
    newest = mails[0]
    assert newest.sender == "NEX Finance <finance@uat.invalid>" and newest.to == [PERSON_MAIL]
    assert newest.text == "Dobrý deň,\ntoto je skúšobný e-mail.\nPotvrdiť", "an e-mail in HTML only is read as text"
    assert newest.links == ["https://uat-mager-finance.icc.sk/potvrd?a=1&b=2"]
    assert newest.attachments == [uat_mailbox.Attachment("vykaz.pdf", "application/pdf", 2048)]


def test_a_long_text_is_cut(monkeypatch) -> None:
    long = [
        _message("l", ADMIN_MAIL, "Dlhý", "2026-12-29T10:00:00Z", Text="a" * (settings.skusac_mail_text_chars + 50))
    ]
    monkeypatch.setattr(uat_mailbox, "_client", lambda: _mailpit(long, []))

    (mail,) = asyncio.run(uat_mailbox.read([ADMIN_MAIL]))

    assert mail.text == "a" * settings.skusac_mail_text_chars + " …"


def test_a_mailbox_that_does_not_answer_says_so(monkeypatch) -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    monkeypatch.setattr(
        uat_mailbox,
        "_client",
        lambda: httpx.AsyncClient(base_url="http://uat-mailbox:8025", transport=httpx.MockTransport(down)),
    )

    with pytest.raises(
        uat_mailbox.MailboxUnavailable, match=r"^Skúšobná schránka pošty UAT neodpovedá \(ConnectError\)\.$"
    ):
        asyncio.run(uat_mailbox.read([ADMIN_MAIL]))


# --- the tool ``mail`` -----------------------------------------------------------------------------------------------


class _Browser:
    def __init__(self) -> None:
        self.hidden: set[str] = set()

    def hide(self, *values: str) -> None:
        self.hidden.update(values)

    def mask(self, value: Any) -> Any:
        return browser.masked(value, self.hidden)


def _card(addresses: dict[str, str], problem: str = "") -> tuple[tools.CardSession, dict[str, Any]]:
    session = tools.CardSession(
        _Browser(),
        [],
        [],
        lambda name: None,
        mail_addresses=addresses,
        mailbox_problem=problem,
        run_accounts=MAIL_ACCOUNTS,
    )
    return session, {t.name: t for t in tools.build_tools(session)}


#: DEV-1126 — the accounts of a run of NEX Finance; their addresses keep the role's short name.
MAIL_ACCOUNTS = accounts.for_project("nex-finance")
ADDRESSES = {MAIL_ACCOUNTS.admin.username: ADMIN_MAIL, MAIL_ACCOUNTS.person.username: PERSON_MAIL}


def test_the_tool_reads_the_mail_of_the_runs_accounts(monkeypatch) -> None:
    asked: list[list[str]] = []

    async def read(addresses):
        asked.append(list(addresses))
        return [
            uat_mailbox.Mail(
                "2026-12-29T11:00:00Z",
                "NEX Finance <finance@uat.invalid>",
                [PERSON_MAIL],
                [],
                "Skúšobný e-mail",
                "Dobrý deň, heslo-z-behu bolo zmenené.",
                ["https://uat-mager-finance.icc.sk/potvrd"],
                [uat_mailbox.Attachment("vykaz.pdf", "application/pdf", 2048)],
            )
        ]

    monkeypatch.setattr(uat_mailbox, "read", read)
    card, named = _card(dict(ADDRESSES))
    card.browser.hide("heslo-z-behu")

    said = asyncio.run(named["mail"].handler({}))

    assert asked == [[ADMIN_MAIL, PERSON_MAIL]]
    assert said.splitlines() == [
        f"E-maily na adresy kont Testera (admin {ADMIN_MAIL}, user {PERSON_MAIL}), najnovší prvý — 1:",
        f"1. 2026-12-29T11:00:00Z · od: NEX Finance <finance@uat.invalid> · komu: {PERSON_MAIL}",
        "   Predmet: Skúšobný e-mail",
        "   Prílohy: vykaz.pdf (application/pdf, 2048 B)",
        "   Odkazy: https://uat-mager-finance.icc.sk/potvrd",
        "   Text:",
        f"   Dobrý deň, {browser.MASK} bolo zmenené.",
    ]
    assert card.steps == 1


def test_the_tool_reads_one_account_when_asked(monkeypatch) -> None:
    asked: list[list[str]] = []

    async def read(addresses):
        asked.append(list(addresses))
        return []

    monkeypatch.setattr(uat_mailbox, "read", read)
    _card_session, named = _card(dict(ADDRESSES))

    said = asyncio.run(named["mail"].handler({"account": "admin"}))

    assert asked == [[ADMIN_MAIL]]
    assert said.startswith(f"Na adresy kont Testera (admin {ADMIN_MAIL}) zatiaľ neprišiel žiadny e-mail.")


def test_without_the_mailbox_the_tool_says_why() -> None:
    _card_session, named = _card({}, "Skúšobná schránka pošty UAT sa nespustila: docker: chyba.")

    with pytest.raises(ToolError) as said:
        asyncio.run(named["mail"].handler({}))

    assert str(said.value) == (
        "Kontá Testera v tomto behu e-mailovú adresu nemajú — Skúšobná schránka pošty UAT sa nespustila: docker: "
        "chyba. Kartu, ktorá chce overiť e-mail, zapíš „pre_cloveka“ s týmto dôvodom."
    )


def test_a_mailbox_that_does_not_answer_is_said_to_the_agent(monkeypatch) -> None:
    async def read(addresses):
        raise uat_mailbox.MailboxUnavailable("Skúšobná schránka pošty UAT neodpovedá (ConnectError).")

    monkeypatch.setattr(uat_mailbox, "read", read)
    _card_session, named = _card(dict(ADDRESSES))

    with pytest.raises(ToolError, match=r"^Skúšobná schránka pošty UAT neodpovedá \(ConnectError\)\.$"):
        asyncio.run(named["mail"].handler({}))


def test_the_live_step_says_whose_mail_is_read() -> None:
    sentence = step_words.of("mail")

    assert [sentence({}), sentence({"account": "admin"}), sentence({"account": "user"})] == [
        "číta poštu kont Testera",
        "číta poštu konta správcu",
        "číta poštu konta bežného používateľa",
    ]


# --- the run ---------------------------------------------------------------------------------------------------------


def _load(project, monkeypatch):  # noqa: F811
    db, customer, v030 = _world(project)
    given: list = []
    monkeypatch.setattr(runner, "SessionLocal", lambda: _Ctx(db))
    monkeypatch.setattr(runner, "known_secret_values", lambda db, p: [])
    monkeypatch.setattr(fence, "allowed_hosts", lambda db, c, p: [])
    monkeypatch.setattr(fence, "other_apps", lambda db, c, p: {})
    monkeypatch.setattr(deploy, "uat_addresses", lambda c, p: {})
    monkeypatch.setattr(deploy, "manager_urls", lambda db, env: {})
    monkeypatch.setattr(accounts, "doors", lambda db, c, p, emails=None: given.append(emails) or [])
    run = runner.SkusacRun(customer_id=customer.id, version_id=v030.id, status="queued", cards=[], steps=[])
    db.add(run)
    db.flush()
    ctx, _cards = runner._load(run.id)
    return ctx, given, run.id


def test_a_run_gives_its_accounts_addresses_in_the_mailbox(project, monkeypatch) -> None:  # noqa: F811
    ctx, given, run_id = _load(project, monkeypatch)

    wanted = {a.username: uat_mailbox.address(a.mail_name, "magerstav", run_id) for a in ctx.run_accounts}
    assert ctx.run_accounts == accounts.for_project(project[1].name), (
        "DEV-1126 — the run's own accounts, of its project"
    )
    assert ctx.mail_addresses == wanted and ctx.mailbox_problem == ""
    assert given == [wanted], "the accounts are made with the addresses"
    card = runner._card_session(None, ctx, runner.uat_guide.Section(title=EXPORT))
    assert (card.mail_addresses, card.mailbox_problem) == (wanted, "")


def test_without_the_mailbox_the_run_goes_on_and_says_why(project, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(uat_mailbox, "ensure", lambda: (False, "Skúšobná schránka pošty UAT sa nespustila: chyba"))

    ctx, given, _run_id = _load(project, monkeypatch)

    assert ctx.mail_addresses == {} and ctx.mailbox_problem == "Skúšobná schránka pošty UAT sa nespustila: chyba"
    assert given == [None], "the accounts keep what they had"


def test_the_card_brief_says_the_addresses_and_the_server() -> None:
    assert runner.mail_text(dict(ADDRESSES), "", MAIL_ACCOUNTS).splitlines() == [
        "Pošta (nástroj mail) — e-maily z UAT chodia do skúšobnej schránky pošty UAT, nikomu inému:",
        f"- konto správcu (admin): {ADMIN_MAIL}",
        f"- konto používateľa (user): {PERSON_MAIL}",
        f"- server pošty UAT, keď ho karta v aplikácii nastavuje: server {settings.uat_mailbox_name}, port "
        f"{settings.uat_mailbox_smtp_port}, zabezpečenie STARTTLS, prihlasovacie meno a heslo ľubovoľné alebo žiadne",
    ]
    assert runner.mail_text({}, "Schránka nebeží.", MAIL_ACCOUNTS) == (
        "Pošta: kontá Testera v tomto behu e-mailovú adresu nemajú — Schránka nebeží. Kartu, ktorá chce overiť e-mail, "
        "zapíš „pre_cloveka“ s týmto dôvodom."
    )


def test_the_card_prompt_carries_the_mail_part(project, monkeypatch) -> None:  # noqa: F811
    ctx, _given, _run_id = _load(project, monkeypatch)

    prompt = runner.card_prompt(ctx, runner.uat_guide.Section(title="Karta"), 1, 1, "")

    assert runner.mail_text(ctx.mail_addresses, "", ctx.run_accounts) in prompt.split("\n\n")


# --- the accounts ----------------------------------------------------------------------------------------------------


class _Base(DeclarativeBase):
    pass


class _User(_Base):
    __tablename__ = "kit_users"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    username: Mapped[str] = mapped_column(String(100), unique=True)
    email: Mapped[str | None] = mapped_column(String(255))
    password_hash: Mapped[str | None] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(10))
    is_active: Mapped[bool] = mapped_column(Boolean)
    first_name: Mapped[str | None] = mapped_column(String(100))
    last_name: Mapped[str | None] = mapped_column(String(100))
    must_change_password: Mapped[bool] = mapped_column(Boolean)
    failed_logins: Mapped[int] = mapped_column(Integer)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source: Mapped[str] = mapped_column(String(10))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


def _program(monkeypatch, capsys, emails: dict[str, str] | None) -> dict[str, str | None]:
    """The accounts program of the template, run against its table in SQLite; the accounts' e-mail after it."""
    engine = create_engine("sqlite://")
    _Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(
            _User(
                username=MAIL_ACCOUNTS.admin.username,
                email="stara@uat.invalid",
                role="admin",
                is_active=True,
                must_change_password=False,
                failed_logins=0,
                source="local",
                created_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
            )
        )
        db.commit()
    kit = types.SimpleNamespace(
        _session_factory=lambda: Session(engine),
        clock=lambda: datetime(2026, 12, 29, tzinfo=timezone.utc),
        bcrypt_rounds=4,
    )
    for name, module in {
        "app": types.ModuleType("app"),
        "app.kit": types.SimpleNamespace(kit=kit),
        "nex_app_kit": types.SimpleNamespace(User=_User),
        "nex_app_kit.passwords": types.SimpleNamespace(
            hash_password=lambda pw, rounds: f"h:{pw}", verify_password=lambda pw, h: h == f"h:{pw}"
        ),
    }.items():
        monkeypatch.setitem(sys.modules, name, module)
    sent: list[dict] = []
    monkeypatch.setattr(
        accounts, "_run_program", lambda container, payload: sent.append(payload) or _exec(monkeypatch, capsys, payload)
    )
    monkeypatch.setattr(accounts, "backend_container", lambda folder: "uat-magerstav-manager-backend")
    folder = accounts.uat_provisioner.UAT_ROOT / "magerstav" / "manager"
    accounts.ensure(folder, MAIL_ACCOUNTS, grant_modules=False, emails=emails)
    with Session(engine) as db:
        return {u.username: u.email for u in db.scalars(select(_User))}


def _exec(monkeypatch, capsys, payload: dict) -> str:
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
    exec(compile(accounts.PROGRAM, "skusac-accounts", "exec"), {})  # noqa: S102
    return capsys.readouterr().out.strip().splitlines()[-1]


def test_the_accounts_get_the_runs_addresses(monkeypatch, capsys) -> None:
    assert _program(monkeypatch, capsys, dict(ADDRESSES)) == ADDRESSES


def test_without_addresses_an_account_keeps_its_own(monkeypatch, capsys) -> None:
    assert _program(monkeypatch, capsys, None) == {
        MAIL_ACCOUNTS.admin.username: "stara@uat.invalid",
        MAIL_ACCOUNTS.person.username: None,
    }


# --- the deploy ------------------------------------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(("ensured", "warned"), [((True, ""), False), ((False, "Schránka sa nespustila."), True)])
async def test_a_uat_deploy_keeps_the_mailbox_running(db_session, monkeypatch, ensured, warned) -> None:
    from backend.services import deploy as deploy_service
    from tests.test_deploy_service import _make_customer, _make_project, _make_user, _make_version

    user = _make_user(db_session)
    app = _make_project(db_session, user=user, slug=f"nex-finance-{uuid.uuid4().hex[:6]}")
    _make_version(db_session, app, "0.1.0")
    customer = _make_customer(db_session, app)
    calls: list = []
    monkeypatch.setattr(uat_mailbox, "ensure", lambda: calls.append("ensure") or ensured)

    async def _runner(**_kwargs):
        return deploy_service.RunnerResult(True, "OK", "https://uat-icc-finance.icc.sk", [])

    event, _url, _bumped = await deploy_service.deploy(
        db_session, customer.id, version_number="0.1.0", environment="uat", actor_id=user.id, deploy_runner=_runner
    )

    assert calls == ["ensure"] and event.status == "ok"
    assert ("Schránka sa nespustila." in list(event.warnings)) is warned
