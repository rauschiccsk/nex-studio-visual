"""Who provides each setting of an app — the markers in its ``.env.example`` (DEV-72).

12.10.2026 a manager wanted to deploy career-asistent for a new customer. The cockpit hands an app the customer's
secret only as ``ADMIN_INITIAL_PASSWORD``; career-asistent creates its first admin from ``BOOTSTRAP_ADMIN_EMAIL``
and ``BOOTSTRAP_ADMIN_PASSWORD``, so the deploy would have rendered an empty e-mail and a random password and the
installation would have had no admin at all. Nor could the manager enter anything else the customer has to
provide (the mailbox, the outgoing mail), and the app's public address — which it must know exactly — was never
passed, although the cockpit itself puts it into the Traefik route.

The app says it in its own ``.env.example``, in a comment of the block right above the variable:

* ``# @customer: „text for the manager“`` — the manager enters the value for each customer;
* ``# @customer-secret: „text“`` — the same, but a secret: kept in the credentials store, never shown back;
* ``required`` after the marker (``# @customer required: „…“``) — no deploy without a value;
* ``# @public-url`` — the cockpit writes the installation's public address (in a Web project: the web's).
* ``# @public-url-admin`` — a Web project's administration address (``…-admin``; DEV-164).
* ``# @public-ingress: /public/v1/`` — the narrow public entry (DEV-409): only paths under the prefix reach the app
  from the internet, through a Cloudflare tunnel the cockpit sets up; the cockpit writes the entry's address.
* ``# @app-url: <project>`` — the address of another app of the cockpit at the same customer (DEV-585): its backend on
  the network of the machine, from its installation in the same environment — UAT from UAT, PROD from PROD.
* ``# @app-secret: <project> <VARIABLE>`` — a value of that installation's ``.env`` (DEV-585): the key that app made
  for this one. ``required`` after either: no deploy until that app is deployed for the customer there.
* ``# @group: „text“`` — DEV-672: the name of the group the settings below it belong to, until the next ``@group``
  (blank lines do not end it); the customer form shows them together under it.
* ``# @hint: „text“`` — DEV-672: one sentence about the setting right below it, shown at its field.
* ``# @uat-mail: <part>`` — DEV-1128: a setting of the app's mail servers, which the cockpit points in UAT at its own
  test servers: ``imap-host`` / ``imap-port`` / ``imap-ssl`` the mail server the app downloads from, ``smtp-host`` /
  ``smtp-port`` / ``smtp-tls`` the test mailbox it sends through (:func:`backend.services.uat_mail_server.env_values`).
  In PROD the line keeps the example's value, as a line without a marker. It is not the customer's to enter, so it is
  no setting of the customer form.
* ``# @uat-bank: <part>`` — DEV-1073: a setting of the app's connection to the bank, which the cockpit points in UAT at
  its own test bank (:func:`backend.services.uat_bank.env_values`): ``webdav-url`` / ``webdav-user`` /
  ``webdav-password`` the bank's address and the installation's technical user, ``signing-key`` /
  ``signing-passphrase`` the installation's signing key, ``bank-public-key`` the bank's key to encrypt with. It stands
  next to the setting's ``@customer`` / ``@customer-secret`` marker (the only one that may): in PROD the customer's
  value is written, in UAT always the test bank's — a real bank never gets a file from UAT.

The text is in quotes because it is shown to a person (the cockpit's language rule: Slovak only in displayed text).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import AbstractSet, Mapping, Sequence

CUSTOMER = "customer"
CUSTOMER_SECRET = "customer_secret"
PUBLIC_URL = "public_url"
#: DEV-164: a Web project's administration has an address of its own (``…-admin``); ``@public-url`` is the web's.
PUBLIC_URL_ADMIN = "public_url_admin"
#: DEV-409: the narrow public entry — its label is the path prefix that goes out (``/public/v1/``).
PUBLIC_INGRESS = "public_ingress"
#: DEV-585 — a link to another app of the same customer, written by the cockpit from that app's installation in the
#: same environment. 01.12.2026 NEX Finance asked the Manažér for „Adresa NEX DualBook (PROD k PROD, UAT k UAT)“ and
#: DualBook's key: one value of the customer's card for UAT and PROD, and NEX DualBook ran nowhere yet. Director:
#: „Ak nejaké nastavenia chýbajú Sprievodca musí ich vypítať, aby nebolo potrebné opustiť Sprievodcu“ — „Súhlasím“.
APP_URL = "app_url"
APP_SECRET = "app_secret"
APP_LINKS = (APP_URL, APP_SECRET)

_KINDS = {
    "customer": CUSTOMER,
    "customer-secret": CUSTOMER_SECRET,
    "public-url": PUBLIC_URL,
    "public-url-admin": PUBLIC_URL_ADMIN,
    "public-ingress": PUBLIC_INGRESS,
    "app-url": APP_URL,
    "app-secret": APP_SECRET,
}
#: DEV-585: a project of the cockpit, as its slug (``ProjectCreate.slug``).
APP_PROJECT = re.compile(r"^[a-z][a-z0-9-]*[a-z0-9]$")
#: DEV-409: a path prefix of the narrow entry — absolute, ending in ``/``, plain path characters only.
INGRESS_PREFIX = re.compile(r"^/[A-Za-z0-9._~/-]*/$")

#: DEV-672 — markers that describe the form, not a setting: the group of the settings below, a setting's sentence.
GROUP = "group"
HINT = "hint"

#: DEV-1128 — the marker of a mail server's setting the cockpit writes in UAT, and the parts it names. 30.12.2026 17
#: cards of Tester UAT stayed for a person: NEX Inbox downloads its mailbox over IMAP from the server its settings name,
#: in UAT the real one, and Tester had nowhere to send it a file. Director on the proposal of a test mail server for UAT
#: that the cockpit points the installations of UAT at: „súhlasím“.
UAT_MAIL = "uat-mail"
IMAP_HOST = "imap-host"
IMAP_PORT = "imap-port"
IMAP_SSL = "imap-ssl"
SMTP_HOST = "smtp-host"
SMTP_PORT = "smtp-port"
SMTP_TLS = "smtp-tls"
UAT_MAIL_PARTS = (IMAP_HOST, IMAP_PORT, IMAP_SSL, SMTP_HOST, SMTP_PORT, SMTP_TLS)

#: DEV-1073 — the marker of a bank setting the cockpit writes in UAT, and the parts it names. 30.12.2026 six cards of
#: NEX DualBook stayed for a person: UAT had no connection to the bank. Director on the proposal of a test bank of UAT
#: with BusinessNet Connect's interface that the cockpit points the installations of UAT at: „súhlasím“.
UAT_BANK = "uat-bank"
BANK_URL = "webdav-url"
BANK_USER = "webdav-user"
BANK_PASSWORD = "webdav-password"
BANK_SIGNING_KEY = "signing-key"
BANK_SIGNING_PASSPHRASE = "signing-passphrase"
BANK_PUBLIC_KEY = "bank-public-key"
UAT_BANK_PARTS = (BANK_URL, BANK_USER, BANK_PASSWORD, BANK_SIGNING_KEY, BANK_SIGNING_PASSPHRASE, BANK_PUBLIC_KEY)

#: ``# @<word> [required][: text]`` — any ``# @word`` is a marker, so a misspelt one is reported, not ignored.
_MARKER = re.compile(r"^#\s*@([\w-]+)(?:\s+(required))?\s*(?::\s*(.*?))?\s*$")
#: A variable's line — also what Poradca's copy of the template keeps of it (``secret_files.names_only``, DEV-177).
VARIABLE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=")
#: The quotes a manager-facing text may stand in — typographic, straight, or the two mixed („…" is common).
_QUOTED = re.compile(r"^[„\"“](.*)[“”\"]$")

#: DEV-300 — what the cockpit calls the customer's password the app founds its first administrator with, wherever a
#: person reads it (the frontend says it in ``frontend/src/types/customer.ts``; a test keeps the two the same).
ADMIN_PASSWORD_LABEL = "Inicializačné heslo administrátora"

#: The legacy contract (v4.0): the customer's „Inicializačné heslo administrátora“ is the password of the app's
#: ``admin`` login.
LEGACY_ADMIN_PASSWORD = "ADMIN_INITIAL_PASSWORD"

#: A variable ending so is a secret: the provisioner gives it a random value unless something provides it.
SECRET_SUFFIXES = ("_password", "_secret", "_key", "_token")

#: DEV-508 — settings the cockpit writes itself, whatever the app's marker says: the app's key at its customer's NEX
#: Knowledge is asked of the NEX Knowledge of the same environment at the deploy (``knowledge_registration``). The
#: customer's card held one value for UAT and PROD, and the two NEX Knowledge installations issue keys of their own.
COCKPIT_WRITTEN = ("NEX_KNOWLEDGE_APP_KEY",)


@dataclass(frozen=True)
class Setting:
    """One variable whose value does not come from the app's template."""

    key: str
    kind: str
    required: bool
    label: str
    #: DEV-585 — a link's app (its project's slug) and, for ``@app-secret``, the variable of its installation.
    project: str = ""
    variable: str = ""
    #: DEV-672 — the group it stands in (``@group``), its sentence (``@hint``), and whether its label is the app's own
    #: words (``False`` = the marker had no text and the label is the variable itself).
    group: str = ""
    hint: str = ""
    labelled: bool = True
    #: DEV-1073 — the part of the test bank the cockpit writes into it in UAT (``@uat-bank``); empty for any other.
    uat_bank: str = ""


