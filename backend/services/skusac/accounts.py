"""Tester UAT's own accounts in a customer's UAT (DEV-979) — it signs in as itself, never as a person.

Every app NEX Studio Visual builds keeps its people in the template's table (``nex_app_kit.User``, ``kit_users``) and
hashes passwords the template's way; NEX Manager adds who may open which app (``module_grants``). So the accounts are
made by the app's OWN code: a short program runs in the installation's backend container (``docker exec -i``, as the
check of NEX Knowledge does, DEV-410), imports the app's kit and creates or refreshes the two accounts of the run —

* ``skusac-<project>`` — an administrator: many cards are on the screens of one;
* ``skusac-<project>-pouzivatel`` — a person without an administrator's rights, for the cards that need one or a
  colleague;

active, not locked, no password change due. In NEX Manager both get every app of the customer, so an app that opens
from it opens for Tester too. DEV-1126 — each project tried has its own two accounts (:func:`for_project`): until
30.12.2026 every run had the same two, and a run's fresh passwords at its start locked out a run of another app of the
customer going in the same NEX Manager (29.12.2026 at MÁGERSTAV, DEV-1063). A password is made for one run and kept
nowhere: it goes to the program over stdin, to the browser over its stdin, and never into an answer the agent or a
person reads (:func:`scrubbed`). Between runs nobody knows it. UAT only — a folder outside ``/opt/uat`` is refused
before anything runs.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import re
import secrets
import subprocess
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import yaml
from sqlalchemy.orm import Session

from backend.config.settings import settings
from backend.db.models.customers import Customer
from backend.db.models.projects import Project
from backend.services import launch_pairing, project_surfaces, uat_provisioner

#: How long the program in the app may take — hashing two passwords and a few rows.
_PROGRAM_SECONDS = 60


#: The roles of Tester's two accounts in the app — and the words the agent names them by (``sign_in``, ``window``).
ADMIN_ROLE = "admin"
USER_ROLE = "user"
#: DEV-1126 — every username of Tester starts so, the project tried follows; the person's ends with the suffix.
USERNAME_PREFIX = "skusac"
PERSON_SUFFIX = "pouzivatel"
#: The template's rule for a username (nex-app-kit ``routes.USERNAME``): letters, digits and ``._@-``, at most 50.
USERNAME_LONGEST = 50
_NOT_IN_A_USERNAME = re.compile(r"[^A-Za-z0-9._@-]+")
#: How much of a project's fingerprint a username too long for the rule keeps — its project stays told apart.
_FINGERPRINT = 6


@dataclass(frozen=True)
class Account:
    username: str
    role: str
    first_name: str
    last_name: str
    #: DEV-1126 — the account's part of its e-mail address in a run (:func:`uat_mailbox.address`): its role's short
    #: name — the address carries the run itself, so the mail of two runs never mixes.
    mail_name: str


@dataclass(frozen=True)
class Accounts:
    """DEV-1126 — Tester's two accounts of a run: the administrator and the person, of the project the run tries."""

    admin: Account
    person: Account

    def __iter__(self) -> Iterator[Account]:
        return iter((self.admin, self.person))

    @property
    def usernames(self) -> list[str]:
        return [account.username for account in self]

    def username(self, role: str) -> str:
        """The username of the account with *role* (:data:`ADMIN_ROLE`, :data:`USER_ROLE`)."""
        return next(account.username for account in self if account.role == role)

    def role_of(self, username: str) -> Optional[str]:
        """The role of *username* when it is one of these accounts; ``None`` for anybody else."""
        return next((account.role for account in self if account.username == username), None)


