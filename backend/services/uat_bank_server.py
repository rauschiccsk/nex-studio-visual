"""The test bank of UAT (DEV-1073) — the program that runs in its own container and answers an app in UAT as UniCredit
BusinessNet Connect does, in the part the app uses; it never reaches a real bank and moves no money.

30.12.2026 six cards of NEX DualBook 0.8.x at MÁGERSTAV stayed „Pre človeka“: UAT had no connection to the bank. The
Director on the proposal of a test bank of our own with the same interface, as the mail server of UAT: „súhlasím“.

What BusinessNet Connect is (as NEX DualBook talks to it, ``app/integrations/bank/``): WebDAV with a technical user
and its password (Basic). Statements lie in ``statements/<client>/<day>/<format>/<file>``; a payment file goes by PUT to
``upload/sepa/SEPA_Pain001_(XML)/<encoding>/<file>`` — plain, or encrypted with the bank's OpenPGP key and signed with
the key of the signing user — and the bank answers with a status file ``upload/status/<time>. <file>.txt`` of lines
``Key : value``: ``Status : 302 (To sign)``, ``# Orders``, ``# To sign``, ``Checksum``; ``306 (Error)`` with the codes
of a refused file on lines of their own.

So this bank:

* keeps the files of each installation apart, by the technical user it signs in with (any password); the client
  number in the path is the installation's own setting and does not matter here;
* lists, gives and takes files by PROPFIND (depth 1), GET and PUT — a PUT only of a payment file;
* answers a payment file with a status file at once: decrypted with the bank's key (when it is not plain), its
  payments counted and summed — ``302 (To sign)``, or ``306 (Error)`` for a file it cannot read;
* makes the OpenPGP keys of the bank and of each installation's signing user (RSA, valid :data:`KEY_DAYS` days — the
  bank's rule is at most one year) and new ones before they expire; an old key of the bank stays, so a file
  encrypted with it is still read.

NEX Studio Visual (:mod:`backend.services.uat_bank`) starts the container and asks it by ``docker exec``:
``keys <user>`` (the keys for an installation's settings), ``put <user> <folder> <name>`` (a statement of a card, on
stdin, into today's folder) and ``sign <user>`` (the newest payment file signed by a person). Only the standard library
and ``gpg``; nothing it logs carries a key or a password.
"""

from __future__ import annotations

import base64
import binascii
import fcntl
import http.client
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Iterator, Optional
from urllib.parse import quote, unquote, urlsplit
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

#: Where the bank keeps everything — its Docker volume. The values come from NEX Studio Visual's settings through the
#: container's environment (:func:`backend.services.uat_bank._start_args`).
DATA = Path(os.environ.get("UAT_BANK_DATA", "/data"))
PORT = int(os.environ.get("UAT_BANK_PORT", "8080"))
KEY_BITS = int(os.environ.get("UAT_BANK_KEY_BITS", "3072"))
KEY_DAYS = int(os.environ.get("UAT_BANK_KEY_DAYS", "365"))
RENEW_DAYS = int(os.environ.get("UAT_BANK_RENEW_DAYS", "30"))
#: The bank's clock — the cockpit's (``settings.display_timezone``): its daily folders and status files go by local
#: time, as BusinessNet Connect's do.
ZONE = ZoneInfo(os.environ.get("UAT_BANK_TIMEZONE", "Europe/Bratislava"))

STATEMENTS = "statements"
#: Where an app puts a payment file: ``<UPLOAD>/<encoding>/<file>``.
UPLOAD = ("upload", "sepa", "SEPA_Pain001_(XML)")
STATUS = ("upload", "status")
#: The technical user — an installation of an app in UAT (:func:`backend.services.uat_bank.user_for`).
USER = re.compile(r"[a-z0-9][a-z0-9-]{0,79}")
#: One part of a path: no separator, nothing that climbs.
_PART = re.compile(r"[^/\\\x00]{1,200}")
#: The largest payment file the bank takes.
MOST_BYTES = 20 * 1024 * 1024
BANK_UID = "Skusobna banka UAT <banka@uat.invalid>"
#: How long the health check of the container waits for the server's answer.
HEALTH_SECONDS = 5
#: The code a refused file carries: one the bank cannot decrypt, one that is no payment file.
NOT_DECRYPTED = ("IBX00099", "FILE CANNOT BE DECRYPTED")
NOT_PAIN = ("IBX00040", "INVALID FILE FORMAT")
_DAV_XML = 'xmlns:d="DAV:"'


