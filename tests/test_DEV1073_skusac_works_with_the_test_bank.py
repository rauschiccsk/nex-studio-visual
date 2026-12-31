"""DEV-1073 — Tester UAT works with the test bank of UAT: it puts a card's statement into the installation's folder of
today (``bank_statement``) and signs its newest payment file as a person does in the bank (``bank_sign``); a run of an
app the deploy pointed at the bank (``@uat-bank``) knows its technical user and tells each card so.

30.12.2026 six cards of NEX DualBook 0.8.x stayed „Pre človeka“: UAT had no connection to the bank. Director on the
proposal of a test bank of UAT that Tester puts the card's statements in: „súhlasím“.
"""

from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from backend.services import env_contract, uat_bank, uat_guide
from backend.services.poradca.mcp_server import ToolError
from backend.services.skusac import accounts, runner, step_words, tools
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_DEV1017_skusac_reads_the_mail_of_uat import _load

STATEMENT = "skuska/vypis_uat_084.xml"
CAMT = b"<Document><BkToCstmrStmt>vypis</BkToCstmrStmt></Document>"
USER = "magerstav-nex-dualbook"
MARKED = "# @uat-bank: webdav-url\n# @customer: „Adresa BusinessNet Connect (WebDAV)“\nBANK_WEBDAV_URL=\n"


class _Browser:
    def hide(self, *values: str) -> None:
        pass


class _Bank:
    """The test bank as Tester asks it."""

    def __init__(self, monkeypatch, refuse: str = "") -> None:
        self.put: list[tuple[str, str, bytes]] = []
        self.signed: list[str] = []
        self.refuse = refuse
        monkeypatch.setattr(uat_bank, "put_statement", self._put)
        monkeypatch.setattr(uat_bank, "sign", self._sign)

    def _put(self, user: str, file_name: str, data: bytes, folder: str = "") -> str:
        if self.refuse:
            raise uat_bank.BankUnavailable(self.refuse)
        self.put.append((user, file_name, data))
        return "2026-12-31/camt053v2/041500123456_vypis_uat_084.xml"

    def _sign(self, user: str) -> str:
        if self.refuse:
            raise uat_bank.BankUnavailable(self.refuse)
        self.signed.append(user)
        return "prikaz.xml"


def _card(bank_user: str = USER, files: tuple[str, ...] = (STATEMENT,)) -> tuple[tools.CardSession, dict[str, Any]]:
    session = tools.CardSession(
        _Browser(),
        [],
        list(files),
        lambda name: CAMT,
        run_accounts=accounts.for_project("nex-dualbook"),
        bank_user=bank_user,
    )
    return session, {t.name: t for t in tools.build_tools(session)}


def _use(named: dict[str, Any], tool: str, **args: Any) -> str:
    return asyncio.run(named[tool].handler(args))


# --- the tools --------------------------------------------------------------------------------------------------------


def test_the_cards_statement_goes_into_the_installations_folder_of_the_test_bank(monkeypatch) -> None:
    bank = _Bank(monkeypatch)
    card, named = _card()

    said = _use(named, "bank_statement", file=STATEMENT)

    assert bank.put == [(USER, STATEMENT, CAMT)]
    assert said == (
        "Výpis vypis_uat_084.xml je v skúšobnej banke UAT (dnešný priečinok, "
        "2026-12-31/camt053v2/041500123456_vypis_uat_084.xml) — aplikácia ho stiahne pri najbližšom sťahovaní z banky."
    )
    assert card.steps == 1


def test_a_person_signing_in_the_bank_is_the_newest_payment_file_signed(monkeypatch) -> None:
    bank = _Bank(monkeypatch)
    card, named = _card()

    said = _use(named, "bank_sign")

    assert bank.signed == [USER] and card.steps == 1
    assert said.startswith("Skúšobná banka UAT podpísala príkaz prikaz.xml — ")


@pytest.mark.parametrize("tool,args", [("bank_statement", {"file": STATEMENT}), ("bank_sign", {})])
def test_an_app_not_pointed_at_the_test_bank_is_told_to_a_person(monkeypatch, tool, args) -> None:
    bank = _Bank(monkeypatch)
    _card_, named = _card(bank_user="")

    with pytest.raises(ToolError) as said:
        _use(named, tool, **args)

    assert str(said.value) == tools.NO_BANK
    assert bank.put == [] and bank.signed == []


def test_only_a_file_the_card_names_goes_into_the_bank(monkeypatch) -> None:
    bank = _Bank(monkeypatch)
    _card_, named = _card()

    with pytest.raises(ToolError) as said:
        _use(named, "bank_statement", file="skuska/iny_vypis.xml")

    assert str(said.value) == f"Súbor skuska/iny_vypis.xml karta nemenuje; smieš použiť len {STATEMENT}."
    assert bank.put == []