@dataclass(frozen=True)
class Contract:
    settings: tuple[Setting, ...]
    #: Sentences for the manager about markers that mean nothing — misspelt, or standing above no variable.
    problems: tuple[str, ...]
    #: DEV-1128 — ``(variable, part)`` of each ``@uat-mail`` marker: written by the cockpit in UAT, never a setting of
    #: the customer, so outside :attr:`settings` (which the customer form shows).
    uat_mail: tuple[tuple[str, str], ...] = ()
    #: DEV-1073 — ``(variable, part)`` of each ``@uat-bank`` marker: written by the cockpit in UAT over the customer's
    #: value; the customer's setting itself (``@customer``) stays in :attr:`settings` for PROD.
    uat_bank: tuple[tuple[str, str], ...] = ()

    def uat_written(self, environment: str) -> frozenset[str]:
        """The variables the cockpit writes itself in *environment* — whatever the customer entered for them."""
        return frozenset(key for key, _part in self.uat_bank) if environment == "uat" else frozenset()

    def of_kind(self, *kinds: str) -> list[Setting]:
        return [s for s in self.settings if s.kind in kinds]

    @property
    def customer_keys(self) -> set[str]:
        return {s.key for s in self.of_kind(CUSTOMER, CUSTOMER_SECRET)}

    @property
    def public_url_keys(self) -> set[str]:
        return {s.key for s in self.of_kind(PUBLIC_URL)}

    @property
    def public_url_admin_keys(self) -> set[str]:
        return {s.key for s in self.of_kind(PUBLIC_URL_ADMIN)}

    @property
    def app_links(self) -> list[Setting]:
        """DEV-585: the settings the cockpit writes from another app of the same customer."""
        return self.of_kind(*APP_LINKS)

    @property
    def public_ingress(self) -> dict[str, str]:
        """DEV-409: ``{variable: path prefix}`` of the narrow public entry the app declares (at most one)."""
        return {s.key: s.label for s in self.of_kind(PUBLIC_INGRESS)}