class Refused(Exception):
    """The bank refuses the file: its code and words, as the status file says them."""

    def __init__(self, code: str, words: str) -> None:
        super().__init__(f"{code} ({words})")
        self.code, self.words = code, words


class Unknown(Exception):
    """A path outside what the bank keeps."""


# --- the store -------------------------------------------------------------------------------------------------------


def user_dir(user: str) -> Path:
    if not USER.fullmatch(user):
        raise Unknown(user)
    home = DATA / "users" / user
    for folder in (home / STATEMENTS, home.joinpath(*STATUS)):
        folder.mkdir(parents=True, exist_ok=True)
    return home


def local_path(user: str, parts: list[str]) -> Path:
    """Where a path of the WebDAV tree of *user* lies: ``statements/<client>/…`` under the user's statements, whatever
    the client; anything else as it is."""
    if any(not _PART.fullmatch(p) or p in (".", "..") for p in parts):
        raise Unknown("/".join(parts))
    home = user_dir(user)
    if parts[:1] == [STATEMENTS]:
        if len(parts) < 2:
            raise Unknown(STATEMENTS)
        return home.joinpath(STATEMENTS, *parts[2:])
    return home.joinpath(*parts)


def now() -> datetime:
    return datetime.now(timezone.utc)


def local_time(at: datetime) -> datetime:
    """*at* on the bank's clock (:data:`ZONE`)."""
    return at.astimezone(ZONE)


# --- payment files and their status ----------------------------------------------------------------------------------


def _is_xml(data: bytes) -> bool:
    return data.lstrip(b"\xef\xbb\xbf \t\r\n")[:1] == b"<"


def decrypted(data: bytes) -> bytes:
    """The payment file as it was before the app encrypted (and signed) it; a plain file as it is."""
    if _is_xml(data):
        return data
    done = _gpg(bank_home(), "--trust-model", "always", "--decrypt", data=data, passphrase="")
    if done.returncode != 0:
        raise Refused(*NOT_DECRYPTED)
    return done.stdout


def payments(content: bytes) -> tuple[int, Decimal]:
    """How many payments the pain.001 has and their sum — counted from its payments, as a bank counts them."""
    try:
        root = ElementTree.fromstring(content)
    except ElementTree.ParseError as exc:
        raise Refused(*NOT_PAIN) from exc
    amounts = []
    for element in root.iter():
        if element.tag.rsplit("}", 1)[-1] != "CdtTrfTxInf":
            continue
        found = [e.text for e in element.iter() if e.tag.rsplit("}", 1)[-1] == "InstdAmt"]
        try:
            amounts.append(Decimal((found or ["0"])[0] or "0"))
        except InvalidOperation as exc:
            raise Refused(*NOT_PAIN) from exc
    if not amounts:
        raise Refused(*NOT_PAIN)
    return len(amounts), sum(amounts, Decimal("0"))


def status_text(file_name: str, data: bytes, *, signed: bool = False) -> str:
    """The status file of an uploaded payment file: ``302 (To sign)`` with its count and sum — or, *signed* by a
    person in the bank, an empty status and nothing left to sign; ``306 (Error)`` with the code of a file it refuses."""
    head = [f"File name : {file_name}", f"Upload time : {local_time(now()).strftime('%d.%m.%Y %H:%M:%S')}"]
    try:
        orders, total = payments(decrypted(data))
    except Refused as refused:
        return "\n".join(
            [*head, "Status : 306 (Error)", f"  {refused.code} ({refused.words} Code[{refused.code}])", ""]
        )
    status = "Status : " if signed else "Status : 302 (To sign)"
    to_sign = 0 if signed else orders
    return "\n".join([*head, status, f"# Orders : {orders}", f"# To sign : {to_sign}", f"Checksum : {total}", ""])