def for_project(project_slug: str) -> Accounts:
    """DEV-1126 — Tester's accounts for a run of the project *project_slug*: ``skusac-<project>`` and
    ``skusac-<project>-pouzivatel``. The Director 30.12.2026: „Čo treba spraviť aby bolo možné paralelne testovať rôzne
    aplikácie pre tú istú firmu?“ — two runs going at one customer try two different projects (:func:`runner.plan`),
    so they never set each other's passwords; and a project keeps its two accounts from run to run, so they do not pile
    up in the customer's NEX Manager. The name keeps to the template's rule for a username; a project whose name would
    not fit is shortened and keeps a fingerprint of its whole name."""
    part = _NOT_IN_A_USERNAME.sub("-", project_slug).strip("-.") or "projekt"
    room = USERNAME_LONGEST - len(f"{USERNAME_PREFIX}--{PERSON_SUFFIX}")
    if len(part) > room:
        fingerprint = hashlib.sha256(project_slug.encode("utf-8")).hexdigest()[:_FINGERPRINT]
        part = f"{part[: room - _FINGERPRINT - 1].rstrip('-.')}-{fingerprint}"
    admin = f"{USERNAME_PREFIX}-{part}"
    return Accounts(
        Account(admin, ADMIN_ROLE, "Tester", "UAT — správca", USERNAME_PREFIX),
        Account(
            f"{admin}-{PERSON_SUFFIX}", USER_ROLE, "Tester", "UAT — používateľ", f"{USERNAME_PREFIX}-{PERSON_SUFFIX}"
        ),
    )


#: The login form of the template (nex-app-kit) — measured on NEX Manager of MÁGERSTAV 28.12.2026.
USERNAME_FIELD = "input[autocomplete='username']"
PASSWORD_FIELD = "input[type='password']"
SUBMIT = "button[type='submit']"

#: Runs inside the app's backend: the app's own kit, model and hashing. Reads what to do on stdin, prints one JSON line.
PROGRAM = r"""
import json, sys
from sqlalchemy import select
from app.kit import kit
from nex_app_kit import User
from nex_app_kit.passwords import hash_password, verify_password

wanted = json.load(sys.stdin)
names, granted = [], 0
# DEV-1299 — an account in the installation's language: none of its own (a template without languages has no column).
speaks = hasattr(User, "language")
with kit._session_factory() as db:
    now = kit.clock()
    for account in wanted["accounts"]:
        user = db.scalars(select(User).where(User.username == account["username"])).first()
        if wanted.get("language_only"):
            # After a card: only its language goes back — its password and the rest stay as the card left them.
            if user is not None:
                if speaks:
                    user.language = None
                names.append(account["username"])
            continue
        if user is None:
            user = User(username=account["username"], created_at=now, failed_logins=0, source="local",
                        role=account["role"], is_active=True, must_change_password=False)
            db.add(user)
        if not verify_password(account["password"], user.password_hash):
            user.password_hash = hash_password(account["password"], kit.bcrypt_rounds)
        user.role = account["role"]
        user.first_name, user.last_name = account["first_name"], account["last_name"]
        user.is_active, user.must_change_password, user.source = True, False, "local"
        user.failed_logins, user.locked_until, user.updated_at = 0, None, now
        if "email" in account:
            user.email = account["email"]
        if speaks:
            user.language = None
        names.append(account["username"])
    db.flush()
    if wanted["grant_modules"]:
        from app.db.models.grant import ModuleGrant
        from app.db.models.module import Module
        ids = list(db.scalars(select(User.id).where(User.username.in_(names))))
        have = {(g.user_id, g.module_id) for g in db.scalars(select(ModuleGrant).where(ModuleGrant.user_id.in_(ids)))}
        for module_id in db.scalars(select(Module.id)):
            for user_id in ids:
                if (user_id, module_id) not in have:
                    db.add(ModuleGrant(user_id=user_id, module_id=module_id))
                    granted += 1
    db.commit()
    ids = {u.username: str(u.id) for u in db.scalars(select(User).where(User.username.in_(names)))}
print(json.dumps({"ok": True, "accounts": names, "granted": granted, "ids": ids}))
"""


