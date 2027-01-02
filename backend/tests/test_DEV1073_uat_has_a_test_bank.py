"""DEV-1073 — UAT has a test bank: an app marks its bank settings ``# @uat-bank: <part>`` beside their ``@customer``
marker; in UAT the cockpit points them at its own bank with BusinessNet Connect's interface, in PROD the customer's
values hold, and the bank answers a payment file with a status file as the bank does.

30.12.2026 six cards of NEX DualBook 0.8.x at MÁGERSTAV stayed „Pre človeka“: UAT had no connection to the bank.
Director on the proposal of a test bank of our own with the same interface, like the mail server of UAT: „súhlasím“.
"""

from __future__ import annotations

import base64
import http.client
import os
import secrets
import socket
import subprocess
import threading
import time
import uuid
from datetime import timedelta
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from backend.config.settings import settings
from backend.db.models.foundation import User
from backend.db.models.projects import Project
from backend.services import claude_agent, env_contract, uat_bank, uat_bank_server
from backend.services import uat_provisioner as P

# --- the marker -------------------------------------------------------------------------------------------------------

#: NEX DualBook's bank settings (its ``.env.example``, 31.12.2026) with the markers its fast fix adds.
MARKED = (
    "SECRET_KEY=change-me\n"
    "# @group: „Napojenie na banku“\n"
    "# @uat-bank: webdav-url\n"
    "# @customer: „Adresa BusinessNet Connect (WebDAV)“\n"
    "BANK_WEBDAV_URL=\n"
    "# @customer: „Používateľ BusinessNet Connect“\n"
    "# @uat-bank: webdav-user\n"
    "BANK_WEBDAV_USER=\n"
    "# @uat-bank: webdav-password\n"
    "# @customer-secret: „Heslo BusinessNet Connect“\n"
    "BANK_WEBDAV_PASSWORD=\n"
    "# @uat-bank: signing-key\n"
    "# @customer-secret: „Podpisový kľúč OpenPGP (Base64)“\n"
    "BANK_PGP_SIGNING_KEY=\n"
    "# @uat-bank: signing-passphrase\n"
    "# @customer-secret: „Heslo podpisového kľúča“\n"
    "BANK_PGP_SIGNING_PASSPHRASE=\n"
    "# @uat-bank: bank-public-key\n"
    "# @customer-secret: „Verejný kľúč banky OpenPGP (Base64)“\n"
    "BANK_PGP_BANK_PUBLIC_KEY=\n"
    "# @customer-secret: „Klientský certifikát (PKCS#12, Base64)“\n"
    "BANK_CLIENT_CERT_P12=\n"
)
PARTS = {
    "BANK_WEBDAV_URL": "webdav-url",
    "BANK_WEBDAV_USER": "webdav-user",
    "BANK_WEBDAV_PASSWORD": "webdav-password",
    "BANK_PGP_SIGNING_KEY": "signing-key",
    "BANK_PGP_SIGNING_PASSPHRASE": "signing-passphrase",
    "BANK_PGP_BANK_PUBLIC_KEY": "bank-public-key",
}
#: What the Manažér entered for the customer — the real bank, which PROD gets.
REAL = {
    "BANK_WEBDAV_URL": "https://businessnet.unicredit.sk/webdav/",
    "BANK_WEBDAV_USER": "magerstav-tech",
    "BANK_WEBDAV_PASSWORD": "skutocne-heslo",
    "BANK_PGP_SIGNING_KEY": "U0tVVE9DTlk=",
    "BANK_PGP_SIGNING_PASSPHRASE": "skutocne-heslo-kluca",
    "BANK_PGP_BANK_PUBLIC_KEY": "QkFOS0E=",
    "BANK_CLIENT_CERT_P12": "Q0VSVA==",
}
#: The keys the test bank gives an installation (stand-ins; the bank itself is tested below).
KEYS = {"bank_public_key": "QkFOSy1VQVQ=", "signing_key": "UE9EUElT", "signing_passphrase": "heslo-uat"}


def test_the_marker_stands_beside_the_customers_marker_and_names_its_part() -> None:
    contract = env_contract.parse(MARKED)

    assert contract.problems == ()
    assert dict(contract.uat_bank) == PARTS
    form = {s.key: s for s in contract.settings}
    assert list(form) == [*PARTS, "BANK_CLIENT_CERT_P12"], "every setting stays the customer's, for PROD"
    assert {k: s.uat_bank for k, s in form.items() if s.uat_bank} == PARTS
    assert form["BANK_CLIENT_CERT_P12"].uat_bank == "" and form["BANK_WEBDAV_URL"].group == "Napojenie na banku"
    assert contract.uat_written("uat") == frozenset(PARTS) and contract.uat_written("prod") == frozenset()


