"""DEV-1128 — Tester UAT sends a card's file by e-mail into the mailbox an app in UAT downloads: the mail server of UAT
the cockpit keeps, and the tool ``send_mail``, which sends to it only.

30.12.2026 17 cards of Tester UAT stayed „Pre človeka“ — their preparation sends an e-mail with a file of the test set
to the mailbox the app downloads (NEX Inbox 2.5.x at MÁGERSTAV 13 cards, NEX DualBook 0.8.x 4). Tester: „Nástroje
Testera e-maily len čítajú a neodošlú ich.“ Director on the proposal of a test mail server for UAT: „súhlasím“.
"""

from __future__ import annotations

import asyncio
import smtplib
import uuid
from email.message import EmailMessage
from typing import Any, Optional

import pytest

from backend.config.settings import settings
from backend.services import uat_mail_server, uat_mailbox
from backend.services.poradca.mcp_server import ToolError
from backend.services.skusac import accounts, runner, step_words, tools
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_DEV1017_skusac_reads_the_mail_of_uat import _load

INVOICE = "faktury/2612501.pdf"
PDF = b"%PDF-1.7 faktura 2612501"
#: The mailbox NEX Inbox at MÁGERSTAV downloads in UAT, as its mail-settings screen shows it.
INBOX = "uat-magerstav-inbox@isnex.ai"


def _pairs(argv: list[str]) -> list[tuple[str, str]]:
    return list(zip(argv, argv[1:]))


# --- the mail server -------------------------------------------------------------------------------------------------


def test_the_server_runs_on_the_uat_network_only_fenced_and_relays_nothing() -> None:
    argv = uat_mail_server.start_argv()
    pairs = _pairs(argv)
    name = settings.uat_mail_server_name

    assert argv[:2] == ["run", "-d"]
    assert ("--name", name) in pairs and ("--restart", "unless-stopped") in pairs
    assert ("--network", settings.this_machine.network) in pairs and ("--network-alias", name) in pairs
    assert "--read-only" in argv and ("--security-opt", "no-new-privileges") in pairs
    assert ("--tmpfs", f"/tmp:size={settings.uat_mail_server_tmp_mb}m") in pairs
    assert ("--memory", settings.uat_mail_server_memory) in pairs
    assert ("--pids-limit", str(settings.uat_mail_server_pids)) in pairs
    assert ("--env", f"GREENMAIL_OPTS={uat_mail_server.GREENMAIL_OPTS}") in pairs
    for option in ("setup.test.smtp", "setup.test.imap", "hostname=0.0.0.0", "auth.disabled"):
        assert f"-Dgreenmail.{option}" in uat_mail_server.GREENMAIL_OPTS
    assert not [a for a in argv if a.startswith(("-p", "--publish", "-P"))], "no port of this machine"
    assert not [a for a in argv if "traefik" in a.lower()], "no route for people"
    assert not [a for a in argv if "relay" in a.lower()], "nothing sent in UAT may reach a real person"
    assert ("--label", f"{uat_mail_server.LABEL}={uat_mail_server.spec()}") in pairs
    assert argv[-1] == settings.uat_mail_server_image and ":" in argv[-1] and not argv[-1].endswith(":latest")


def test_a_server_started_otherwise_has_another_fingerprint(monkeypatch) -> None:
    before = uat_mail_server.spec()

    monkeypatch.setattr(settings, "uat_mail_server_image", "greenmail/standalone:2.1.6")

    assert uat_mail_server.spec() != before


class _Docker:
    """Docker as the server sees it: what ``inspect`` answers and what a start says."""

    def __init__(self, inspect: tuple[int, str], *, start: tuple[int, str] = (0, "id")):
        self.inspect, self.start = inspect, start
        self.calls: list[tuple[str, ...]] = []

    def __call__(self, *args: str, timeout: float = 0) -> tuple[int, str]:
        self.calls.append(args)
        if args[0] == "inspect":
            return self.inspect
        if args[0] == "run":
            return self.start
        return 0, ""

    @property
    def verbs(self) -> list[str]:
        return [call[0] for call in self.calls]


def _running(spec: str = "", running: str = "true") -> tuple[int, str]:
    return 0, f"{spec or uat_mail_server.spec()}|{running}"


def test_a_missing_server_is_started(monkeypatch) -> None:
    docker = _Docker((1, "Error: No such object: uat-mail-server"))
    monkeypatch.setattr(uat_mail_server, "_docker", docker)

    assert uat_mail_server.ensure() == (True, "")
    assert docker.verbs == ["inspect", "rm", "run"]
    assert list(docker.calls[-1]) == uat_mail_server.start_argv()


