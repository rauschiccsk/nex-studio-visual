"""The mail server of UAT (DEV-1128): an app in UAT downloads over IMAP the e-mail Tester UAT sends it, and no e-mail of
UAT reaches a real mailbox.

30.12.2026 17 cards of Tester UAT stayed „Pre človeka“: their preparation sends an e-mail with a file of the test set to
the mailbox the app downloads — NEX Inbox 2.5.x at MÁGERSTAV 13 cards, NEX DualBook 0.8.x 4. Tester could only read the
test mailbox (Mailpit, :mod:`backend.services.uat_mailbox`), which takes SMTP and gives no IMAP, and NEX Inbox reads its
mailbox only over IMAP — in UAT from the real server its settings name. Director 30.12.2026, on the proposal of a test
mail server for UAT that the cockpit points the installations of UAT at: „súhlasím“.

So UAT on this machine has a mail server — GreenMail, pinned in :attr:`Settings.uat_mail_server_image`:

* it takes every e-mail over SMTP and keeps it in its recipient's mailbox, whatever the domain: it relays none, so an
  e-mail to an outside address stays here too (measured live 30.12.2026);
* it gives every mailbox over IMAP, plain, to any user with any password — a mailbox is made at its first sign-in or at
  its first e-mail;
* it is on the UAT Traefik's network under its name (:attr:`Settings.uat_mail_server_name`) and nowhere else: no route,
  no name in DNS, no published port — only the apps' backends and NEX Studio Visual reach it;
* an app marks the settings of its mail servers in its ``.env.example`` with ``# @uat-mail: <part>``, and the cockpit
  points them in UAT here for IMAP and at the test mailbox for SMTP (:func:`env_values`);
* Tester's tool ``send_mail`` sends a card's file here (:func:`send`) — to no other host.

NEX Studio Visual keeps it (:func:`ensure`) where it keeps the test mailbox — before every Tester run and after every
UAT deploy — and before every e-mail Tester sends.
"""

from __future__ import annotations

import hashlib
import json
import mimetypes
import smtplib
import time
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import PurePosixPath

from backend.config.settings import settings
from backend.services import env_contract
from backend.services.uat_mailbox import last_line, run_docker

#: The label of the server's container, its value the fingerprint of how it was started (:func:`spec`).
LABEL = "nex-studio-visual.uat-mail-server"
#: The first start pulls the image.
_DOCKER_TIMEOUT = 180.0
#: GreenMail's own settings as measured live 30.12.2026: SMTP and IMAP of its test setup — the ports
#: :attr:`Settings.uat_mail_server_smtp_port` and :attr:`Settings.uat_mail_server_imap_port` — on every address of the
#: container, every sign-in accepted, no log of each e-mail.
GREENMAIL_OPTS = (
    "-Dgreenmail.setup.test.smtp -Dgreenmail.setup.test.imap -Dgreenmail.hostname=0.0.0.0 "
    "-Dgreenmail.auth.disabled -Dgreenmail.verbose=false"
)
#: The attachment of a file whose kind its name does not tell.
_ANY_KIND = "application/octet-stream"


class MailServerUnavailable(RuntimeError):
    """The mail server did not take the e-mail — said to the agent as it is."""


def _start_args() -> list[str]:
    name = settings.uat_mail_server_name
    return [
        "--name", name,
        "--restart", "unless-stopped",
        "--network", settings.this_machine.network,
        "--network-alias", name,
        "--read-only",
        "--tmpfs", f"/tmp:size={settings.uat_mail_server_tmp_mb}m",
        "--security-opt", "no-new-privileges",
        "--memory", settings.uat_mail_server_memory,
        "--pids-limit", str(settings.uat_mail_server_pids),
        "--env", f"GREENMAIL_OPTS={GREENMAIL_OPTS}",
        settings.uat_mail_server_image,
    ]  # fmt: skip


def spec() -> str:
    """The fingerprint of how this version starts the server — a container started otherwise is started again."""
    return hashlib.sha256(json.dumps(_start_args()).encode("utf-8")).hexdigest()[:16]


def start_argv() -> list[str]:
    """``docker run`` of the server, its fingerprint on it."""
    args = _start_args()
    image_at = args.index(settings.uat_mail_server_image)
    return ["run", "-d", *args[:image_at], "--label", f"{LABEL}={spec()}", *args[image_at:]]