def test_an_unknown_part_two_markers_or_a_marker_above_nothing_is_said() -> None:
    contract = env_contract.parse(
        "# @uat-bank: ftp-url\nA=\n\n# @uat-bank\nB=\n\n# @uat-bank: webdav-url\n# @uat-bank: webdav-user\nC=\n\n"
        "# @uat-bank: webdav-url\n\nD=\n"
    )

    parts = ", ".join(env_contract.UAT_BANK_PARTS)
    assert contract.problems == (
        f"značka @uat-bank na riadku 1 potrebuje jednu z častí {parts}, nie „ftp-url“",
        f"značka @uat-bank na riadku 4 potrebuje jednu z častí {parts}",
        "značky @uat-bank na riadkoch 7 a 8 stoja nad jednou premennou",
        "značka na riadku 11 nestojí nad žiadnou premennou",
    )
    assert contract.uat_bank == (("C", "webdav-url"),)


def test_a_required_bank_setting_stops_a_deploy_into_prod_never_into_uat() -> None:
    contract = env_contract.parse("# @uat-bank: webdav-url\n# @customer required: „Adresa“\nBANK_WEBDAV_URL=\n")

    def blockers(environment: str) -> list[str]:
        return env_contract.deploy_blockers(
            contract, template_keys=["BANK_WEBDAV_URL"], values={}, written=contract.uat_written(environment)
        )

    assert blockers("uat") == []
    assert blockers("prod") == [
        "Zákazníkovi chýbajú povinné nastavenia: Adresa. Doplň ich v riadku zákazníka na stránke UAT či PROD."
    ]


def test_every_part_has_its_value_in_uat(monkeypatch) -> None:
    """A part added to the marker without a value would stop every UAT deploy of an app that uses it."""
    monkeypatch.setattr(uat_bank, "_ask", lambda *args, data=b"": dict(KEYS))
    every = "".join(f"# @uat-bank: {part}\nV_{n}=\n" for n, part in enumerate(env_contract.UAT_BANK_PARTS))

    values = uat_bank.env_values(env_contract.parse(every), "magerstav-nex-dualbook")

    assert set(values) == {f"V_{n}" for n in range(len(env_contract.UAT_BANK_PARTS))}
    assert all(values.values())


def test_the_customer_form_says_the_test_bank_writes_the_setting_in_uat(client, db_session, monkeypatch, tmp_path):
    owner = User(
        username=f"bank_{uuid.uuid4().hex[:8]}",
        email=f"{uuid.uuid4().hex[:8]}@test.local",
        password_hash="x",
        role="ri",
    )
    db_session.add(owner)
    db_session.flush()
    project = Project(
        name="NEX DualBook",
        slug=f"nex-dualbook-{uuid.uuid4().hex[:8]}",
        type="standard",
        auth_mode="token",
        description="downloads statements",
        created_by=owner.id,
    )
    db_session.add(project)
    db_session.flush()
    (tmp_path / project.slug).mkdir()
    (tmp_path / project.slug / ".env.example").write_text(MARKED, encoding="utf-8")
    monkeypatch.setattr(claude_agent, "PROJECTS_ROOT", tmp_path)

    answer = client.get(f"/api/v1/projects/{project.slug}/customer-settings")

    assert answer.status_code == 200, answer.text
    assert {s["key"]: s["uat_bank"] for s in answer.json()["settings"]} == PARTS | {"BANK_CLIENT_CERT_P12": ""}


# --- the deploy -------------------------------------------------------------------------------------------------------

COMPOSE = """
services:
  db:
    image: postgres:16-alpine
    environment:
      POSTGRES_USER: app
      POSTGRES_PASSWORD: x
      POSTGRES_DB: app
  backend:
    build:
      context: .
  frontend:
    build:
      context: ./frontend
"""
UNMARKED = "".join(line + "\n" for line in MARKED.splitlines() if "@uat-bank" not in line)
USER = "magerstav-nex-dualbook"


def _in_uat() -> dict[str, str]:
    """What UAT gets — the cockpit's settings and the bank's keys, never a second copy of their values."""
    return {
        "BANK_WEBDAV_URL": f"http://{settings.uat_bank_name}:{settings.uat_bank_port}/",
        "BANK_WEBDAV_USER": USER,
        "BANK_WEBDAV_PASSWORD": settings.uat_bank_password,
        "BANK_PGP_SIGNING_KEY": KEYS["signing_key"],
        "BANK_PGP_SIGNING_PASSPHRASE": KEYS["signing_passphrase"],
        "BANK_PGP_BANK_PUBLIC_KEY": KEYS["bank_public_key"],
    }


class _Bank:
    """The test bank as the deploy asks it: whether it runs, and the keys of one installation."""

    def __init__(self, monkeypatch, running: tuple[bool, str] = (True, "")) -> None:
        self.asked: list[tuple[str, ...]] = []
        self.ensured = 0
        monkeypatch.setattr(uat_bank, "ensure", self._ensure)
        monkeypatch.setattr(uat_bank, "_ask", self._ask)
        self.running = running

    def _ensure(self) -> tuple[bool, str]:
        self.ensured += 1
        return self.running

    def _ask(self, *args: str, data: bytes = b"") -> dict[str, Any]:
        self.asked.append(args)
        return dict(KEYS)