@pytest.mark.parametrize("state", [_running(spec="started-by-an-older-version"), _running(running="false")])
def test_a_server_started_otherwise_or_stopped_is_started_again(monkeypatch, state) -> None:
    docker = _Docker(state)
    monkeypatch.setattr(uat_mail_server, "_docker", docker)

    assert uat_mail_server.ensure() == (True, "")
    assert docker.verbs == ["inspect", "rm", "run"]


def test_a_server_running_as_wanted_is_left_alone(monkeypatch) -> None:
    docker = _Docker(_running())
    monkeypatch.setattr(uat_mail_server, "_docker", docker)

    assert uat_mail_server.ensure() == (True, "")
    assert docker.verbs == ["inspect"]


def test_a_server_that_does_not_start_says_why(monkeypatch) -> None:
    docker = _Docker((1, "Error: No such object: uat-mail-server"), start=(125, "docker: pull access denied"))
    monkeypatch.setattr(uat_mail_server, "_docker", docker)

    assert uat_mail_server.ensure() == (False, "Skúšobný poštový server UAT sa nespustil: docker: pull access denied")


def test_docker_that_does_not_answer_is_not_a_missing_server(monkeypatch) -> None:
    docker = _Docker((1, "Docker neodpovedal: FileNotFoundError"))
    monkeypatch.setattr(uat_mail_server, "_docker", docker)

    assert uat_mail_server.ensure() == (
        False,
        "Skúšobný poštový server UAT sa nedá overiť: Docker neodpovedal: FileNotFoundError",
    )
    assert docker.verbs == ["inspect"]


# --- sending ---------------------------------------------------------------------------------------------------------


class _Smtp:
    """``smtplib.SMTP`` as the server answers it: who was reached and what was sent."""

    def __init__(self, refuse: int = 0, fail: Optional[Exception] = None) -> None:
        self.refuse, self.fail = refuse, fail
        self.opened: list[tuple[str, int, Any]] = []
        self.sent: list[tuple[EmailMessage, str, list[str]]] = []

    def __call__(self, host: str, port: int, timeout: Any = None) -> "_Smtp":
        self.opened.append((host, port, timeout))
        if self.refuse:
            self.refuse -= 1
            raise ConnectionRefusedError(111, "Connection refused")
        return self

    def __enter__(self) -> "_Smtp":
        return self

    def __exit__(self, *exc: Any) -> bool:
        return False

    def send_message(self, mail: EmailMessage, from_addr: str, to_addrs: list[str]) -> dict:
        if self.fail is not None:
            raise self.fail
        self.sent.append((mail, from_addr, to_addrs))
        return {}


def _smtp(monkeypatch, **how: Any) -> _Smtp:
    smtp = _Smtp(**how)
    monkeypatch.setattr(uat_mail_server.smtplib, "SMTP", smtp)
    monkeypatch.setattr(settings, "uat_mail_server_retry_seconds", 0.0)
    return smtp


class _Browser:
    def hide(self, *values: str) -> None:
        pass


def _card(files: tuple[str, ...] = (INVOICE,), read=lambda name: PDF) -> tuple[tools.CardSession, dict[str, Any]]:
    session = tools.CardSession(_Browser(), [], list(files), read, run_accounts=accounts.for_project("nex-inbox"))
    return session, {t.name: t for t in tools.build_tools(session)}


def _send(named: dict[str, Any], **args: Any) -> str:
    return asyncio.run(named["send_mail"].handler(args))


def test_the_tool_sends_the_cards_file_to_the_mail_server_only(monkeypatch) -> None:
    smtp = _smtp(monkeypatch)
    card, named = _card()

    said = _send(named, file=INVOICE, to=INBOX)

    assert said == f"Poslané na {INBOX} s prílohou 2612501.pdf — aplikácia si ho stiahne pri najbližšom načítaní."
    assert smtp.opened == [
        (settings.uat_mail_server_name, settings.uat_mail_server_smtp_port, settings.uat_mail_server_timeout_seconds)
    ]
    ((mail, sender, recipients),) = smtp.sent
    assert recipients == [INBOX] and mail["To"] == INBOX
    assert sender == mail["From"] == f"{settings.uat_mail_server_sender}@{settings.uat_mailbox_name}"
    assert mail["Subject"] == "Súbor 2612501.pdf zo skúšobnej sady"
    (attachment,) = list(mail.iter_attachments())
    assert attachment.get_filename() == "2612501.pdf" and attachment.get_content_type() == "application/pdf"
    assert attachment.get_content() == PDF
    assert "2612501.pdf" in mail.get_body(("plain",)).get_content()
    assert card.steps == 1


