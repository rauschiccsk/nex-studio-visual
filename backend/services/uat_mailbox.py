"""The test mailbox of UAT (DEV-1017): every e-mail an app in UAT sends is kept there and can be read, none goes on.

29.12.2026 Tester UAT tried NEX Finance at MÁGERSTAV and marked the card „Sprievodca a skúšobný e-mail“ „Nefunguje“,
though the app worked: Tester's accounts had no e-mail address, and with one there would have been nowhere to see
whether the e-mail came — UAT had no mail server at all. Director: „…môj cieľ aby náš teszter v UAT-e všetko vedel
otesztovať.“

So UAT on this machine has one mailbox — Mailpit, pinned in :attr:`Settings.uat_mailbox_image`:

* it takes every e-mail over SMTP, with any sign-in or none, and offers STARTTLS with a certificate of its own name that
  every app trusts without a setting of its own (NEX Finance sends only encrypted, the certificate verified);
* it passes nothing on — it is started without a relay — so nothing sent in UAT reaches a real person;
* it is on the UAT Traefik's network under its name (:attr:`Settings.uat_mailbox_name`): an app's backend reaches it by
  that name, and people open its page at the same name, over Tailscale only like every app (DEV-658);
* Tester's accounts get addresses in it, one per account, customer and run (:func:`address`), and the tool ``mail``
  reads what came to them (:func:`read`).

NEX Studio Visual keeps it (:func:`ensure`) before every Tester run and after every UAT deploy: it starts it when it
does not run as this version wants it, and restarts it when certbot has renewed its certificate since it started —
Mailpit reads the certificate once. The certificate is certbot's on this machine, renewed by certbot; only the two
folders of this one name are mounted, read-only.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional
from uuid import UUID

import httpx

from backend.config.settings import settings

#: The label of the mailbox's container, its value the fingerprint of how it was started (:func:`spec`).
LABEL = "nex-studio-visual.uat-mailbox"
VOLUME = "uat-mailbox-data"
#: The first start pulls the image.
_DOCKER_TIMEOUT = 180.0
#: Who the mailbox's record in DNS belongs to, as its comment says.
OWNER = "skúšobná schránka pošty UAT"
#: A link in an e-mail: in its HTML, and in its text.
_HREF = re.compile(r"""href\s*=\s*["'](https?://[^"']+)["']""", re.IGNORECASE)
_URL = re.compile(r"""https?://[^\s<>"')\]]+""")
_LINKS_KEPT = 20
_BLOCKS = re.compile(r"<(script|style)\b[^>]*>.*?</\1\s*>", re.IGNORECASE | re.DOTALL)
_BREAKS = re.compile(r"<br\s*/?>|</(p|div|tr|li|h[1-6])\s*>", re.IGNORECASE)
_TAGS = re.compile(r"<[^>]+>")


class MailboxUnavailable(RuntimeError):
    """The mailbox could not be read — said to the agent as it is."""


@dataclass(frozen=True)
class Attachment:
    name: str
    kind: str
    size: int


@dataclass(frozen=True)
class Mail:
    """One e-mail as the agent reads it."""

    at: str
    sender: str
    to: list[str]
    cc: list[str]
    subject: str
    text: str
    links: list[str] = field(default_factory=list)
    attachments: list[Attachment] = field(default_factory=list)


def address(username: str, customer: str, run: UUID) -> str:
    """The e-mail address of Tester's account ``username`` in the run ``run`` at the customer ``customer`` (its folder
    in UAT) — a run's e-mail never mixes with another run's, at this customer or another."""
    return f"{username}.{customer}.{run.hex[:8]}@{settings.uat_mailbox_name}"


def server_said() -> str:
    """How an app is pointed at the mailbox, as a card that sets the app's mail server needs it."""
    return (
        f"server {settings.uat_mailbox_name}, port {settings.uat_mailbox_smtp_port}, zabezpečenie STARTTLS, "
        "prihlasovacie meno a heslo ľubovoľné alebo žiadne"
    )


def certificate_dirs() -> tuple[str, str]:
    """The mailbox's certificate as certbot keeps it: the folder of its current files, which are links into the folder
    of all its files."""
    root = settings.uat_mailbox_certificates.rstrip("/")
    return f"{root}/live/{settings.uat_mailbox_name}", f"{root}/archive/{settings.uat_mailbox_name}"