def _project(tmp_path: Path, monkeypatch, example: str) -> None:
    monkeypatch.setattr(P, "_docker_image_exists", lambda image: True)
    project = tmp_path / "projects" / "nex-dualbook"
    project.mkdir(parents=True, exist_ok=True)
    (project / "docker-compose.yml").write_text(COMPOSE, encoding="utf-8")
    (project / ".env.example").write_text(example, encoding="utf-8")


def _deploy(tmp_path: Path, environment: str = "uat", switched_off: frozenset[str] = frozenset()):
    return P.provision_uat(
        "nex-dualbook",
        "magerstav" if environment == "uat" else "magerstav-prod",
        projects_root=tmp_path / "projects",
        uat_root=tmp_path / "uat",
        prod_root=tmp_path / "customers",
        environment=environment,
        customer_slug="magerstav",
        app="dualbook",
        full_project_slug="nex-dualbook",
        version="0.8.4",
        customer_values=dict(REAL),
        settings_switched_off=switched_off,
    )


def _bank(result) -> dict[str, str]:
    env = P._parse_env_file(result.env_path)
    return {key: env.get(key, "") for key in PARTS}


def test_a_new_uat_installation_gets_the_test_bank_over_the_customers_real_bank(tmp_path, monkeypatch) -> None:
    bank = _Bank(monkeypatch)
    _project(tmp_path, monkeypatch, MARKED)

    result = _deploy(tmp_path)

    assert _bank(result) == _in_uat()
    assert P._parse_env_file(result.env_path)["BANK_CLIENT_CERT_P12"] == REAL["BANK_CLIENT_CERT_P12"], "unmarked"
    assert bank.ensured == 1 and bank.asked == [("keys", USER)], "the bank runs and gives the installation's keys"
    assert not [w for w in result.warnings if "skúšobná banka" in w], "nothing changed in a new installation"


def test_prod_keeps_the_customers_real_bank_and_never_asks_the_test_bank(tmp_path, monkeypatch) -> None:
    bank = _Bank(monkeypatch)
    _project(tmp_path, monkeypatch, MARKED)

    assert _bank(_deploy(tmp_path, "prod")) == {k: REAL[k] for k in PARTS}
    assert _bank(_deploy(tmp_path, "prod")) == {k: REAL[k] for k in PARTS}, "a redeploy of PROD too"
    assert bank.ensured == 0 and bank.asked == []


def test_a_redeploy_points_an_installation_with_the_real_bank_at_the_test_bank_and_says_so(
    tmp_path, monkeypatch
) -> None:
    _Bank(monkeypatch)
    _project(tmp_path, monkeypatch, UNMARKED)
    assert _bank(_deploy(tmp_path)) == {k: REAL[k] for k in PARTS}, "before the fast fix UAT has the real bank"

    _project(tmp_path, monkeypatch, MARKED)
    again = _deploy(tmp_path)

    assert _bank(again) == _in_uat()
    assert P.UAT_BANK_POINTED.format(keys=", ".join(sorted(PARTS))) in again.warnings
    once_more = _deploy(tmp_path)
    assert _bank(once_more) == _in_uat()
    assert not [w for w in once_more.warnings if "skúšobná banka" in w], "said once, on the deploy that changed it"
    assert not [w for w in once_more.warnings if "Nastavenia zákazníka" in w], (
        "the customer's real bank is not said written into UAT, where the test bank's stays"
    )


def test_a_redeploy_writes_the_test_bank_also_where_the_installation_lost_the_line(tmp_path, monkeypatch) -> None:
    _Bank(monkeypatch)
    _project(tmp_path, monkeypatch, MARKED)
    env_path = _deploy(tmp_path).env_path
    kept = [line for line in env_path.read_text(encoding="utf-8").splitlines() if not line.startswith("BANK_WEBDAV")]
    env_path.write_text("\n".join(kept) + "\n", encoding="utf-8")

    assert _bank(_deploy(tmp_path, switched_off=frozenset(PARTS))) == _in_uat()


def test_a_bank_switched_off_for_uat_still_gets_the_test_bank(tmp_path, monkeypatch) -> None:
    _Bank(monkeypatch)
    _project(tmp_path, monkeypatch, MARKED)
    _deploy(tmp_path)

    again = _deploy(tmp_path, switched_off=frozenset(PARTS))

    assert _bank(again) == _in_uat()


def test_without_the_test_bank_no_deploy_into_uat_starts(tmp_path, monkeypatch) -> None:
    _Bank(monkeypatch, running=(False, "Skúšobná banka UAT sa nespustila: no space left."))
    _project(tmp_path, monkeypatch, MARKED)

    with pytest.raises(ValueError) as refused:
        _deploy(tmp_path)

    assert str(refused.value) == P.UAT_BANK_REQUIRED.format(problem="Skúšobná banka UAT sa nespustila: no space left.")
    assert not (tmp_path / "uat" / "magerstav" / "nex-dualbook" / ".env").exists(), "nothing written"