@pytest.mark.parametrize("tool,args", [("bank_statement", {"file": STATEMENT}), ("bank_sign", {})])
def test_what_the_bank_refuses_is_said_to_the_agent(monkeypatch, tool, args) -> None:
    _Bank(monkeypatch, refuse="Skúšobná banka UAT odmietla „put“: disk full")
    _card_, named = _card()

    with pytest.raises(ToolError) as said:
        _use(named, tool, **args)

    assert str(said.value).startswith("Skúšobná banka UAT odmietla „put“: disk full")


def test_the_live_step_says_what_happens_in_the_bank() -> None:
    assert [step_words.of("bank_statement")({"file": STATEMENT}), step_words.of("bank_statement")({})] == [
        "vkladá výpis vypis_uat_084.xml do skúšobnej banky UAT",
        "vkladá výpis do skúšobnej banky UAT",
    ]
    assert step_words.of("bank_sign")({}) == "podpisuje v skúšobnej banke UAT posledný odovzdaný príkaz"


def test_the_charter_tells_the_agent_when_to_use_the_bank() -> None:
    charter = runner.CHARTER.read_text(encoding="utf-8")

    assert "`bank_statement`" in charter and "`bank_sign`" in charter and "časť Banka" in charter


def test_the_builder_is_told_the_marker_and_each_of_its_parts() -> None:
    text = (Path(__file__).resolve().parents[1] / "templates" / "ai-agent-charter.md").read_text(encoding="utf-8")

    assert f"# @{env_contract.UAT_BANK}: <časť>" in text
    assert [part for part in env_contract.UAT_BANK_PARTS if f"`{part}`" not in text] == []


# --- the run ----------------------------------------------------------------------------------------------------------


def _repo(tmp_path: Path, example: str | None) -> tuple[Path, str]:
    repo = tmp_path / "app"
    repo.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / "README.md").write_text("app\n")
    if example is not None:
        (repo / ".env.example").write_text(example, encoding="utf-8")
    env = {"GIT_AUTHOR_NAME": "a", "GIT_AUTHOR_EMAIL": "a@t", "GIT_COMMITTER_NAME": "a", "GIT_COMMITTER_EMAIL": "a@t"}
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", "x"], check=True, env={**env, "PATH": "/usr/bin"})
    sha = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    return repo, sha


CUSTOMER = SimpleNamespace(slug="MAGERSTAV", subdomain=None)
PROJECT = SimpleNamespace(slug="nex-dualbook")


def test_the_run_knows_the_installations_user_when_the_verified_commit_marks_the_bank(tmp_path) -> None:
    repo, sha = _repo(tmp_path, MARKED)

    assert runner._bank_user(repo, sha, CUSTOMER, PROJECT) == uat_bank.user_for("magerstav", "nex-dualbook")  # type: ignore[arg-type]


def test_an_app_without_the_marker_or_without_a_commit_has_no_bank(tmp_path) -> None:
    repo, sha = _repo(tmp_path, "BANK_WEBDAV_URL=\n")
    assert runner._bank_user(repo, sha, CUSTOMER, PROJECT) == ""  # type: ignore[arg-type]
    assert runner._bank_user(repo, None, CUSTOMER, PROJECT) == ""  # type: ignore[arg-type]
    bare, bare_sha = _repo(tmp_path / "bare", None)
    assert runner._bank_user(bare, bare_sha, CUSTOMER, PROJECT) == ""  # type: ignore[arg-type]


def test_the_marker_is_read_at_the_verified_commit_not_the_working_tree(tmp_path) -> None:
    repo, sha = _repo(tmp_path, "BANK_WEBDAV_URL=\n")
    (repo / ".env.example").write_text(MARKED, encoding="utf-8")  # a later, unverified change

    assert runner._bank_user(repo, sha, CUSTOMER, PROJECT) == ""  # type: ignore[arg-type]


def test_a_run_gives_each_card_the_bank_and_tells_it_so(project, monkeypatch) -> None:  # noqa: F811
    read: list[tuple] = []
    original = uat_guide.read_at

    def read_at(repo, ref, rel_path):
        read.append((rel_path, ref))
        return MARKED if rel_path == env_contract.CONTRACT_FILE else original(repo, ref, rel_path)

    monkeypatch.setattr(uat_guide, "read_at", read_at)

    ctx, _given, _run_id = _load(project, monkeypatch)

    assert ctx.bank_user == uat_bank.user_for("magerstav", project[1].name)
    assert (env_contract.CONTRACT_FILE, ctx.sha) in read, "the contract of the verified commit"
    section = runner.uat_guide.Section(title=next(iter(ctx.file_readers)))
    card = runner._card_session(None, ctx, section)
    assert card.bank_user == ctx.bank_user
    told = runner.card_prompt(ctx, section, 1, 1, "").split("\n\n")
    assert runner.BANK_TEXT in told


def test_a_run_of_an_app_without_the_bank_says_nothing_of_it(project, monkeypatch) -> None:  # noqa: F811
    ctx, _given, _run_id = _load(project, monkeypatch)

    section = runner.uat_guide.Section(title=next(iter(ctx.file_readers)))
    assert ctx.bank_user == ""
    assert runner._card_session(None, ctx, section).bank_user == ""
    assert "Banka (" not in runner.card_prompt(ctx, section, 1, 1, "")
