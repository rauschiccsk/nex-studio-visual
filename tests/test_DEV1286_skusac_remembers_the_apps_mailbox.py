"""DEV-1286 — Tester UAT remembers the mailbox an app's UAT installation downloads: a card that sent a file there
(``send_mail``) and passed proves it, every later card is told it and ``send_mail`` sends there by itself.

31.12.2026 NEX Inbox 2.5.2 at MÁGERSTAV: the card „Faktúra poslaná e-mailom príde do NEX Inboxu v UAT“ found the mailbox
on the app's mail-settings screen, sent an invoice there and passed; twenty minutes later, in the same run, the card
„Nesediace DIČ a IČ DPH a ich prevzatie“ did not find it, sent its file to an address the app does not download, and
it and the card after it stayed undone. Director on the proposal that Tester remembers the address it once delivered
to in the installation: „Súhlasím“.
"""

from __future__ import annotations

import asyncio
import sys
import textwrap
import types
from datetime import datetime, timezone

import pytest

from backend.core.local_time import local_time
from backend.db.models.skusac import BROKEN, HUMAN, TESTED, SkusacMailbox
from backend.services.poradca import sandbox as poradca_sandbox
from backend.services.poradca.mcp_server import ToolError
from backend.services.poradca.secrets_filter import SecretFilter
from backend.services.skusac import agent, runner, step_words, tools
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_DEV980_skusac_tries_the_cards import _drive, wired  # noqa: F401 — the fixture is used by name
from tests.test_DEV1017_skusac_reads_the_mail_of_uat import _load
from tests.test_DEV1088_skusac_comes_back_to_a_card_put_off import _start, later  # noqa: F401 — used by name
from tests.test_DEV1128_skusac_sends_a_cards_file_by_mail import INBOX, INVOICE, PDF, _card, _send, _smtp
from tests.test_uat_checks import DETAIL, ISDOC

#: The address the card „Nesediace DIČ a IČ DPH a ich prevzatie“ sent to — the administrator's in the test mailbox.
ELSEWHERE = "skusac.mager.051ff453@uat-mailbox.icc.sk"
PROVED = datetime(2026, 12, 31, 1, 16, tzinfo=timezone.utc)
CARD = "Faktúra poslaná e-mailom príde do NEX Inboxu v UAT"


def _known(card: tools.CardSession) -> tools.Mailbox:
    card.mailbox = tools.Mailbox(INBOX, CARD, PROVED)
    return card.mailbox


# --- the tool ------------------------------------------------------------------------------------------------------


def test_without_an_address_the_tool_sends_to_the_mailbox_a_card_proved(monkeypatch) -> None:
    smtp = _smtp(monkeypatch)
    card, named = _card()
    _known(card)

    said = _send(named, file=INVOICE)

    assert [recipients for _mail, _sender, recipients in smtp.sent] == [[INBOX]]
    assert said == (
        f"Poslané na {INBOX} s prílohou 2612501.pdf — aplikácia si ho stiahne pri najbližšom načítaní. Je to schránka "
        f"aplikácie — overila ju karta „{CARD}“ 31.12.2026."
    )
    assert card.mailed_to == INBOX


def test_without_an_address_in_an_installation_no_card_proved_the_tool_says_where_to_find_it(monkeypatch) -> None:
    smtp = _smtp(monkeypatch)
    card, named = _card()

    with pytest.raises(ToolError) as said:
        _send(named, file=INVOICE)

    assert str(said.value) == tools.NO_MAILBOX
    assert "obrazovke nastavení pošty aplikácie" in tools.NO_MAILBOX
    assert smtp.sent == [] and card.mailed_to is None and card.steps == 0


def test_an_address_given_is_used_and_another_than_the_proved_one_is_said(monkeypatch) -> None:
    smtp = _smtp(monkeypatch)
    card, named = _card()
    _known(card)

    same = _send(named, file=INVOICE, to=INBOX)
    other = _send(named, file=INVOICE, to=ELSEWHERE)

    assert [recipients for _mail, _sender, recipients in smtp.sent] == [[INBOX], [ELSEWHERE]]
    sent = "s prílohou 2612501.pdf — aplikácia si ho stiahne pri najbližšom načítaní."
    assert same == f"Poslané na {INBOX} {sent}"
    assert other == (
        f"Poslané na {ELSEWHERE} {sent} Pozor: aplikácia v tejto inštalácii sťahuje schránku {INBOX} (overila ju "
        f"karta „{CARD}“ 31.12.2026); e-mail na {ELSEWHERE} si stiahne, len keď sťahuje aj túto schránku."
    )
    assert card.mailed_to == ELSEWHERE, "the card's last address — remembered only when the card passes"