def _docker(*args: str, timeout: float = _DOCKER_TIMEOUT) -> tuple[int, str]:
    """:func:`backend.services.uat_mailbox.run_docker` — a seam for the tests."""
    return run_docker(*args, timeout=timeout)


def ensure() -> tuple[bool, str]:
    """``(the server runs, problem)`` — started when it does not run as this version starts it; ``problem`` says why it
    does not run, empty when it does."""
    name = settings.uat_mail_server_name
    code, out = _docker("inspect", "-f", '{{index .Config.Labels "' + LABEL + '"}}|{{.State.Running}}', name)
    have, running = (out.split("|") + ["", ""])[:2] if code == 0 else ("", "")
    if code != 0 and "no such" not in out.lower():
        return False, f"Skúšobný poštový server UAT sa nedá overiť: {last_line(out)}"
    if have == spec() and running.strip() == "true":
        return True, ""
    _docker("rm", "-f", name)
    code, out = _docker(*start_argv())
    if code != 0:
        return False, f"Skúšobný poštový server UAT sa nespustil: {last_line(out)}"
    return True, ""


# --- an app in UAT ---------------------------------------------------------------------------------------------------


def env_values(contract: env_contract.Contract) -> dict[str, str]:
    """What the cockpit writes in UAT into each variable the app marks ``# @uat-mail: <part>``: IMAP to this server,
    plain; SMTP to the test mailbox with STARTTLS — its certificate every app trusts (:mod:`uat_mailbox`). A switch is
    ``true`` / ``false``."""
    values = {
        env_contract.IMAP_HOST: settings.uat_mail_server_name,
        env_contract.IMAP_PORT: str(settings.uat_mail_server_imap_port),
        env_contract.IMAP_SSL: "false",
        env_contract.SMTP_HOST: settings.uat_mailbox_name,
        env_contract.SMTP_PORT: str(settings.uat_mailbox_smtp_port),
        env_contract.SMTP_TLS: "true",
    }
    return {key: values[part] for key, part in contract.uat_mail}


# --- Tester sends ----------------------------------------------------------------------------------------------------


def sender() -> str:
    """Who the e-mail Tester sends is from — an address of the test mailbox, so an app's answer to it stays in UAT."""
    return f"{settings.uat_mail_server_sender}@{settings.uat_mailbox_name}"


def message(to: str, file_name: str, data: bytes, subject: str, text: str) -> EmailMessage:
    """One e-mail to *to* with one attachment — the file under the last part of the name the card gives it."""
    mail = EmailMessage()
    mail["From"] = sender()
    mail["To"] = to
    mail["Subject"] = subject
    mail["Date"] = formatdate(localtime=True)
    mail["Message-ID"] = make_msgid(domain=settings.uat_mailbox_name)
    mail.set_content(text)
    maintype, subtype = (mimetypes.guess_type(file_name)[0] or _ANY_KIND).split("/", 1)
    mail.add_attachment(data, maintype=maintype, subtype=subtype, filename=PurePosixPath(file_name).name)
    return mail


def _connect() -> smtplib.SMTP:
    """The SMTP of this server — never another host. A server just started listens after a few seconds."""
    deadline = time.monotonic() + settings.uat_mail_server_start_seconds
    while True:
        try:
            return smtplib.SMTP(
                settings.uat_mail_server_name,
                settings.uat_mail_server_smtp_port,
                timeout=settings.uat_mail_server_timeout_seconds,
            )
        except ConnectionRefusedError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(settings.uat_mail_server_retry_seconds)


def send(to: str, file_name: str, data: bytes, subject: str, text: str) -> None:
    """Sends :func:`message` to *to* through this server; :class:`MailServerUnavailable` when it does not take it."""
    try:
        with _connect() as smtp:
            smtp.send_message(message(to, file_name, data, subject, text), from_addr=sender(), to_addrs=[to])
    except OSError as exc:  # an answer of the server it refuses with (smtplib.SMTPException) is one too
        raise MailServerUnavailable(f"Skúšobný poštový server UAT e-mail neprijal ({type(exc).__name__}).") from exc