def write_status(user: str, file_name: str, data: bytes, *, signed: bool = False) -> Path:
    folder = user_dir(user).joinpath(*STATUS)
    path = folder / f"{local_time(now()).strftime('%Y%m%d%H%M%S%f')}. {file_name}.txt"
    path.write_text(status_text(file_name, data, signed=signed), encoding="utf-8")
    return path


def put_statement(user: str, folder: str, name: str, data: bytes) -> str:
    """A statement into today's daily folder of *user*, under a name of its own each time (an app downloads a path
    once); the path under ``statements/<client>/``."""
    if not _PART.fullmatch(folder) or not _PART.fullmatch(name) or {folder, name} & {".", ".."}:
        raise Unknown(f"{folder}/{name}")
    at = now()
    day = local_time(at).strftime("%Y-%m-%d")
    target = user_dir(user) / STATEMENTS / day / folder
    target.mkdir(parents=True, exist_ok=True)
    own = f"{local_time(at).strftime('%H%M%S%f')}_{name}"
    (target / own).write_bytes(data)
    return f"{day}/{folder}/{own}"


def sign(user: str) -> str:
    """The newest payment file of *user* signed by a person in the bank: a new status file says so."""
    files = [p for p in user_dir(user).joinpath(*UPLOAD).rglob("*") if p.is_file()]
    if not files:
        raise Unknown("no payment file")
    newest = max(files, key=lambda p: p.stat().st_mtime_ns)
    write_status(user, newest.name, newest.read_bytes(), signed=True)
    return newest.name


# --- OpenPGP ---------------------------------------------------------------------------------------------------------


def bank_home() -> Path:
    home = DATA / "gnupg"
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    return home


def _gpg(home: Path, *args: str, data: Optional[bytes] = None, passphrase: Optional[str] = None):
    """``gpg`` in *home*; a passphrase through a pipe, never on the command line."""
    command = ["gpg", "--homedir", str(home), "--batch", "--yes", "--no-tty", "--quiet"]
    fd = None
    if passphrase is not None:
        read, write = os.pipe()
        os.write(write, passphrase.encode("utf-8"))
        os.close(write)
        fd = read
        command += ["--pinentry-mode", "loopback", "--passphrase-fd", str(read)]
    try:
        return subprocess.run(
            command + list(args), input=data, capture_output=True, timeout=300, pass_fds=(fd,) if fd else ()
        )
    finally:
        if fd is not None:
            os.close(fd)


def _keys(home: Path, secret: bool) -> list[tuple[str, int, str]]:
    """(fingerprint, expiry as epoch — 0 without one, user id) of the primary keys in *home*."""
    listing = _gpg(home, "--with-colons", "--list-secret-keys" if secret else "--list-keys").stdout.decode()
    found: list[list] = []
    for line in listing.splitlines():
        parts = line.split(":")
        if parts[0] in ("sec", "pub"):
            found.append(["", int(parts[6] or 0), ""])
        elif parts[0] == "fpr" and found and not found[-1][0]:
            found[-1][0] = parts[9]
        elif parts[0] == "uid" and found and not found[-1][2]:
            found[-1][2] = parts[9]
    return [(f, e, u) for f, e, u in found]


def _fresh(expires: int) -> bool:
    return expires > (now() + timedelta(days=RENEW_DAYS)).timestamp()


def _generate(home: Path, uid: str, usage: str, passphrase: str) -> str:
    """A new RSA key of *usage* valid :data:`KEY_DAYS` days; its fingerprint."""
    before = {f for f, _e, _u in _keys(home, secret=True)}
    algo, days = f"rsa{KEY_BITS}", f"{KEY_DAYS}d"
    done = _gpg(home, "--quick-gen-key", uid, algo, usage, days, passphrase=passphrase)
    made = [f for f, _e, _u in _keys(home, secret=True) if f not in before]
    if done.returncode != 0 or len(made) != 1:
        raise RuntimeError("gpg could not make a key")
    return made[0]