def test_an_e_mail_the_server_refused_is_not_where_the_card_sent(monkeypatch) -> None:
    import smtplib

    _smtp(monkeypatch, fail=smtplib.SMTPRecipientsRefused({INBOX: (550, b"no")}))
    card, named = _card()

    with pytest.raises(ToolError):
        _send(named, file=INVOICE, to=INBOX)

    assert card.mailed_to is None


def test_the_address_is_optional_for_the_agent_and_the_live_step_says_where() -> None:
    card, named = _card()
    tool = named["send_mail"]

    assert tool.input_schema["required"] == ["file"]
    assert "keď ju kontext v časti Pošta už menuje, nezadávaj ju" in tool.description
    assert step_words.of("send_mail")({"file": INVOICE}) == "posiela e-mailom súbor 2612501.pdf do schránky aplikácie"
    assert step_words.of("send_mail")({"to": INBOX}) == f"posiela e-mail so súborom do schránky {INBOX}"


def test_the_charter_tells_the_agent_to_leave_the_address_out_when_the_context_names_it() -> None:
    charter = " ".join(runner.CHARTER.read_text(encoding="utf-8").split())

    assert (
        "Keď kontext v časti Pošta menuje schránku, ktorú aplikácia v tejto inštalácii sťahuje, adresu nezadávaj — "
        "nástroj pošle tam" in charter
    )


# --- what the run remembers ----------------------------------------------------------------------------------------


def _result(outcome: str) -> tools.CardResult:
    return tools.CardResult(outcome, "Faktúra prišla.", None, None, None)


def _saved(run_id, item: str, result, mailed_to) -> None:
    card = types.SimpleNamespace(steps=2, mailed_to=mailed_to)
    runner._save(run_id, item, result, "Karta nedobehla.", card, 3.0, None, SecretFilter())


def _row(run_id) -> SkusacMailbox:
    with runner.SessionLocal() as db:
        return db.get(SkusacMailbox, db.get(runner.SkusacRun, run_id).customer_id)


@pytest.mark.parametrize("result", [_result(BROKEN), _result(HUMAN), None], ids=["broken", "human", "unfinished"])
def test_a_card_that_did_not_pass_proves_no_mailbox(project, monkeypatch, result) -> None:  # noqa: F811
    _ctx, _given, run_id = _load(project, monkeypatch)

    _saved(run_id, CARD, result, INBOX)

    assert _row(run_id) is None and runner._mailbox(run_id) is None


def test_a_card_that_sent_nothing_proves_no_mailbox(project, monkeypatch) -> None:  # noqa: F811
    _ctx, _given, run_id = _load(project, monkeypatch)

    _saved(run_id, CARD, _result(TESTED), None)

    assert _row(run_id) is None


def test_a_card_that_sent_a_file_and_passed_proves_the_mailbox_and_a_later_one_replaces_it(
    project,  # noqa: F811
    monkeypatch,
) -> None:
    ctx, _given, run_id = _load(project, monkeypatch)

    _saved(run_id, CARD, _result(TESTED), INBOX)

    row = _row(run_id)
    assert (row.address, row.item, row.run_id) == (INBOX, CARD, run_id)
    known = runner._mailbox(run_id)
    assert (known.address, known.item, known.at) == (INBOX, CARD, row.updated_at)
    card = runner._card_session(None, ctx, runner.uat_guide.Section(title=ISDOC), known)
    assert card.mailbox == known and card.mailed_to is None

    _saved(run_id, "Nová schránka", _result(TESTED), ELSEWHERE)

    row = _row(run_id)
    assert (row.address, row.item) == (ELSEWHERE, "Nová schránka")


def test_the_card_is_told_the_mailbox_with_the_card_that_proved_it(project, monkeypatch) -> None:  # noqa: F811
    ctx, _given, _run_id = _load(project, monkeypatch)
    known = tools.Mailbox(INBOX, CARD, PROVED)

    brief = runner.mail_text(ctx.mail_addresses, ctx.mailbox_problem, ctx.run_accounts, "", known)
    told = runner.card_prompt(ctx, runner.uat_guide.Section(title=ISDOC), 2, 2, "", mailbox=known)

    line = (
        f"Schránka, ktorú aplikácia v tejto inštalácii sťahuje: {INBOX} (overila ju karta „{CARD}“ 31.12.2026) — "
        "nástroj send_mail pošle tam, keď adresu nezadáš."
    )
    assert brief.splitlines()[-1] == line and brief in told.split("\n\n")
    assert runner.mail_text({}, "Schránka nebeží.", ctx.run_accounts, "", known).splitlines()[-1] == line
    assert line not in runner.card_prompt(ctx, runner.uat_guide.Section(title=ISDOC), 2, 2, "")