def test_an_outside_address_still_goes_only_to_the_mail_server(monkeypatch) -> None:
    """The mail server keeps every e-mail and relays none (measured 30.12.2026); the tool never reaches another host."""
    smtp = _smtp(monkeypatch)
    _card_session, named = _card()

    _send(named, file=INVOICE, to="someone.outside@example.com", subject="Faktúra 2612501", text="Spracujte ju.")

    assert [host for host, _port, _timeout in smtp.opened] == [settings.uat_mail_server_name]
    ((mail, _sender, recipients),) = smtp.sent
    assert recipients == ["someone.outside@example.com"]
    assert mail["Subject"] == "Faktúra 2612501"
    assert mail.get_body(("plain",)).get_content().strip() == "Spracujte ju."


def test_a_file_the_card_does_not_name_is_refused_and_nothing_is_sent(monkeypatch) -> None:
    smtp = _smtp(monkeypatch)
    card, named = _card()

    with pytest.raises(ToolError) as said:
        _send(named, file="faktury/ina.pdf", to=INBOX)

    assert str(said.value) == f"Súbor faktury/ina.pdf karta nemenuje; smieš použiť len {INVOICE}."
    assert smtp.opened == [] and card.steps == 0


def test_a_file_missing_in_the_test_set_is_refused(monkeypatch) -> None:
    smtp = _smtp(monkeypatch)
    _card_session, named = _card(read=lambda name: None)

    missing = r"^Súbor faktury/2612501\.pdf v skúšobnej sade overeného commitu verzie nie je\.$"
    with pytest.raises(ToolError, match=missing):
        _send(named, file=INVOICE, to=INBOX)

    assert smtp.opened == []


def test_upload_and_send_mail_take_a_file_by_the_same_rule(monkeypatch) -> None:
    """One resolution of the card's ``Súbor`` — the two tools refuse the same file in the same words."""
    _smtp(monkeypatch)
    _card_session, named = _card()
    refused: list[str] = []

    for tool, args in (("upload", {"selector": "input[type=file]"}), ("send_mail", {"to": INBOX})):
        with pytest.raises(ToolError) as said:
            asyncio.run(named[tool].handler({**args, "file": "ina.pdf"}))
        refused.append(str(said.value))

    assert refused[0] == refused[1]


@pytest.mark.parametrize(
    "to", ["", "faktury", "a@b.sk, c@d.sk", "a@b.sk\r\nBcc: c@d.sk", "Faktúry <a@b.sk>", "a@@b.sk"]
)
def test_an_address_that_is_not_one_mailbox_is_refused(monkeypatch, to) -> None:
    smtp = _smtp(monkeypatch)
    _card_session, named = _card()

    # DEV-1286 — no address is the mailbox a card proved; in an installation no card proved, the tool says where to
    # find it (Director 31.12.2026: „Súhlasím“).
    with pytest.raises(ToolError, match="^(Schránku, ktorú aplikácia v tejto inštalácii sťahuje|Adresa je jedna)"):
        _send(named, file=INVOICE, to=to)

    assert smtp.opened == []


def test_a_server_that_does_not_run_is_said_and_nothing_is_sent(monkeypatch) -> None:
    smtp = _smtp(monkeypatch)
    monkeypatch.setattr(
        uat_mail_server, "_docker", _Docker((1, "Error: No such object"), start=(125, "docker: no space left"))
    )
    _card_session, named = _card()

    with pytest.raises(ToolError) as said:
        _send(named, file=INVOICE, to=INBOX)

    assert str(said.value) == (
        "E-mail neodišiel — Skúšobný poštový server UAT sa nespustil: docker: no space left. Kartu, ktorá ho "
        "potrebuje, zapíš „pre_cloveka“ s týmto dôvodom."
    )
    assert smtp.opened == []


def test_the_tool_starts_the_server_before_it_sends(monkeypatch) -> None:
    smtp = _smtp(monkeypatch)
    docker = _Docker((1, "Error: No such object: uat-mail-server"))
    monkeypatch.setattr(uat_mail_server, "_docker", docker)
    _card_session, named = _card()

    _send(named, file=INVOICE, to=INBOX)

    assert docker.verbs == ["inspect", "rm", "run"] and len(smtp.sent) == 1


def test_a_server_just_started_is_asked_again_until_it_listens(monkeypatch) -> None:
    smtp = _smtp(monkeypatch, refuse=2)
    _card_session, named = _card()

    _send(named, file=INVOICE, to=INBOX)

    assert len(smtp.opened) == 3 and len(smtp.sent) == 1