def bank_key() -> str:
    """The fingerprint of the bank's key in use — a new one when it expires within :data:`RENEW_DAYS`; old ones stay,
    so a file encrypted with them is still read."""
    home = bank_home()
    keys = [(f, e) for f, e, uid in _keys(home, secret=True) if uid == BANK_UID and _fresh(e)]
    if keys:
        return max(keys, key=lambda k: k[1])[0]
    fingerprint = _generate(home, BANK_UID, "sign,cert", "")
    done = _gpg(home, "--quick-add-key", fingerprint, f"rsa{KEY_BITS}", "encr", f"{KEY_DAYS}d", passphrase="")
    if done.returncode != 0:
        raise RuntimeError("gpg could not add the encryption key")
    return fingerprint


def signing_key(user: str) -> dict:
    """The signing key of *user*'s signing person: its secret key (Base64) and passphrase, kept for the installation and
    made anew before it expires; its public key goes into the bank's keyring, so the bank checks the signature."""
    path = DATA / "keys" / f"{user}.json"
    if path.is_file():
        kept = json.loads(path.read_text(encoding="utf-8"))
        if _fresh(int(kept.get("expires", 0))):
            return kept
    passphrase = secrets.token_urlsafe(24)
    work = Path(tempfile.mkdtemp(prefix="uat-bank-"))
    try:
        work.chmod(0o700)
        fingerprint = _generate(work, f"Tester UAT {user} <{user}@uat.invalid>", "sign", passphrase)
        expires = next(e for f, e, _u in _keys(work, secret=True) if f == fingerprint)
        secret = _gpg(work, "--export-secret-keys", fingerprint, passphrase=passphrase).stdout
        public = _gpg(work, "--export", fingerprint).stdout
    finally:
        # the agent of the folder would outlive it
        subprocess.run(["gpgconf", "--homedir", str(work), "--kill", "gpg-agent"], capture_output=True, timeout=30)
        shutil.rmtree(work, ignore_errors=True)
    if not secret or not public:
        raise RuntimeError("gpg could not export the signing key")
    if _gpg(bank_home(), "--import", data=public).returncode != 0:
        raise RuntimeError("gpg could not import the signing key")
    kept = {
        "key": base64.b64encode(secret).decode(),
        "passphrase": passphrase,
        "fingerprint": fingerprint,
        "expires": expires,
    }
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(kept, handle)
    return kept