def _label(raw: str | None, key: str) -> str:
    text = (raw or "").strip()
    quoted = _QUOTED.match(text)
    return (quoted.group(1) if quoted else text).strip() or key


def _app_link(number: int, kind: str, key: str, required: bool, raw: str | None) -> Setting | str:
    """DEV-585 — the link a marker names, or the sentence why it names none."""
    words = _label(raw, "").split()
    if kind == APP_URL:
        if len(words) != 1 or not APP_PROJECT.match(words[0]):
            return f"značka @app-url na riadku {number} potrebuje projekt NEX Studio Visual, napr. „nex-dualbook“"
        return Setting(key=key, kind=kind, required=required, label=words[0], project=words[0])
    if len(words) != 2 or not APP_PROJECT.match(words[0]) or not VARIABLE.match(f"{words[1]}="):
        return (
            f"značka @app-secret na riadku {number} potrebuje projekt a premennú jeho inštalácie, napr. "
            "„nex-dualbook NEX_FINANCE_API_KEY“"
        )
    return Setting(key=key, kind=kind, required=required, label=" ".join(words), project=words[0], variable=words[1])


def parse(text: str) -> Contract:
    """The markers of one ``.env.example``. A marker belongs to the first variable below it in the same comment
    block; a blank line ends the block."""
    settings: list[Setting] = []
    problems: list[str] = []
    uat_mail: list[tuple[str, str]] = []  # DEV-1128 — (variable, part)
    uat_bank: list[tuple[str, str]] = []  # DEV-1073 — (variable, part)
    bank: tuple[int, str] | None = None  # DEV-1073 — (line, part) waiting for its variable, beside its other marker
    pending: list[tuple[int, str, bool, str]] = []  # (line, kind, required, label) waiting for their variable
    group = ""  # DEV-672 — holds until the next @group
    hint: tuple[int, str] | None = None  # DEV-672 — (line, sentence) waiting for its variable
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line:
            waiting = [n for n, *_ in pending] + ([hint[0]] if hint else []) + ([bank[0]] if bank else [])
            problems.extend(f"značka na riadku {n} nestojí nad žiadnou premennou" for n in sorted(waiting))
            pending, hint, bank = [], None, None
            continue
        if line.startswith("#"):
            marker = _MARKER.match(line)
            if marker:
                word, required, label = marker.group(1), bool(marker.group(2)), marker.group(3)
                if word == GROUP:
                    group = _label(label, "")
                    if not group:
                        problems.append(
                            f"značka @group na riadku {number} potrebuje názov skupiny, napr. „Servery NEX Genesis“"
                        )
                elif word == HINT:
                    hint = (number, _label(label, ""))
                elif word == UAT_MAIL:
                    part = _label(label, "")
                    if part in UAT_MAIL_PARTS:
                        pending.append((number, UAT_MAIL, False, part))
                    else:
                        problems.append(
                            f"značka @uat-mail na riadku {number} potrebuje jednu z častí "
                            + ", ".join(UAT_MAIL_PARTS)
                            + (f", nie „{part}“" if part else "")
                        )
                elif word == UAT_BANK:
                    part = _label(label, "")
                    if part not in UAT_BANK_PARTS:
                        problems.append(
                            f"značka @uat-bank na riadku {number} potrebuje jednu z častí "
                            + ", ".join(UAT_BANK_PARTS)
                            + (f", nie „{part}“" if part else "")
                        )
                    elif bank:
                        problems.append(f"značky @uat-bank na riadkoch {bank[0]} a {number} stoja nad jednou premennou")
                    else:
                        bank = (number, part)
                elif word not in _KINDS:
                    problems.append(f"neznáma značka „@{word}“ na riadku {number}")
                else:
                    pending.append((number, _KINDS[word], required, label or ""))
            continue
        variable = VARIABLE.match(line)
        if not variable:
            continue
        key = variable.group(1)
        sentence = hint[1] if hint else ""
        hint = None
        bank_part = bank[1] if bank else ""
        bank = None
        if key in COCKPIT_WRITTEN:
            pending = []  # DEV-508 — no one's to enter: the card does not ask for it, the deploy does not wait for it
            continue
        if bank_part:
            uat_bank.append((key, bank_part))
        for n, kind, required, label in pending:
            if kind == UAT_MAIL:
                uat_mail.append((key, label))
                continue
            if kind == PUBLIC_INGRESS and not INGRESS_PREFIX.match(_label(label, "")):
                problems.append(f"značka @public-ingress na riadku {n} potrebuje predponu ciest, napr. „/public/v1/“")
                continue
            if kind in APP_LINKS:
                link = _app_link(n, kind, key, required, label)
                if isinstance(link, str):
                    problems.append(link)
                else:
                    settings.append(link)
                continue
            settings.append(
                Setting(
                    key=key,
                    kind=kind,
                    required=required,
                    label=_label(label, key),
                    group=group,
                    hint=sentence,
                    labelled=bool(_label(label, "")),
                    uat_bank=bank_part if kind in (CUSTOMER, CUSTOMER_SECRET) else "",
                )
            )
        if len(pending) > 1:
            problems.append(f"premenná {key} má viac značiek naraz")
        pending = []
    waiting = [n for n, *_ in pending] + ([hint[0]] if hint else []) + ([bank[0]] if bank else [])
    problems.extend(f"značka na riadku {n} nestojí nad žiadnou premennou" for n in sorted(waiting))
    return Contract(
        settings=tuple(settings), problems=tuple(problems), uat_mail=tuple(uat_mail), uat_bank=tuple(uat_bank)
    )