def _start_args() -> list[str]:
    live, archive = certificate_dirs()
    machine = settings.this_machine
    router = settings.uat_mailbox_container
    labels = {
        "traefik.enable": "true",
        "traefik.docker.network": machine.network,
        f"traefik.http.routers.{router}.rule": f"Host(`{settings.uat_mailbox_name}`)",
        f"traefik.http.routers.{router}.entrypoints": machine.entrypoint,
        f"traefik.http.services.{router}.loadbalancer.server.port": str(settings.uat_mailbox_web_port),
    }
    args = [
        "--name", settings.uat_mailbox_container,
        "--restart", "unless-stopped",
        "--network", machine.network,
        "--network-alias", settings.uat_mailbox_name,
        "--read-only",
        "--tmpfs", "/tmp:size=64m",
        "--security-opt", "no-new-privileges",
        "--memory", settings.uat_mailbox_memory,
        "--pids-limit", "256",
        "--mount", f"type=bind,source={live},target={live},readonly",
        "--mount", f"type=bind,source={archive},target={archive},readonly",
        "--mount", f"type=volume,source={VOLUME},target=/data",
    ]  # fmt: skip
    for key, value in labels.items():
        args += ["--label", f"{key}={value}"]
    return [
        *args,
        settings.uat_mailbox_image,
        "--smtp", f"[::]:{settings.uat_mailbox_smtp_port}",
        "--listen", f"[::]:{settings.uat_mailbox_web_port}",
        # Its page and interface answer only by its own names — a page elsewhere cannot reach them by DNS rebinding.
        "--allowed-hosts", f"{settings.uat_mailbox_name},{settings.uat_mailbox_container}",
        "--database", "/data/mailpit.db",
        "--max", str(settings.uat_mailbox_max_messages),
        "--max-age", f"{settings.uat_mailbox_keep_days}d",
        "--smtp-auth-accept-any",
        "--smtp-auth-allow-insecure",
        "--smtp-tls-cert", f"{live}/fullchain.pem",
        "--smtp-tls-key", f"{live}/privkey.pem",
        "--disable-version-check",
        "--label", "UAT",
    ]  # fmt: skip


def spec() -> str:
    """The fingerprint of how this version starts the mailbox — a container started otherwise is started again."""
    return hashlib.sha256(json.dumps(_start_args()).encode("utf-8")).hexdigest()[:16]


def start_argv() -> list[str]:
    """``docker run`` of the mailbox, its fingerprint on it."""
    args = _start_args()
    image_at = args.index(settings.uat_mailbox_image)
    return ["run", "-d", *args[:image_at], "--label", f"{LABEL}={spec()}", *args[image_at:]]


def run_docker(*args: str, timeout: float = _DOCKER_TIMEOUT) -> tuple[int, str]:
    """``docker <args>`` — its exit code and what it said. DEV-1128: the mail server of UAT runs Docker the same way
    (:mod:`backend.services.uat_mail_server`)."""
    try:
        done = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, f"Docker neodpovedal: {type(exc).__name__}"
    return done.returncode, (done.stdout if done.returncode == 0 else done.stderr or done.stdout).strip()


def _docker(*args: str, timeout: float = _DOCKER_TIMEOUT) -> tuple[int, str]:
    """:func:`run_docker` — a seam for the tests."""
    return run_docker(*args, timeout=timeout)


def _name() -> tuple[bool, str]:
    """The mailbox's name leads to this machine in DNS — for its page; a seam for the tests."""
    from backend.services import installation_names

    return installation_names.ensure_names([settings.uat_mailbox_name], None, OWNER)


def _started_at(text: str) -> Optional[float]:
    """Docker's time of a start (nanoseconds, ``Z``) as seconds since the epoch."""
    match = re.fullmatch(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d+))?Z", text.strip())
    if match is None:
        return None
    whole = datetime.fromisoformat(match.group(1)).replace(tzinfo=timezone.utc).timestamp()
    return whole + float(f"0.{match.group(2) or 0}")


def last_line(text: str) -> str:
    """The last line of what Docker said, as a sentence ends with it."""
    return (text.strip().splitlines() or ["bez výpisu"])[-1][:300]


def _start() -> tuple[bool, str]:
    container = settings.uat_mailbox_container
    _docker("rm", "-f", container)
    code, out = _docker(*start_argv())
    if code != 0:
        return False, f"Skúšobná schránka pošty UAT sa nespustila: {last_line(out)}"
    return True, ""


def _renewed_since(started: str) -> bool:
    """Certbot renewed the certificate after the mailbox started — it still offers the old one."""
    since = _started_at(started)
    live, _archive = certificate_dirs()
    code, out = _docker("exec", settings.uat_mailbox_container, "stat", "-L", "-c", "%Y", f"{live}/fullchain.pem")
    if since is None or code != 0 or not out.strip().isdigit():
        return False
    return int(out.strip()) > since