@contextmanager
def _locked() -> Iterator[None]:
    """One maker of keys at a time — two installations deployed at once never make two keys of the bank."""
    DATA.mkdir(parents=True, exist_ok=True)
    with open(DATA / ".lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def keys_for(user: str) -> dict[str, str]:
    """What an installation's settings need: the bank's public key and its signing key with its passphrase."""
    user_dir(user)
    with _locked():
        bank = bank_key()
        signer = signing_key(user)
    public = _gpg(bank_home(), "--export", bank).stdout
    return {
        "bank_public_key": base64.b64encode(public).decode(),
        "signing_key": signer["key"],
        "signing_passphrase": signer["passphrase"],
    }


# --- WebDAV ----------------------------------------------------------------------------------------------------------


def _response(href: str, collection: bool) -> str:
    kind = "<d:collection/>" if collection else ""
    return (
        f"<d:response><d:href>{href}</d:href><d:propstat><d:prop><d:resourcetype>{kind}</d:resourcetype></d:prop>"
        "<d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>"
    )


def listing(href: str, path: Path) -> bytes:
    """The multistatus of PROPFIND with depth 1: the entry itself and, of a folder, every entry in it."""
    entries = [_response(href, path.is_dir())]
    if path.is_dir():
        base = href.rstrip("/") + "/"
        for child in sorted(path.iterdir()):
            entries.append(_response(base + quote(child.name) + ("/" if child.is_dir() else ""), child.is_dir()))
    body = f'<?xml version="1.0" encoding="utf-8"?><d:multistatus {_DAV_XML}>{"".join(entries)}</d:multistatus>'
    return body.encode("utf-8")


class Handler(BaseHTTPRequestHandler):
    server_version = "UatBank/1"

    def log_message(self, *args: object) -> None:  # nothing of a request is logged — it carries a password
        return None

    def _send(self, code: int, body: bytes = b"", kind: str = "text/plain; charset=utf-8") -> None:
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        if code == 401:
            self.send_header("WWW-Authenticate", 'Basic realm="BusinessNet Connect UAT"')
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _user(self) -> Optional[str]:
        auth = self.headers.get("Authorization", "")
        if not auth.startswith("Basic "):
            return None
        try:
            user, _, password = base64.b64decode(auth[6:]).decode("utf-8").partition(":")
        except (binascii.Error, UnicodeDecodeError):
            return None
        return user if USER.fullmatch(user) and password else None

    def _target(self) -> Optional[tuple[str, list[str], Path]]:
        user = self._user()
        if user is None:
            self._send(401, b"sign in")
            return None
        parts = [unquote(p) for p in urlsplit(self.path).path.split("/") if p]
        try:
            return user, parts, local_path(user, parts)
        except Unknown:
            self._send(404, b"not found")
            return None

    def do_OPTIONS(self) -> None:  # noqa: N802 — the method's name is the HTTP verb
        self.send_response(200)
        self.send_header("DAV", "1")
        self.send_header("Allow", "OPTIONS, PROPFIND, GET, HEAD, PUT")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_PROPFIND(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            self.rfile.read(min(length, 65536))
        target = self._target()
        if target is None:
            return
        _user, parts, path = target
        if not path.exists():
            self._send(404, b"not found")
            return
        href = "/" + "/".join(quote(p) for p in parts) + ("/" if path.is_dir() and parts else "")
        self._send(207, listing(href or "/", path), "application/xml; charset=utf-8")

    def do_GET(self) -> None:  # noqa: N802
        target = self._target()
        if target is None:
            return
        _user, _parts, path = target
        if not path.is_file():
            self._send(404, b"not found")
            return
        self._send(200, path.read_bytes(), "application/octet-stream")

    do_HEAD = do_GET

    def do_PUT(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        if length > MOST_BYTES:
            self._send(413, b"too large")
            return
        data = self.rfile.read(length) if length else b""
        target = self._target()
        if target is None:
            return
        user, parts, path = target
        if tuple(parts[:3]) != UPLOAD or len(parts) != 5:
            self._send(403, b"only a payment file is taken")
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        write_status(user, path.name, data)
        self._send(201, b"created")

    def _refuse(self) -> None:
        self._send(405, b"not allowed")

    do_DELETE = do_MKCOL = do_MOVE = do_COPY = do_POST = _refuse  # noqa: N815


def serve() -> None:
    bank_home()
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()  # noqa: S104 — only on the UAT network


def healthy() -> bool:
    """Whether the server answers on its port — a request without a password is refused 401, so the server is up and
    deciding. The container's health check (``health``): the image's own checks the backend of NEX Studio Visual, which
    does not run here, and the bank stood „unhealthy“ (31.12.2026, 6.13.0)."""
    connection = http.client.HTTPConnection("127.0.0.1", PORT, timeout=HEALTH_SECONDS)
    try:
        connection.request("PROPFIND", "/", headers={"Depth": "0"})
        return connection.getresponse().status == 401
    except OSError:
        return False
    finally:
        connection.close()


def main(argv: list[str]) -> int:
    command, *args = argv or ["serve"]
    try:
        if command == "serve":
            serve()
        elif command == "health" and not args:
            return 0 if healthy() else 1
        elif command == "keys" and len(args) == 1:
            print(json.dumps(keys_for(args[0])))
        elif command == "put" and len(args) == 3:
            print(json.dumps({"path": put_statement(args[0], args[1], args[2], sys.stdin.buffer.read())}))
        elif command == "sign" and len(args) == 1:
            print(json.dumps({"signed": sign(args[0])}))
        else:
            print("usage: serve | health | keys <user> | put <user> <folder> <name> | sign <user>", file=sys.stderr)
            return 2
    except (Unknown, RuntimeError) as exc:
        print(f"uat-bank: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