def unnamed_settings(contract: Contract) -> list[str]:
    """DEV-672 — the settings the customer is asked for that the Manažér would read as a bare variable: without a
    Slovak name of their own (``@customer`` with no text) or outside any ``@group``. One sentence each, in file
    order."""
    said = []
    for s in contract.of_kind(CUSTOMER, CUSTOMER_SECRET):
        lacks = [what for what, missing in (("slovenský názov", not s.labelled), ("skupinu", not s.group)) if missing]
        if lacks:
            said.append(f"{s.key} nemá {' ani '.join(lacks)}")
    return said


def groups_declared(contract: Contract) -> bool:
    """DEV-672 — the app took the groups up: from then on every setting of the customer has to stand in one."""
    return any(s.group for s in contract.settings)


#: The file of a project that carries its contract — the template the provisioner renders the installation's ``.env``
#: from.
CONTRACT_FILE = ".env.example"


def for_project(project_path: Path) -> Contract:
    """The contract of a project's working tree — the same ``.env.example`` the provisioner renders from."""
    path = project_path / CONTRACT_FILE
    if not path.is_file():
        return Contract(settings=(), problems=())
    return parse(path.read_text(encoding="utf-8"))


def taken_by_other_apps(projects_root: Path, project: str) -> set[str]:
    """DEV-589 — the variables of *project*'s installation that other apps take through
    ``# @app-secret: <project> <VARIABLE>`` (DEV-585). The installation's random value is the one the other app gets, so
    nobody is to supply it. Read from the contracts of the projects' working trees — the same ones their deploys read
    — never from a list kept by hand."""
    taken: set[str] = set()
    if not projects_root.is_dir():
        return taken
    for tree in sorted(p for p in projects_root.iterdir() if p.is_dir() and p.name != project):
        for link in for_project(tree).of_kind(APP_SECRET):
            if link.project == project:
                taken.add(link.variable)
    return taken