def test_an_app_without_the_marker_never_starts_the_test_bank(tmp_path, monkeypatch) -> None:
    bank = _Bank(monkeypatch)
    _project(tmp_path, monkeypatch, UNMARKED)

    _deploy(tmp_path)

    assert bank.ensured == 0 and bank.asked == []


def test_only_the_key_parts_ask_the_bank_for_keys(monkeypatch) -> None:
    bank = _Bank(monkeypatch)
    contract = env_contract.parse("# @uat-bank: webdav-url\nURL=\n# @uat-bank: webdav-user\nUSER=\n")

    assert uat_bank.installation_values(contract, USER) == {
        "URL": f"http://{settings.uat_bank_name}:{settings.uat_bank_port}/",
        "USER": USER,
    }
    assert bank.asked == [] and bank.ensured == 1


# --- the installation's user ------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "customer,project",
    [("magerstav", "nex-dualbook"), ("MÁGER Stav", "nex_dualbook"), ("a" * 70, "nex-dualbook-" + "b" * 40)],
)
def test_each_installation_signs_in_as_its_own_user_the_bank_takes(customer, project) -> None:
    user = uat_bank.user_for(customer, project)

    assert uat_bank_server.USER.fullmatch(user), user
    assert user == uat_bank.user_for(customer, project), "the same for every deploy"
    assert user != uat_bank.user_for(customer, project + "-2")
    assert user != uat_bank.user_for("icc", project), "another customer, another user"


def test_the_user_is_the_customers_folder_and_the_project() -> None:
    assert uat_bank.user_for("magerstav", "nex-dualbook") == "magerstav-nex-dualbook"
    assert uat_bank.user_for("MAGERSTAV", "nex-dualbook") == "magerstav-nex-dualbook"
    assert uat_bank.user_for("", "nex-dualbook") == "nex-dualbook", "the flat UAT of a project without a customer"


# --- the bank's container ---------------------------------------------------------------------------------------------


def _pairs(argv: list[str]) -> list[tuple[str, str]]:
    return list(zip(argv, argv[1:]))


def test_the_bank_runs_on_the_uat_network_only_fenced_with_its_files_in_a_volume() -> None:
    argv = uat_bank.start_argv()
    pairs = _pairs(argv)

    assert argv[:2] == ["run", "-d"]
    assert ("--network", settings.this_machine.network) in pairs
    assert ("--network-alias", settings.uat_bank_name) in pairs
    assert ("--volume", f"{settings.uat_bank_volume}:{uat_bank.DATA}") in pairs
    assert {"--read-only", "--cap-drop", "--init"} <= set(argv) and ("--cap-drop", "ALL") in pairs
    assert not {"-p", "--publish", "--publish-all", "-P"} & set(argv), "no published port"
    assert not [a for a in argv if "traefik" in a], "no route"
    assert ("--label", f"{uat_bank.LABEL}={uat_bank.spec()}") in pairs
    image_at = argv.index(uat_bank._image())
    assert argv[image_at:] == [uat_bank._image(), "-m", "backend.services.uat_bank_server", "serve"]
    assert ("--entrypoint", "python3") in pairs
    assert ("--env", f"UAT_BANK_TIMEZONE={settings.display_timezone}") in pairs


class _Docker:
    def __init__(self, monkeypatch, inspect: tuple[int, str], run: tuple[int, str] = (0, "id")) -> None:
        self.verbs: list[str] = []
        self.answers = {"inspect": inspect, "rm": (0, ""), "run": run}
        monkeypatch.setattr(uat_bank, "_docker", self)

    def __call__(self, *args: str, timeout: float = 0) -> tuple[int, str]:
        self.verbs.append(args[0])
        return self.answers[args[0]]


def test_a_missing_bank_is_started_and_one_started_otherwise_is_started_again(monkeypatch) -> None:
    docker = _Docker(monkeypatch, (1, "Error: No such object: uat-bank"))
    assert uat_bank.ensure() == (True, "") and docker.verbs == ["inspect", "rm", "run"]

    docker = _Docker(monkeypatch, (0, "old|true"))
    assert uat_bank.ensure() == (True, "") and docker.verbs == ["inspect", "rm", "run"]

    docker = _Docker(monkeypatch, (0, f"{uat_bank.spec()}|false"))
    assert uat_bank.ensure() == (True, "") and docker.verbs == ["inspect", "rm", "run"]


def test_a_bank_running_as_wanted_is_left_alone(monkeypatch) -> None:
    docker = _Docker(monkeypatch, (0, f"{uat_bank.spec()}|true"))

    assert uat_bank.ensure() == (True, "") and docker.verbs == ["inspect"]