def test_a_server_that_never_listens_is_said(monkeypatch) -> None:
    _smtp(monkeypatch, refuse=1000)
    monkeypatch.setattr(settings, "uat_mail_server_start_seconds", 0.0)
    _card_session, named = _card()

    with pytest.raises(ToolError, match=r"^Skúšobný poštový server UAT e-mail neprijal \(ConnectionRefusedError\)\.$"):
        _send(named, file=INVOICE, to=INBOX)


def test_a_refused_e_mail_is_said_to_the_agent(monkeypatch) -> None:
    _smtp(monkeypatch, fail=smtplib.SMTPRecipientsRefused({INBOX: (550, b"no")}))
    _card_session, named = _card()

    with pytest.raises(ToolError, match=r"^Skúšobný poštový server UAT e-mail neprijal \(SMTPRecipientsRefused\)\.$"):
        _send(named, file=INVOICE, to=INBOX)


def test_the_live_step_says_what_is_sent_where() -> None:
    sentence = step_words.of("send_mail")

    assert [sentence({"file": INVOICE, "to": INBOX}), sentence({})] == [
        f"posiela e-mailom súbor 2612501.pdf do schránky {INBOX}",
        "posiela e-mail so súborom",
    ]


def test_the_charter_tells_the_agent_when_to_send() -> None:
    charter = runner.CHARTER.read_text(encoding="utf-8")

    assert "`send_mail`" in charter and "obrazovka nastavení pošty aplikácie" in charter


# --- the run and the deploy ------------------------------------------------------------------------------------------


def test_a_run_keeps_the_server_and_says_when_it_does_not_run(project, monkeypatch) -> None:  # noqa: F811
    asked: list[str] = []
    problem = "Skúšobný poštový server UAT sa nespustil."
    monkeypatch.setattr(uat_mail_server, "ensure", lambda: asked.append("ensure") or (False, problem))

    ctx, _given, _run_id = _load(project, monkeypatch)

    assert asked == ["ensure"]
    assert ctx.mail_server_problem == "Skúšobný poštový server UAT sa nespustil."
    brief = runner.mail_text(ctx.mail_addresses, ctx.mailbox_problem, ctx.run_accounts, ctx.mail_server_problem)
    assert brief.splitlines()[-1] == (
        "Poslanie e-mailu aplikácii (nástroj send_mail) pred behom nešlo — Skúšobný poštový server UAT sa nespustil; "
        "nástroj server skúsi spustiť znova."
    )
    prompt = runner.card_prompt(ctx, runner.uat_guide.Section(title="Karta"), 1, 1, "")
    assert brief in prompt.split("\n\n")


def test_a_run_with_the_server_running_says_nothing_of_it(project, monkeypatch) -> None:  # noqa: F811
    ctx, _given, _run_id = _load(project, monkeypatch)

    assert ctx.mail_server_problem == ""
    assert "send_mail" not in runner.mail_text(ctx.mail_addresses, ctx.mailbox_problem, ctx.run_accounts)
    assert runner.mail_text({}, "Schránka nebeží.", ctx.run_accounts, "Server nebeží.").splitlines() == [
        "Pošta: kontá Testera v tomto behu e-mailovú adresu nemajú — Schránka nebeží. Kartu, ktorá chce overiť e-mail, "
        "zapíš „pre_cloveka“ s týmto dôvodom.",
        "Poslanie e-mailu aplikácii (nástroj send_mail) pred behom nešlo — Server nebeží; nástroj server skúsi "
        "spustiť znova.",
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(("ensured", "warned"), [((True, ""), False), ((False, "Server sa nespustil."), True)])
async def test_a_uat_deploy_keeps_the_mail_server_running(db_session, monkeypatch, ensured, warned) -> None:
    from backend.services import deploy as deploy_service
    from tests.test_deploy_service import _make_customer, _make_project, _make_user, _make_version

    user = _make_user(db_session)
    app = _make_project(db_session, user=user, slug=f"nex-inbox-{uuid.uuid4().hex[:6]}")
    _make_version(db_session, app, "2.5.2")
    customer = _make_customer(db_session, app)
    calls: list = []
    monkeypatch.setattr(uat_mailbox, "ensure", lambda: (True, ""))
    monkeypatch.setattr(uat_mail_server, "ensure", lambda: calls.append("ensure") or ensured)

    async def _runner(**_kwargs):
        return deploy_service.RunnerResult(True, "OK", "https://uat-icc-inbox.icc.sk", [])

    event, _url, _bumped = await deploy_service.deploy(
        db_session, customer.id, version_number="2.5.2", environment="uat", actor_id=user.id, deploy_runner=_runner
    )

    assert calls == ["ensure"] and event.status == "ok"
    assert ("Server sa nespustil." in list(event.warnings)) is warned