def declares_legacy_admin(project_path: Path) -> bool:
    """Whether the app takes its ``admin`` password from ``ADMIN_INITIAL_PASSWORD`` (the field
    :data:`ADMIN_PASSWORD_LABEL`)."""
    path = project_path / CONTRACT_FILE
    if not path.is_file():
        return False
    return any(
        line.strip().startswith(f"{LEGACY_ADMIN_PASSWORD}=") for line in path.read_text(encoding="utf-8").splitlines()
    )


def unknowable_admin_secrets(contract: Contract, template_keys: Sequence[str]) -> list[str]:
    """Admin credentials the deploy would fill with a random value nobody knows — a secret variable that names the
    admin, is not the legacy ``ADMIN_INITIAL_PASSWORD`` and is not provided by the customer.

    The rule is the danger itself, not a missing marker: NEX Manager seeds its first admin with a documented default
    password and has no such variable, so it deploys as before; career-asistent's ``BOOTSTRAP_ADMIN_PASSWORD`` would
    have been random and the installation unreachable.
    """
    provided = contract.customer_keys
    return sorted(
        k
        for k in template_keys
        if "ADMIN" in k.upper()
        and k.lower().endswith(SECRET_SUFFIXES)
        and k != LEGACY_ADMIN_PASSWORD
        and k not in provided
    )


#: DEV-459: what an app never asks the customer for — ICC calls Claude through the Claude subscription only (Knowledge
#: Base ``icc/DECISIONS.md`` D-001), never with a paid Anthropic API key.
SUBSCRIPTION_ONLY = ("ANTHROPIC_API_KEY",)
API_KEY_REFUSED = (
    "Aplikácia žiada kľúč API Anthropic ({keys}) ako povinný údaj zákazníka. ICC volá Clauda len cez predplatné "
    "Claude — Claude Code s ročným kódom CLAUDE_CODE_OAUTH_TOKEN (šablóna nex-app-kit od v0.18.0, nex_app_kit.claude). "
    "Treba to opraviť v aplikácii."
)