# --- a whole run ---------------------------------------------------------------------------------------------------

AGENT = textwrap.dedent(
    """
    import json, socket, sys
    sock_path, mode = sys.argv[1], sys.argv[2]
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM); s.connect(sock_path)
    f = s.makefile("rwb")
    n = 0
    def call(name, args):
        global n
        n += 1
        f.write((json.dumps({"jsonrpc": "2.0", "id": n, "method": "tools/call",
                             "params": {"name": name, "arguments": args}}) + "\\n").encode()); f.flush()
        return json.loads(f.readline())["result"]
    if mode == "found":
        call("send_mail", {"file": "skuska/01-faktura.xml", "to": "%(inbox)s"})
        call("record_result", {"result": "vyskusane", "said": "Faktúra prišla.", "quote": "Front kontroly"})
    if mode == "told":
        call("send_mail", {"file": "skuska/04-faktura-ine-dic.xml"})
        call("record_result", {"result": "vyskusane", "said": "Údaje prevzaté.", "quote": "Prevziať"})
    if mode == "later":
        call("send_mail", {"file": "skuska/01-faktura.xml", "to": "%(inbox)s"})
        call("come_back", {"at": "00:05", "check": "Faktúra je vo Fronte kontroly.", "so_far": "Poslané."})
    if mode == "finish":
        call("record_result", {"result": "vyskusane", "said": "Faktúra prišla.", "quote": "Front kontroly"})
    if mode == "works":
        call("record_result", {"result": "vyskusane", "said": "Funguje.", "quote": "Výkazy"})
    print(json.dumps({"type": "result", "result": "hotovo", "is_error": False,
                      "usage": {"input_tokens": 10, "output_tokens": 5}}), flush=True)
    """
) % {"inbox": INBOX}


def _agent(monkeypatch, tmp_path, pick) -> list[str]:
    """The fake agent of every card: *pick* chooses what it does from the card's prompt; every prompt is kept."""
    script = tmp_path / "agent_mailbox.py"
    script.write_text(AGENT)
    prompts: list[str] = []

    def run_argv(*, token, network, call):
        prompts.append(call.prompt)
        return [sys.executable, str(script), str(poradca_sandbox.run_dir(token) / agent.SOCKET_NAME), pick(call.prompt)]

    monkeypatch.setattr(agent, "run_argv", run_argv)
    # The cards of this world name no file — the rule of the card's files has its own tests (DEV-1128).
    monkeypatch.setattr(tools.CardSession, "file", lambda self, name: PDF)
    return prompts


def test_the_card_after_the_one_that_found_the_mailbox_sends_there_without_looking(
    wired,  # noqa: F811
    monkeypatch,
    tmp_path,
) -> None:
    smtp = _smtp(monkeypatch)
    prompts = _agent(monkeypatch, tmp_path, lambda prompt: "found" if f"## Karta: {DETAIL}" in prompt else "told")
    run = runner.prepare(wired.db, wired.customer, wired.version, wired.owner)
    assert run.cards == [DETAIL, ISDOC]

    _drive(run.id)

    assert [recipients for _mail, _sender, recipients in smtp.sent] == [[INBOX], [INBOX]]
    row = wired.db.get(SkusacMailbox, wired.customer.id)
    assert (row.address, row.item, row.run_id) == (INBOX, ISDOC, run.id), "the card that proved it last"
    first, second = prompts
    told = f"Schránka, ktorú aplikácia v tejto inštalácii sťahuje: {INBOX} (overila ju karta „{DETAIL}“ "
    assert told not in first and told in second
    assert f"{told}{local_time(row.updated_at).strftime('%d.%m.%Y')})" in second


def test_a_card_put_off_after_it_sent_proves_the_mailbox_when_it_passes_at_the_end(
    later,  # noqa: F811
    monkeypatch,
    tmp_path,
) -> None:
    smtp = _smtp(monkeypatch)

    def pick(prompt: str) -> str:
        if "## Dokončenie odloženej karty" in prompt:
            return "finish"
        return "later" if f"## Karta: {DETAIL}" in prompt else "works"

    _agent(monkeypatch, tmp_path, pick)
    run = _start(later)

    asyncio.run(_drive_async(run.id))

    assert [recipients for _mail, _sender, recipients in smtp.sent] == [[INBOX]]
    row = later.db.get(SkusacMailbox, later.customer.id)
    assert (row.address, row.item) == (INBOX, DETAIL), "the part that sent was put off, the part that passed sent none"


async def _drive_async(run_id) -> None:
    runner._live[run_id] = runner._Live()
    await runner._run(run_id)