def test_a_bank_that_does_not_start_or_docker_that_does_not_answer_is_said(monkeypatch) -> None:
    _Docker(monkeypatch, (1, "Error: No such object: uat-bank"), run=(125, "Error: image not found"))
    assert uat_bank.ensure() == (False, "Skúšobná banka UAT sa nespustila: Error: image not found")

    docker = _Docker(monkeypatch, (1, "Cannot connect to the Docker daemon"))
    assert uat_bank.ensure() == (False, "Skúšobná banka UAT sa nedá overiť: Cannot connect to the Docker daemon")
    assert docker.verbs == ["inspect"]


def test_what_the_bank_refuses_is_said_without_what_it_was_given(monkeypatch) -> None:
    def refused(*args, **kwargs):
        return subprocess.CompletedProcess(args, 1, b"", b"Traceback\nuat-bank: no payment file\n")

    monkeypatch.setattr(uat_bank.subprocess, "run", refused)
    with pytest.raises(uat_bank.BankUnavailable) as said:
        uat_bank.sign(USER)
    assert str(said.value) == "Skúšobná banka UAT odmietla „sign“: no payment file"

    monkeypatch.setattr(uat_bank.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, b"nie json", b""))
    with pytest.raises(uat_bank.BankUnavailable) as said:
        uat_bank.put_statement(USER, "skuska/vypis.xml", b"<Document/>")
    assert str(said.value) == "Skúšobná banka UAT odpovedala nezrozumiteľne."


def test_a_statement_goes_to_the_format_folder_by_its_own_name(monkeypatch) -> None:
    asked: list[tuple] = []

    def ask(*args: str, data: bytes = b"") -> dict:
        asked.append((args, data))
        return {"path": "2026-12-31/camt053v2/031500_vypis.xml"}

    monkeypatch.setattr(uat_bank, "_ask", ask)

    assert uat_bank.put_statement(USER, "skuska/vypis.xml", b"<Document/>") == "2026-12-31/camt053v2/031500_vypis.xml"
    assert asked == [(("put", USER, settings.uat_bank_statement_folder, "vypis.xml"), b"<Document/>")]


# --- the bank itself (with gpg, as in its container) ------------------------------------------------------------------

requires_gpg = pytest.mark.skipif(
    subprocess.run(["gpg", "--version"], capture_output=True).returncode != 0, reason="gpg is in the cockpit's image"
)
PAIN = (
    '<?xml version="1.0" encoding="UTF-8"?><Document xmlns="urn:iso:std:iso:20022:tech:xsd:pain.001.001.03">'
    "<CstmrCdtTrfInitn><GrpHdr><MsgId>UAT-084</MsgId><NbOfTxs>2</NbOfTxs><CtrlSum>307.50</CtrlSum></GrpHdr><PmtInf>"
    '<CdtTrfTxInf><Amt><InstdAmt Ccy="EUR">123.00</InstdAmt></Amt></CdtTrfTxInf>'
    '<CdtTrfTxInf><Amt><InstdAmt Ccy="EUR">184.50</InstdAmt></Amt></CdtTrfTxInf>'
    "</PmtInf></CstmrCdtTrfInitn></Document>"
).encode()


def _agent_runs(home: Path) -> bool:
    """Whether a gpg agent answers for *home* (``--no-autostart``: asking starts none)."""
    asked = subprocess.run(
        ["gpg-connect-agent", "--homedir", str(home), "--no-autostart", "GETINFO pid", "/bye"],
        capture_output=True,
        timeout=30,
    )
    return any(line.startswith(b"D ") for line in asked.stdout.splitlines())


def _stop_agents(root: Path) -> None:
    """Stop the agent of every gpg home under *root* and make sure it is gone. gpg starts its agent as a daemon the
    first time it needs one and nothing stops it: on the runner of CI nine agents of earlier runs were still running
    (DEV-1343). A home is found by its keyring, so a home a new test makes is stopped as well."""
    if not root.is_dir():
        return
    for keyring in root.rglob("pubring.kbx"):
        home = keyring.parent
        subprocess.run(["gpgconf", "--homedir", str(home), "--kill", "all"], capture_output=True, timeout=30)
        gone_by = time.monotonic() + 5
        while _agent_runs(home) and time.monotonic() < gone_by:
            time.sleep(0.1)
        assert not _agent_runs(home), f"the gpg agent of {home} outlived the test"


@pytest.fixture(autouse=True)
def _no_gpg_agent_outlives_the_test(tmp_path):
    yield
    _stop_agents(tmp_path)


@pytest.fixture
def bank(tmp_path, monkeypatch):
    """The bank on its own data folder, with short keys (the length does not change what it does)."""
    data = Path(os.environ.get("XDG_RUNTIME_DIR") or "/tmp") / f"uat-bank-{uuid.uuid4().hex[:8]}"
    monkeypatch.setattr(uat_bank_server, "DATA", data)
    monkeypatch.setattr(uat_bank_server, "KEY_BITS", 2048)
    yield uat_bank_server
    _stop_agents(data)
    subprocess.run(["rm", "-rf", str(data)], check=False)