#: DEV-1279 — the app's own program that makes Tester's accounts valid by the app's rules (an approval, a membership,
#: an invitation), beside the guides of its versions; read from the verified commit of the version tried.
PREPARE_PROGRAM = "docs/specs/uat/tester_accounts.py"
PREPARE_FAILED = "program aplikácie {path} na prípravu Testerových kont skončil chybou: {why}"
PREPARE_TIMED_OUT = "program aplikácie {path} na prípravu Testerových kont nedobehol do {seconds} sekúnd"
PREPARE_NOT_TEXT = "program aplikácie {path} na prípravu Testerových kont nie je text v UTF-8"
#: When the app's program prints nothing.
PREPARED_DONE = "hotovo"


#: DEV-1299 — what the card's result says of the language of Tester's accounts it switched.
LANGUAGE_RESTORED = "Jazyk kont Testera je späť na predvolenom jazyku inštalácie."
LANGUAGE_NOT_RESTORED = "Jazyk kont Testera sa nepodarilo vrátiť na predvolený: {why}"


class AccountsUnavailable(RuntimeError):
    """The accounts could not be made — said to the Manažér as it is, never with a password."""


@dataclass(frozen=True)
class Made:
    """The accounts made for one run in one installation: their passwords (in memory, never printed) and their ids
    there — DEV-1002: the ids tell Tester's own accounts from other people's in NEX Manager."""

    passwords: dict[str, str] = field(repr=False)
    ids: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Door:
    """Where Tester signs in for one run, and the passwords of its accounts there — in memory, never printed."""

    address: str
    passwords: dict[str, str] = field(repr=False)
    #: DEV-1002 — the accounts' ids in that installation (:class:`Made`).
    ids: dict[str, str] = field(default_factory=dict)
    #: DEV-1299 — the UAT installation the accounts are in, where their language goes back after a card.
    installation: Optional[Path] = None