def api_key_demanded(contract: Contract) -> list[str]:
    """DEV-459 — the Anthropic API keys the app asks the customer for as a required secret.

    21.11.2026 Orthodox Hermenia asked for ``ANTHROPIC_API_KEY`` (Špecifikácia §17.3) and called Claude with the
    ``anthropic`` library; the yearly subscription code on the card was refused and nothing with AI worked in PROD.
    Neither the Príprava, the Návrh, its review nor the deploy had a rule to stop it."""
    return sorted(s.key for s in contract.of_kind(CUSTOMER_SECRET) if s.required and s.key in SUBSCRIPTION_ONLY)


#: DEV-873 — said after the name of a required setting that is missing in PROD because its PROD value is empty.
SWITCHED_OFF_IN_PROD = " (v PROD vypnuté)"


def label_in(setting: Setting, switched_off: AbstractSet[str]) -> str:
    """DEV-873 — a missing setting's name as the Manažér reads it: switched off in PROD it says so, so the base value he
    sees filled in on the customer's card does not puzzle him."""
    return setting.label + (SWITCHED_OFF_IN_PROD if setting.key in switched_off else "")


def deploy_blockers(
    contract: Contract,
    *,
    template_keys: Sequence[str],
    values: Mapping[str, str],
    switched_off: AbstractSet[str] = frozenset(),
    written: AbstractSet[str] = frozenset(),
) -> list[str]:
    """Why a deploy must not start — one sentence each, for the manager; ``[]`` = nothing stops it.

    ``template_keys`` are the variables of the app's ``.env.example``; ``values`` are what the manager entered for
    the customer (settings and secrets together) in the environment deployed; ``switched_off`` the settings switched
    off there (DEV-873); ``written`` the settings the cockpit writes itself there (DEV-1073,
    :meth:`Contract.uat_written`) — never missing.
    """
    blockers = [f"Nastavenia aplikácie (.env.example) sa nedajú prečítať: {p}." for p in contract.problems]
    missing = [
        label_in(s, switched_off)
        for s in contract.of_kind(CUSTOMER, CUSTOMER_SECRET)
        if s.required and not values.get(s.key) and s.key not in written
    ]
    if missing:
        blockers.append(
            "Zákazníkovi chýbajú povinné nastavenia: "
            + "; ".join(missing)
            + ". Doplň ich v riadku zákazníka na stránke "
            "UAT či PROD."
        )
    demanded = api_key_demanded(contract)
    if demanded:  # DEV-459
        blockers.append(API_KEY_REFUSED.format(keys=", ".join(demanded)))
    unknowable = unknowable_admin_secrets(contract, template_keys)
    if unknowable:
        blockers.append(
            "Heslo správcu aplikácie by dostalo náhodnú hodnotu, ktorú nikto nepozná ("
            + ", ".join(unknowable)
            + "), a do nasadenej aplikácie by sa nikto neprihlásil. Treba ju upraviť rýchlou opravou: v jej "
            ".env.example označiť heslo správcu značkou @customer-secret required (a e-mail správcu @customer "
            "required), potom ich zadať v sekcii Zákazníci."
        )
    return blockers


def customer_values(contract: Contract, settings: Mapping[str, str], secrets: Mapping[str, str]) -> dict[str, str]:
    """What the manager entered, limited to what the app declares — nothing else ever reaches its ``.env``."""
    declared = {s.key: s.kind for s in contract.settings}
    values = {k: v for k, v in settings.items() if declared.get(k) == CUSTOMER and v}
    values.update({k: v for k, v in secrets.items() if declared.get(k) == CUSTOMER_SECRET and v})
    return values


def undeclared(contract: Contract, settings: Sequence[str], secrets: Sequence[str]) -> list[str]:
    """Keys a customer may not set: not declared, or declared as the other kind (a secret is never a plain
    setting, so it cannot end up readable on the customer row)."""
    declared = {s.key: s.kind for s in contract.settings}
    return sorted(
        [k for k in settings if declared.get(k) != CUSTOMER]
        + [k for k in secrets if declared.get(k) != CUSTOMER_SECRET]
    )