def _gpg_done(home: Path, *args: str, data: bytes = b"", passphrase: str | None = None) -> bytes:
    """gpg in *home* as NEX DualBook runs it (its ``pgp._run``): a passphrase through a pipe, never on the command line.
    The bank makes passphrases with ``secrets.token_urlsafe`` and one in 64 begins with '-': on the command line gpg
    took it for an option, ended with 2 and the tests failed now and then in CI (DEV-1310). When gpg fails, the
    failure says what gpg said — its words, not the passphrase."""
    done = uat_bank_server._gpg(home, *args, data=data, passphrase=passphrase)
    if done.returncode != 0:  # raised, not asserted: pytest would print the whole result beside the message
        said = done.stderr.decode(errors="replace").strip()
        raise AssertionError(f"gpg {' '.join(args)} ended with {done.returncode}; gpg said:\n{said}")
    return done.stdout


def _app_encrypts(keys: dict[str, str], content: bytes, home: Path, *, sign: bool = True) -> bytes:
    """What NEX DualBook sends (its ``pgp.process``): encrypted for the bank, signed by its signing user."""
    home.mkdir(mode=0o700)

    def gpg(*args: str, data: bytes = b"", passphrase: str | None = None) -> bytes:
        return _gpg_done(home, *args, data=data, passphrase=passphrase)

    gpg("--import", data=base64.b64decode(keys["bank_public_key"]))
    gpg("--import", data=base64.b64decode(keys["signing_key"]), passphrase=keys["signing_passphrase"])
    owners: dict[str, str] = {}  # fingerprint of each primary key -> its user id
    fingerprint = ""
    for line in gpg("--with-colons", "--list-keys").decode().splitlines():
        kind, *_rest = line.split(":")
        if kind == "pub":
            fingerprint = ""
        elif kind == "fpr" and not fingerprint:
            fingerprint = line.split(":")[9]
        elif kind == "uid" and fingerprint not in owners:
            owners[fingerprint] = line.split(":")[9]
    bank_fpr = next(f for f, uid in owners.items() if "banka" in uid)
    signer = next(f for f in owners if f != bank_fpr)
    args = ["--trust-model", "always", "--encrypt", "--recipient", bank_fpr]
    if not sign:
        return gpg(*args, data=content)
    return gpg("--local-user", signer, "--sign", *args, data=content, passphrase=keys["signing_passphrase"])


def _status(bank, user: str) -> list[str]:
    folder = bank.user_dir(user).joinpath(*bank.STATUS)
    newest = max(folder.iterdir(), key=lambda p: p.name)
    return newest.read_text(encoding="utf-8").splitlines()


def test_a_plain_payment_file_is_counted_and_summed_as_a_bank_counts_it(bank) -> None:
    lines = bank.status_text("prikaz.xml", PAIN).splitlines()

    assert lines[0] == "File name : prikaz.xml" and lines[1].startswith("Upload time : ")
    assert lines[2:] == ["Status : 302 (To sign)", "# Orders : 2", "# To sign : 2", "Checksum : 307.50"]
    assert bank.payments(PAIN) == (2, Decimal("307.50"))


def test_the_bank_counts_the_payments_themselves_not_what_the_header_claims(bank) -> None:
    """The app compares the bank's count and sum with its own file — a bank that echoed the header would hide a file
    whose header and payments disagree."""
    claimed = PAIN.replace(
        b"<NbOfTxs>2</NbOfTxs><CtrlSum>307.50</CtrlSum>", b"<NbOfTxs>3</NbOfTxs><CtrlSum>400</CtrlSum>"
    )

    assert bank.status_text("prikaz.xml", claimed).splitlines()[3:] == [
        "# Orders : 2",
        "# To sign : 2",
        "Checksum : 307.50",
    ]


@pytest.mark.parametrize(
    "content,code",
    [
        (b"\x85\x01not a pgp message", "IBX00099 (FILE CANNOT BE DECRYPTED Code[IBX00099])"),
        (b"<Document><CstmrCdtTrfInitn/></Document>", "IBX00040 (INVALID FILE FORMAT Code[IBX00040])"),
        (b"<Document><unclosed>", "IBX00040 (INVALID FILE FORMAT Code[IBX00040])"),
    ],
)
@requires_gpg
def test_a_file_the_bank_cannot_read_gets_an_error_with_its_code(bank, content, code) -> None:
    assert bank.status_text("zly.xml", content).splitlines()[2:] == ["Status : 306 (Error)", f"  {code}"]