def ensure() -> tuple[bool, str]:
    """``(the mailbox takes e-mail, problem)`` — started when it does not run as this version starts it, restarted when
    its certificate was renewed since. ``problem`` says why it does not run, or — while it runs — why its page for
    people does not open; empty when all is well."""
    container = settings.uat_mailbox_container
    code, out = _docker(
        "inspect", "-f", '{{index .Config.Labels "' + LABEL + '"}}|{{.State.Running}}|{{.State.StartedAt}}', container
    )
    have, running, started = (out.split("|") + ["", "", ""])[:3] if code == 0 else ("", "", "")
    if code != 0 and "no such" not in out.lower():
        return False, f"Skúšobná schránka pošty UAT sa nedá overiť: {last_line(out)}"
    if have != spec() or running.strip() != "true":
        ready, problem = _start()
        if not ready:
            return False, problem
    elif _renewed_since(started):
        code, out = _docker("restart", container)
        if code != 0:
            return False, f"Skúšobná schránka pošty UAT sa po obnove certifikátu nereštartovala: {last_line(out)}"
    named, said = _name()
    if not named:
        # The sentences of the names are written for a deploy; the mailbox takes e-mail whatever its page does.
        reason = said.split(" — nasadenie nezačalo")[0]
        return True, f"Stránka skúšobnej schránky pošty {settings.uat_mailbox_name} sa ľuďom neotvorí: {reason}."
    return True, ""


# --- reading ---------------------------------------------------------------------------------------------------------


def _who(person: Optional[dict[str, Any]]) -> str:
    if not person:
        return ""
    name, mail = str(person.get("Name") or "").strip(), str(person.get("Address") or "").strip()
    return f"{name} <{mail}>" if name else mail


def html_text(markup: str) -> str:
    """The text a person reads in an e-mail sent as HTML only."""
    text = _TAGS.sub("", _BREAKS.sub("\n", _BLOCKS.sub("", markup)))
    lines = (" ".join(line.split()) for line in html.unescape(text).splitlines())
    return "\n".join(line for line in lines if line)


def links(text: str, markup: str) -> list[str]:
    """Every address an e-mail leads to — a link to confirm or reset is how a card goes on from the e-mail."""
    found = [html.unescape(url) for url in _HREF.findall(markup or "")] + _URL.findall(text or "")
    return list(dict.fromkeys(found))[:_LINKS_KEPT]


def mail_of(message: dict[str, Any]) -> Mail:
    """A message as Mailpit gives it (``/api/v1/message/<id>``)."""
    markup = str(message.get("HTML") or "")
    text = str(message.get("Text") or "").strip() or html_text(markup)
    limit = settings.skusac_mail_text_chars
    return Mail(
        at=str(message.get("Date") or message.get("Created") or ""),
        sender=_who(message.get("From")),
        to=[_who(p) for p in message.get("To") or []],
        cc=[_who(p) for p in message.get("Cc") or []],
        subject=str(message.get("Subject") or ""),
        text=text if len(text) <= limit else text[:limit] + " …",
        links=links(text, markup),
        attachments=[
            Attachment(str(a.get("FileName") or ""), str(a.get("ContentType") or ""), int(a.get("Size") or 0))
            for a in message.get("Attachments") or []
        ],
    )


def _client() -> httpx.AsyncClient:
    """The mailbox's interface, by its container's name on the UAT Traefik's network; a seam for the tests."""
    return httpx.AsyncClient(
        base_url=f"http://{settings.uat_mailbox_container}:{settings.uat_mailbox_web_port}",
        timeout=settings.uat_mailbox_timeout_seconds,
    )


async def read(addresses: Sequence[str]) -> list[Mail]:
    """The newest e-mails addressed to any of ``addresses`` — in To, Cc or Bcc —, newest first, at most
    :attr:`Settings.skusac_mail_count`."""
    try:
        async with _client() as client:
            found: dict[str, dict[str, Any]] = {}
            for wanted in addresses:
                answer = await client.get(
                    "/api/v1/search", params={"query": f'addressed:"{wanted}"', "limit": settings.skusac_mail_count}
                )
                answer.raise_for_status()
                for summary in answer.json().get("messages") or []:
                    found[str(summary["ID"])] = summary
            newest = sorted(found.values(), key=lambda m: str(m.get("Created") or ""), reverse=True)
            mails = []
            for summary in newest[: settings.skusac_mail_count]:
                answer = await client.get(f"/api/v1/message/{summary['ID']}")
                answer.raise_for_status()
                mails.append(mail_of(answer.json()))
            return mails
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        raise MailboxUnavailable(f"Skúšobná schránka pošty UAT neodpovedá ({type(exc).__name__}).") from exc