def backend_container(installation_dir: Path) -> Optional[str]:
    """The installation's backend container — the service whose ``container_name`` ends in ``-backend`` and keeps
    running (not a one-off migration)."""
    compose = installation_dir / "docker-compose.yml"
    try:
        data = yaml.safe_load(compose.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return None
    services = (data.get("services") or {}).values() if isinstance(data, dict) else ()
    names = [
        str(svc["container_name"])
        for svc in services
        if isinstance(svc, dict) and svc.get("container_name") and not uat_provisioner.ends_after_its_run(svc)
    ]
    return next((name for name in names if name.endswith("-backend")), None)


def run_in_container(container: str, program: str, payload: dict[str, Any], timeout: float = _PROGRAM_SECONDS) -> str:
    """Run *program* in the app's backend ``container`` with ``payload`` on stdin; its last line — what the app's own
    code says. Raises :class:`AccountsUnavailable` with the last line of its error, :class:`subprocess.TimeoutExpired`
    after *timeout* seconds."""
    done = subprocess.run(
        ["docker", "exec", "-i", container, "python3", "-c", program],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    return _last_line(done, container)


def _last_line(done: subprocess.CompletedProcess[str], container: str) -> str:
    """What a program in *container* said in its last line; :class:`AccountsUnavailable` with the last line of its
    error when it failed."""
    if done.returncode != 0:
        tail = (done.stderr or done.stdout).strip().splitlines()[-1:] or ["bez výpisu"]
        raise AccountsUnavailable(f"program v kontajneri {container} skončil chybou: {tail[0][:300]}")
    return (done.stdout.strip().splitlines() or [""])[-1]


#: DEV-1309 — the exit code of :data:`_AS_FILE` when the app's program did not finish in its time.
_TIMED_OUT = 124
#: DEV-1309 — what runs an app's own program in its backend as a file: it lays out the files it gets (a zip) in a
#: temporary folder, starts the program from the backend's working folder with the payload on stdin, passes on what
#: the program wrote and how it ended, and removes the folder — also when the program fails or does not finish.
_AS_FILE = """
import base64, io, json, os, shutil, subprocess, sys, tempfile, zipfile
job = json.load(sys.stdin)
folder = tempfile.mkdtemp(prefix="nsv-skuska-")
code = 1
try:
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(job["files"]))) as files:
        files.extractall(folder)
    try:
        done = subprocess.run(
            [sys.executable, os.path.join(folder, job["program"])],
            input=json.dumps(job["payload"]).encode("utf-8"),
            capture_output=True,
            timeout=job["seconds"],
        )
    except subprocess.TimeoutExpired:
        code = job["timed_out"]
    else:
        sys.stdout.buffer.write(done.stdout)
        sys.stderr.buffer.write(done.stderr)
        code = done.returncode
finally:
    shutil.rmtree(folder, ignore_errors=True)
sys.exit(code)
"""


def run_app_program(
    container: str, files: dict[str, bytes], program: str, payload: dict[str, Any], timeout: float
) -> str:
    """DEV-1309 — run the app's own *program* in its backend *container* as a file, the way the app's own tests run
    it: *files* (by their names, *program* among them) laid out in a temporary folder there, the program started from
    the backend's working folder with *payload* on stdin, the folder removed after it. What it said in its last line.

    31.12.2026, NEX HelpDesk 1.2.2 at ICC s.r.o.: the program of its test set found the app's code by ``__file__``, as a
    Python program may; NEX Studio Visual sent it as text (``python3 -c``), where ``__file__`` does not exist, and five
    cards stayed untried — while the app's own test, which runs the program as a file, passed.

    Raises:
        AccountsUnavailable: the program failed — with the last line of its error.
        subprocess.TimeoutExpired: it did not finish in *timeout* seconds.
    """
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    job = {
        "files": base64.b64encode(packed.getvalue()).decode("ascii"),
        "program": program,
        "payload": payload,
        "seconds": timeout,
        "timed_out": _TIMED_OUT,
    }
    done = subprocess.run(
        ["docker", "exec", "-i", container, "python3", "-c", _AS_FILE],
        input=json.dumps(job),
        capture_output=True,
        text=True,
        timeout=timeout + settings.skusac_app_program_margin_seconds,
        check=False,
    )
    if done.returncode == _TIMED_OUT:
        raise subprocess.TimeoutExpired(program, timeout)
    return _last_line(done, container)


def _run_program(container: str, payload: dict[str, Any]) -> str:
    """Run :data:`PROGRAM` in ``container`` with ``payload`` on stdin; its last line. A seam for the tests."""
    return run_in_container(container, PROGRAM, payload)


def _uat_backend(installation_dir: Path) -> str:
    """The backend container of the UAT installation at *installation_dir* — refused outside UAT, before anything
    runs."""
    uat_root = uat_provisioner.UAT_ROOT.resolve()
    if not installation_dir.resolve().is_relative_to(uat_root):
        raise AccountsUnavailable(f"Kontá Testera zakladám len v UAT ({uat_root}), nie v {installation_dir}.")
    container = backend_container(installation_dir)
    if container is None:
        raise AccountsUnavailable(f"V inštalácii {installation_dir} som nenašiel backend aplikácie.")
    return container


def prepare(installation_dir: Path, run_accounts: Accounts, program: bytes) -> str:
    """DEV-1279 — run the app's own *program* (:data:`PREPARE_PROGRAM`) in the backend of its UAT installation at
    *installation_dir*, after the run's accounts were made: it gets their usernames and roles on stdin (never a
    password) and makes them valid by the app's rules. What it said in its last line.

    30.12.2026 Orthodox Register 0.3.0: an account is valid only when the eparchy's management approved it, so
    Tester's two accounts waited for the approval, saw only the overview, and 86 of 92 cards stayed undone.

    Raises:
        AccountsUnavailable: outside UAT, no backend, a program that is not text, failed or did not finish — a
            sentence that names the program; the run stops with it.
    """
    container = _uat_backend(installation_dir)
    try:
        program.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise AccountsUnavailable(PREPARE_NOT_TEXT.format(path=PREPARE_PROGRAM)) from exc
    payload = {"accounts": [{"username": a.username, "role": a.role} for a in run_accounts]}
    seconds = settings.skusac_data_program_seconds
    name = Path(PREPARE_PROGRAM).name
    try:
        # DEV-1309 — as a file, the way the app's own tests run it.
        said = run_app_program(container, {name: program}, name, payload, timeout=seconds)
    except AccountsUnavailable as exc:
        why = str(exc).split(": ", 1)[-1]
        raise AccountsUnavailable(PREPARE_FAILED.format(path=PREPARE_PROGRAM, why=why)) from exc
    except subprocess.TimeoutExpired as exc:
        raise AccountsUnavailable(PREPARE_TIMED_OUT.format(path=PREPARE_PROGRAM, seconds=seconds)) from exc
    except (OSError, subprocess.SubprocessError) as exc:
        why = getattr(exc, "strerror", None) or type(exc).__name__
        raise AccountsUnavailable(PREPARE_FAILED.format(path=PREPARE_PROGRAM, why=why)) from exc
    return said or PREPARED_DONE


def ensure(
    installation_dir: Path, run_accounts: Accounts, *, grant_modules: bool, emails: Optional[dict[str, str]] = None
) -> Made:
    """Create or refresh the run's accounts (*run_accounts*, DEV-1126) in the UAT installation at ``installation_dir``
    with fresh passwords for this run, and their ids there. ``grant_modules`` — NEX Manager: give both accounts every
    app. ``emails`` — DEV-1017: the accounts' addresses in the test mailbox of UAT for this run, by username; without
    them an account keeps its own."""
    container = _uat_backend(installation_dir)
    passwords = {account.username: secrets.token_urlsafe(24) for account in run_accounts}
    payload = {
        "grant_modules": grant_modules,
        "accounts": [
            {
                "username": a.username,
                "role": a.role,
                "first_name": a.first_name,
                "last_name": a.last_name,
                "password": passwords[a.username],
                **({"email": emails[a.username]} if emails and a.username in emails else {}),
            }
            for a in run_accounts
        ],
    }
    try:
        line = _run_program(container, payload)
    except (OSError, subprocess.SubprocessError) as exc:
        raise AccountsUnavailable(f"Docker v kontajneri {container} neodpovedal: {type(exc).__name__}") from exc
    try:
        answer = json.loads(line)
    except ValueError as exc:
        raise AccountsUnavailable(f"Program v kontajneri {container} odpovedal nezrozumiteľne.") from exc
    names = run_accounts.usernames
    if not isinstance(answer, dict) or answer.get("accounts") != names:
        raise AccountsUnavailable(f"Program v kontajneri {container} kontá nezaložil: {str(answer)[:200]}")
    ids = answer.get("ids") if isinstance(answer.get("ids"), dict) else {}
    return Made(passwords, {name: str(ids[name]) for name in names if ids.get(name)})


def restore_language(doors: list[Door], run_accounts: Accounts) -> str:
    """DEV-1299 — the language of the run's accounts back to the installation's default (none of their own) in every
    installation they sign in to, after a card that switched it (NEX Manager → Moje konto). The same program as
    :func:`ensure` makes it — only the language, no new password, so the windows signed in stay signed in; at the start
    of a run :func:`ensure` puts it back itself. The sentence for the card's result — ``""`` without an installation to
    put it back in; never raises."""
    payload = {
        "grant_modules": False,
        "language_only": True,
        "accounts": [{"username": a.username} for a in run_accounts],
    }
    done, failed = 0, []
    for door in doors:
        if door.installation is None:
            continue
        try:
            container = _uat_backend(door.installation)
            answer = json.loads(_run_program(container, payload))
        except (AccountsUnavailable, OSError, subprocess.SubprocessError, ValueError) as exc:
            failed.append(str(exc) or type(exc).__name__)
            continue
        if isinstance(answer, dict) and answer.get("accounts") == run_accounts.usernames:
            done += 1
        else:
            failed.append(f"program v kontajneri {container} kontá nenašiel: {str(answer)[:200]}")
    if failed:
        return LANGUAGE_NOT_RESTORED.format(why="; ".join(failed))
    return LANGUAGE_RESTORED if done else ""


def app_address(customer: Customer, project: Project) -> str:
    """DEV-1131 — the address of the customer's UAT installation of *project* where Tester's accounts sign in: the
    frontend signed in to by name and password — the administration of a project with a public web, whose web is
    signed in to by e-mail by the people it registers (Tester's accounts are not among them); the app's main address
    otherwise. 30.12.2026, Orthodox Register 0.3.0 at the eparchy: Tester signed in at the web, its form asked for an
    e-mail, and the run ended „Tester sa do aplikácie nedostane“. The web keeps its own address among the app's
    addresses (:func:`deploy.uat_addresses`) for the cards about the web."""
    from backend.services import deploy

    addresses = deploy.uat_addresses(customer, project)
    by_name = [s.name for s in project_surfaces.surfaces_of(project) if s.login == project_surfaces.USERNAME]
    return (addresses.get(by_name[0]) if by_name else None) or addresses.get("", "")


def doors(db: Session, customer: Customer, project: Project, emails: Optional[dict[str, str]] = None) -> list[Door]:
    """Tester's accounts for trying *project* at *customer* (:func:`for_project`, DEV-1126), made fresh: in the
    customer's UAT NEX Manager with every app granted (an app with sign-in by ticket opens from it), and in the app
    itself when it has its own password — with the run's e-mail addresses (``emails``, DEV-1017) in both. Nothing when
    neither is on UAT — the run then says it cannot sign in."""
    from backend.services import deploy

    run_accounts = for_project(project.slug)
    customer_dir = deploy._customer_dir_slug(customer)
    found = []
    manager_address = deploy.manager_urls(db, "uat").get(customer_dir)
    manager_dir = uat_provisioner.instance_dir_for(
        environment="uat", customer_slug=customer_dir, full_project_slug=launch_pairing.MANAGER_PROJECT
    )
    if manager_address and manager_dir.is_dir():
        made = ensure(manager_dir, run_accounts, grant_modules=True, emails=emails)
        found.append(Door(manager_address, made.passwords, made.ids, manager_dir))
    if project.auth_mode == "password" and project.slug != launch_pairing.MANAGER_PROJECT:
        app_dir = uat_provisioner.instance_dir_for(
            environment="uat", customer_slug=customer_dir, full_project_slug=project.slug
        )
        made = ensure(app_dir, run_accounts, grant_modules=False, emails=emails)
        found.append(Door(app_address(customer, project), made.passwords, made.ids, app_dir))
    return found


async def sign_in(
    browser: Any,
    address: str,
    username: str,
    passwords: dict[str, str],
    locale: Optional[str] = None,
    touch: bool = False,
) -> dict[str, Any]:
    """Sign in at ``address`` as ``username`` through the template's login form, in a new window of that account
    (DEV-983 — a window is a browser context of its own). The browser's answer after it — the page signed in to,
    ``signed_in`` true — or the step that failed with ``signed_in`` false; never the password, which goes into the
    field and nowhere else (:meth:`FencedBrowser.hide` for the whole run). ``locale``: the window's browser language,
    Slovak without it; DEV-1379 ``touch``: the window of a phone with a finger."""
    if username not in passwords:
        raise AccountsUnavailable(f"Konto {username} Tester v tomto behu nemá.")
    browser.hide(*passwords.values())
    steps = [
        # DEV-983: a window of the account's own — the other account's session stays where it is and never meets it.
        (
            "window",
            {
                "name": username,
                "fresh": True,
                **({"locale": locale} if locale else {}),
                **({"touch": True} if touch else {}),
            },
        ),
        ("open", {"url": address}),
        ("fill", {"selector": USERNAME_FIELD, "value": username}),
        ("fill", {"selector": PASSWORD_FIELD, "value": passwords[username]}),
        ("click", {"selector": SUBMIT}),
        # Signed in = the login form is gone; a refused password leaves it with the app's message.
        ("wait", {"selector": PASSWORD_FIELD, "state": "detached"}),
    ]
    for op, params in steps:
        answer = await browser.step(op, **params)
        if not answer.get("ok"):
            failed = await browser.step("read")
            return {**failed, "ok": False, "signed_in": False, "failed_step": op, "error": answer.get("error")}
    return {**await browser.step("read"), "signed_in": True}