@requires_gpg
def test_an_encrypted_signed_file_of_the_app_is_read_with_the_banks_key(bank, tmp_path) -> None:
    keys = bank.keys_for(USER)

    kept = bank.keys_for(USER) == keys  # compared apart: a failed assert would print the keys and the passphrase
    assert kept, "an installation keeps its keys"
    sent = _app_encrypts(keys, PAIN, tmp_path / "app")
    assert not sent.lstrip().startswith(b"<")

    assert bank.status_text("prikaz.xml", sent).splitlines()[2:] == [
        "Status : 302 (To sign)",
        "# Orders : 2",
        "# To sign : 2",
        "Checksum : 307.50",
    ]


@requires_gpg
def test_the_keys_follow_the_banks_rule_rsa_valid_at_most_a_year(bank, tmp_path) -> None:
    keys = bank.keys_for(USER)
    home = tmp_path / "check"
    home.mkdir(mode=0o700)

    for key in (keys["bank_public_key"], keys["signing_key"]):
        listing = _gpg_done(
            home, "--with-colons", "--import-options", "show-only", "--import", data=base64.b64decode(key)
        ).decode()
        primary = next(line.split(":") for line in listing.splitlines() if line.split(":")[0] in ("pub", "sec"))
        assert primary[3] == "1", "RSA"
        assert 0 < int(primary[6]) - int(primary[5]) <= 366 * 86400, "valid at most one year"
    assert oct((bank.DATA / "keys" / f"{USER}.json").stat().st_mode & 0o777) == "0o600"


@requires_gpg
def test_keys_about_to_expire_are_made_anew_and_an_old_file_is_still_read(bank, tmp_path, monkeypatch) -> None:
    old = bank.keys_for(USER)
    sent = _app_encrypts(old, PAIN, tmp_path / "app", sign=False)
    later = bank.now() + timedelta(days=bank.KEY_DAYS - bank.RENEW_DAYS + 1)
    monkeypatch.setattr(bank, "now", lambda: later)

    new = bank.keys_for(USER)

    made_anew = new["bank_public_key"] != old["bank_public_key"] and new["signing_key"] != old["signing_key"]
    assert made_anew, "new keys of the bank and of the signing user"  # apart: a failed assert would print the keys
    assert bank.payments(bank.decrypted(sent)) == (2, Decimal("307.50")), "the old key of the bank stays"


@requires_gpg
def test_a_signing_passphrase_that_begins_with_a_dash_signs_as_any_other(bank, tmp_path, monkeypatch) -> None:
    """31.12.2026–02.01.2027 three runs of CI failed with gpg ending 2 on the import of the signing key. The bank makes
    the passphrase with ``secrets.token_urlsafe`` and one in 64 begins with '-'; on gpg's command line such a passphrase
    is read as an option (``invalid option``, code 2) — through a pipe it is a passphrase like any other (DEV-1310)."""
    monkeypatch.setattr(
        uat_bank_server, "secrets", SimpleNamespace(token_urlsafe=lambda n: "-" + secrets.token_urlsafe(n))
    )
    keys = bank.keys_for(USER)
    begins_with_a_dash = keys["signing_passphrase"].startswith("-")  # apart: a failed assert would print it
    assert begins_with_a_dash

    sent = _app_encrypts(keys, PAIN, tmp_path / "app")

    assert bank.status_text("prikaz.xml", sent).splitlines()[2:] == [
        "Status : 302 (To sign)",
        "# Orders : 2",
        "# To sign : 2",
        "Checksum : 307.50",
    ]


@requires_gpg
def test_a_gpg_that_fails_says_what_gpg_said_and_never_the_passphrase(tmp_path) -> None:
    home = tmp_path / "app"
    home.mkdir(mode=0o700)
    passphrase = "-" + secrets.token_urlsafe(24)

    with pytest.raises(AssertionError) as failed:
        _gpg_done(home, "--no-such-option", passphrase=passphrase)

    said = str(failed.value)
    assert any(line.startswith("gpg: ") and "--no-such-option" in line for line in said.splitlines())
    leaked = passphrase in said  # apart: a failed assert would print it
    assert not leaked, "the failure carries the passphrase"


@requires_gpg
def test_no_gpg_agent_of_a_test_outlives_it(bank, tmp_path) -> None:
    home = tmp_path / "app"
    _app_encrypts(bank.keys_for(USER), PAIN, home, sign=False)
    assert _agent_runs(home), "gpg started its agent"

    _stop_agents(tmp_path)

    assert not _agent_runs(home)


@requires_gpg
def test_a_person_signing_in_the_bank_leaves_nothing_to_sign(bank) -> None:
    folder = bank.user_dir(USER).joinpath(*bank.UPLOAD, "UTF-8")
    folder.mkdir(parents=True)
    (folder / "prikaz.xml").write_bytes(PAIN)

    assert bank.sign(USER) == "prikaz.xml"
    assert _status(bank, USER)[2:] == ["Status : ", "# Orders : 2", "# To sign : 0", "Checksum : 307.50"]


def test_signing_without_a_payment_file_is_refused(bank) -> None:
    with pytest.raises(bank.Unknown):
        bank.sign(USER)


# --- the bank over WebDAV ---------------------------------------------------------------------------------------------


@pytest.fixture
def dav(bank):
    server = ThreadingHTTPServer(("127.0.0.1", 0), bank.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield SimpleNamespace(bank=bank, port=server.server_address[1])
    server.shutdown()


def _call(dav, method: str, path: str, *, user: str | None = USER, body: bytes = b"") -> tuple[int, bytes]:
    connection = http.client.HTTPConnection("127.0.0.1", dav.port, timeout=10)
    headers = {"Depth": "1"}
    if user is not None:
        headers["Authorization"] = "Basic " + base64.b64encode(f"{user}:{settings.uat_bank_password}".encode()).decode()
    connection.request(method, path, body=body or None, headers=headers)
    answer = connection.getresponse()
    return answer.status, answer.read()


def test_a_statement_put_today_is_listed_and_downloaded_under_any_client_number(dav) -> None:
    path = dav.bank.put_statement(USER, "camt053v2", "vypis.xml", b"<Document>vypis</Document>")
    day, folder, name = path.split("/")

    code, listing = _call(dav, "PROPFIND", "/statements/7958/")
    assert code == 207 and f"/statements/7958/{day}/".encode() in listing
    code, listing = _call(dav, "PROPFIND", f"/statements/7958/{day}/{folder}/")
    assert code == 207 and f"/statements/7958/{day}/{folder}/{name}</d:href>".encode() in listing
    assert _call(dav, "GET", f"/statements/123/{day}/{folder}/{name}") == (200, b"<Document>vypis</Document>")
    assert day == dav.bank.local_time(dav.bank.now()).strftime("%Y-%m-%d"), "today on the bank's clock"


def test_a_payment_file_put_gets_its_status_file_at_once(dav) -> None:
    code, _ = _call(dav, "PUT", "/upload/sepa/SEPA_Pain001_(XML)/UTF-8/prikaz.xml", body=PAIN)
    assert code == 201

    code, listing = _call(dav, "PROPFIND", "/upload/status/")
    assert code == 207 and b".%20prikaz.xml.txt</d:href>" in listing
    assert _status(dav.bank, USER)[2:] == [
        "Status : 302 (To sign)",
        "# Orders : 2",
        "# To sign : 2",
        "Checksum : 307.50",
    ]


@pytest.mark.parametrize(
    "path", ["/upload/status/x.txt", "/statements/7958/2026-12-31/camt053v2/x.xml", "/upload/sepa/x.xml"]
)
def test_only_a_payment_file_is_taken(dav, path) -> None:
    assert _call(dav, "PUT", path, body=PAIN)[0] == 403


def test_an_installation_never_sees_anothers_files_and_a_stranger_nothing(dav) -> None:
    path = dav.bank.put_statement(USER, "camt053v2", "vypis.xml", b"<Document/>")

    assert _call(dav, "GET", f"/statements/7958/{path}", user="icc-nex-dualbook")[0] == 404
    assert _call(dav, "PROPFIND", "/statements/7958/", user=None)[0] == 401
    assert _call(dav, "PROPFIND", "/statements/7958/", user="Not A User!")[0] == 401
    assert _call(dav, "GET", "/statements/7958/../../../keys/x.json")[0] == 404
    assert _call(dav, "GET", "/%2e%2e/keys/x.json")[0] == 404
    assert _call(dav, "DELETE", f"/statements/7958/{path}")[0] == 405


# --- the bank's health -----------------------------------------------------------------------------------------------


def test_the_bank_container_answers_its_health_check_for_itself_not_the_images() -> None:
    """31.12.2026, 6.13.0 live: the bank inherited the image's health check — the backend of NEX Studio Visual on its
    port, which does not run in the bank — and stood „unhealthy“."""
    pairs = _pairs(uat_bank.start_argv())

    assert ("--health-cmd", "python3 -m backend.services.uat_bank_server health") in pairs


def test_the_health_command_is_well_while_the_server_answers_and_not_without_it(dav, monkeypatch) -> None:
    monkeypatch.setattr(dav.bank, "PORT", dav.port)
    assert dav.bank.main(["health"]) == 0

    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        monkeypatch.setattr(dav.bank, "PORT", free.getsockname()[1])
    assert dav.bank.main(["health"]) == 1

    # Something else on the port, which lets anybody in, is no bank either.
    class Open(BaseHTTPRequestHandler):
        def do_PROPFIND(self) -> None:
            self.send_response(207)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *args) -> None:
            pass

    stranger = ThreadingHTTPServer(("127.0.0.1", 0), Open)
    threading.Thread(target=stranger.serve_forever, daemon=True).start()
    try:
        monkeypatch.setattr(dav.bank, "PORT", stranger.server_address[1])
        assert dav.bank.main(["health"]) == 1
    finally:
        stranger.shutdown()
