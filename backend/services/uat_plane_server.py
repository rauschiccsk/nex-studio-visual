"""The test Plane of UAT (DEV-1304) — the program that runs in its own container and answers an app in UAT as Plane's
REST API ``/api/v1/`` does, in the part the apps use; it never reaches a real Plane.

31.12.2026 five cards of Chat Desk 0.2.1 at the customer Tibor stayed „Pre človeka“: Tester's account had no connection
to Plane (address, workspace, project, API key), and test tickets must never land in a real register. The Director, on
the proposal of a test Plane of NEX Studio Visual's own, like the test bank of UAT — it works on any company's server,
needs no key from anyone and keeps the real registers clean: „Súhlasím“.

What Plane is, as the apps talk to it (Chat Desk ``app/plane/client.py``): ``X-Api-Key`` in the header; the projects of
a workspace, a project's states and labels, its issues (a list, one by its id or by its key ``SKUS-3``, a new one, a
change of its state, name or labels) and an issue's comments. So this Plane:

* gives each installation of UAT a workspace of its own (:func:`workspace`) — its slug the installation's name, one
  project (``SKUS``, „Skúšky UAT“) with Plane's five states and two labels, and a key that opens only it;
* refuses a request without a known key (401) and answers a workspace the key does not open as one that does not exist
  (404), as an app tells a wrong key from a wrong workspace;
* keeps what the app writes — issues get the project's next number, comments their time — and gives it back as Plane
  does, lists in Plane's pages (``results`` and the cursor);
* gives NEX Studio Visual the whole workspace (:func:`read`), so Tester checks what the app really wrote.

NEX Studio Visual (:mod:`backend.services.uat_plane`) starts the container and asks it by ``docker exec``:
``workspace <slug>`` (the installation's connection: workspace, project, key) and ``read <slug>`` (everything in it).
Only the standard library; nothing it logs carries a key.
"""

from __future__ import annotations

import fcntl
import hashlib
import http.client
import json
import os
import re
import secrets
import sys
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from html import unescape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Iterator, Optional
from urllib.parse import parse_qs, urlsplit

#: Where the test Plane keeps everything — its Docker volume. The values come from NEX Studio Visual's settings through
#: the container's environment (:func:`backend.services.uat_plane._start_args`).
DATA = Path(os.environ.get("UAT_PLANE_DATA", "/data"))
PORT = int(os.environ.get("UAT_PLANE_PORT", "8080"))
PROJECT_IDENTIFIER = os.environ.get("UAT_PLANE_PROJECT", "SKUS")
PROJECT_NAME = os.environ.get("UAT_PLANE_PROJECT_NAME", "Skúšky UAT")

#: A workspace's slug — an installation of an app in UAT (:func:`backend.services.uat_plane.workspace_for`).
SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,79}")
#: Plane's states of a new project: (name, group, colour); a new issue starts in the first.
STATES = (
    ("Backlog", "backlog", "#A3A3A3"),
    ("Todo", "unstarted", "#3A3A3A"),
    ("In Progress", "started", "#F59E0B"),
    ("Done", "completed", "#16A34A"),
    ("Cancelled", "cancelled", "#EF4444"),
)
LABELS = (("Bug", "#EF4444"), ("Task", "#3B82F6"))
PRIORITIES = ("urgent", "high", "medium", "low", "none")
#: The person every key of the test Plane belongs to.
MEMBER = {"first_name": "Tester", "last_name": "UAT", "display_name": "tester-uat", "email": "tester@uat.invalid"}
#: Plane's page of a list: at most this many, ``per_page`` asks for fewer.
PAGE_MOST = 100
#: The largest body the test Plane takes.
MOST_BYTES = 2 * 1024 * 1024
#: How long the health check of the container waits for the server's answer.
HEALTH_SECONDS = 5
#: What an issue's fields may be changed to — the rest of a body is ignored, as Plane ignores fields it does not know.
_CHANGEABLE = ("name", "description_html", "state", "priority", "labels", "assignees", "target_date", "start_date")
_KEY_OF_ISSUE = re.compile(r"([A-Za-z][A-Za-z0-9]{0,11})-(\d{1,9})")


class Unknown(Exception):
    """A workspace the test Plane does not keep, or a slug that cannot be one."""


class Invalid(Exception):
    """A body the test Plane refuses (400): the field and what is wrong with it, as Plane says it."""

    def __init__(self, field: str, words: str) -> None:
        super().__init__(f"{field}: {words}")
        self.field, self.words = field, words


# --- the store -------------------------------------------------------------------------------------------------------


def now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _new_id() -> str:
    return str(uuid.uuid4())


def _path(slug: str) -> Path:
    if not SLUG.fullmatch(slug):
        raise Unknown(slug)
    return DATA / "workspaces" / f"{slug}.json"


def _key_path(key: str) -> Path:
    return DATA / "keys" / hashlib.sha256(key.encode("utf-8")).hexdigest()


@contextmanager
def _locked() -> Iterator[None]:
    """One writer at a time — the server's threads and NEX Studio Visual's ``docker exec`` never lose each other's
    change."""
    DATA.mkdir(parents=True, exist_ok=True)
    with open(DATA / ".lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def _load(slug: str) -> dict:
    path = _path(slug)
    if not path.is_file():
        raise Unknown(slug)
    return json.loads(path.read_text(encoding="utf-8"))


def _save(store: dict) -> None:
    path = _path(store["workspace"]["slug"])
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = path.with_suffix(".tmp")
    fresh.write_text(json.dumps(store, ensure_ascii=False), encoding="utf-8")
    fresh.replace(path)


def _seeded(slug: str) -> dict:
    """A new workspace as Plane makes a new project: its states, two labels and the one member."""
    at = now()
    workspace_id, project_id, member_id = _new_id(), _new_id(), _new_id()
    common = {"workspace": workspace_id, "project": project_id, "created_at": at, "updated_at": at}
    states = [
        {"id": _new_id(), "name": name, "group": group, "color": color, "sequence": (n + 1) * 15000.0,
         "default": n == 0, **common}
        for n, (name, group, color) in enumerate(STATES)
    ]  # fmt: skip
    labels = [{"id": _new_id(), "name": name, "color": color, "parent": None, **common} for name, color in LABELS]
    return {
        "workspace": {"id": workspace_id, "slug": slug, "name": slug},
        "member": {"id": member_id, **MEMBER},
        "project": {
            "id": project_id,
            "identifier": PROJECT_IDENTIFIER,
            "name": PROJECT_NAME,
            "description": "Projekt skúšobného Plane UAT — tikety, ktoré tu aplikácia založí, nikdy neodídu do "
            "skutočného Plane.",
            "workspace": workspace_id,
            "created_at": at,
            "updated_at": at,
        },
        "states": states,
        "labels": labels,
        "issues": [],
        "comments": [],
        "next_sequence": 1,
        "key": "",
    }


def workspace(slug: str) -> dict[str, str]:
    """The connection of an installation: its workspace, the project and the key that opens it — made on the first
    call, the same on every later one, so the installation keeps its tickets."""
    path = _path(slug)
    with _locked():
        store = _load(slug) if path.is_file() else _seeded(slug)
        if not store["key"]:
            store["key"] = f"plane_api_{secrets.token_hex(16)}"
            _save(store)
            key_file = _key_path(store["key"])
            key_file.parent.mkdir(parents=True, exist_ok=True)
            key_file.write_text(slug, encoding="utf-8")
    return {"workspace": slug, "project": store["project"]["identifier"], "api_key": store["key"]}


def slug_of_key(key: str) -> Optional[str]:
    """The workspace a key opens; ``None`` for a key the test Plane never gave."""
    if not key or len(key) > 200:
        return None
    path = _key_path(key)
    return path.read_text(encoding="utf-8").strip() if path.is_file() else None


#: Where Plane's HTML breaks a line: a paragraph, an item, a heading.
_BLOCK = re.compile(r"<(?:p|div|li|br|h[1-6]|tr|pre|blockquote)\b[^>]*>", re.IGNORECASE)
_TAG = re.compile(r"<[^>]*>")


def text_of(html: Optional[str]) -> str:
    """The text of Plane's HTML, a paragraph or an item a line."""
    text = unescape(_TAG.sub("", _BLOCK.sub("\n", html or "")))
    return "\n".join(line.strip() for line in text.splitlines() if line.strip())


def read(slug: str) -> dict:
    """Everything in a workspace, as Tester checks it: the project, its states and labels, and each issue with its key,
    state, labels and comments — names, not ids; text, not HTML."""
    store = _load(slug)
    states = {s["id"]: s["name"] for s in store["states"]}
    labels = {label["id"]: label["name"] for label in store["labels"]}
    identifier = store["project"]["identifier"]
    return {
        "workspace": slug,
        "project": identifier,
        "states": [s["name"] for s in store["states"]],
        "labels": [label["name"] for label in store["labels"]],
        "issues": [
            {
                "key": f"{identifier}-{issue['sequence_id']}",
                "name": issue["name"],
                "state": states.get(issue["state"], ""),
                "priority": issue["priority"],
                "labels": [labels[i] for i in issue["labels"] if i in labels],
                "description": text_of(issue["description_html"]),
                "created_at": issue["created_at"],
                "comments": [
                    {"text": text_of(c["comment_html"]), "created_at": c["created_at"]}
                    for c in store["comments"]
                    if c["issue"] == issue["id"]
                ],
            }
            for issue in store["issues"]
        ],
    }


# --- what the API does ---------------------------------------------------------------------------------------------


def _ids(store: dict, kind: str) -> set[str]:
    return {item["id"] for item in store[kind]}


def _issue_fields(store: dict, body: dict, *, new: bool) -> dict:
    """What a body sets on an issue, checked as Plane checks it."""
    if not isinstance(body, dict):
        raise Invalid("non_field_errors", "Invalid data. Expected a dictionary.")
    fields = {k: body[k] for k in _CHANGEABLE if k in body}
    if new or "name" in fields:
        name = fields.get("name")
        if not isinstance(name, str) or not name.strip():
            raise Invalid("name", "This field is required." if new and name is None else "This field may not be blank.")
        if len(name) > 255:
            raise Invalid("name", "Ensure this field has no more than 255 characters.")
    if "state" in fields and fields["state"] not in _ids(store, "states"):
        raise Invalid("state", "Invalid state.")
    if "priority" in fields and fields["priority"] not in PRIORITIES:
        raise Invalid("priority", f'"{fields["priority"]}" is not a valid choice.')
    if "labels" in fields:
        if not isinstance(fields["labels"], list) or not set(map(str, fields["labels"])) <= _ids(store, "labels"):
            raise Invalid("labels", "Invalid label.")
        fields["labels"] = [str(i) for i in dict.fromkeys(fields["labels"])]
    if "assignees" in fields:
        member = store["member"]["id"]
        if not isinstance(fields["assignees"], list) or any(str(a) != member for a in fields["assignees"]):
            raise Invalid("assignees", "Invalid assignee.")
    if "description_html" in fields and not isinstance(fields["description_html"], str):
        raise Invalid("description_html", "Not a valid string.")
    return fields


def _shown(store: dict, issue: dict) -> dict:
    """An issue as Plane gives it."""
    return {
        **issue,
        "description_stripped": text_of(issue["description_html"]),
        "project": store["project"]["id"],
        "workspace": store["workspace"]["id"],
    }


def create_issue(store: dict, body: dict) -> dict:
    fields = _issue_fields(store, body, new=True)
    at = now()
    issue = {
        "id": _new_id(),
        "sequence_id": store["next_sequence"],
        "name": fields["name"].strip(),
        "description_html": fields.get("description_html") or "<p></p>",
        "state": fields.get("state") or next(s["id"] for s in store["states"] if s["default"]),
        "priority": fields.get("priority") or "none",
        "labels": fields.get("labels", []),
        "assignees": [str(a) for a in fields.get("assignees", [])],
        "target_date": fields.get("target_date"),
        "start_date": fields.get("start_date"),
        "created_at": at,
        "updated_at": at,
        "completed_at": None,
        "created_by": store["member"]["id"],
    }
    store["next_sequence"] += 1
    store["issues"].append(issue)
    return issue


def change_issue(store: dict, issue: dict, body: dict) -> dict:
    fields = _issue_fields(store, body, new=False)
    issue.update(fields)
    if "name" in fields:
        issue["name"] = fields["name"].strip()
    completed = {s["id"] for s in store["states"] if s["group"] == "completed"}
    issue["completed_at"] = (issue["completed_at"] or now()) if issue["state"] in completed else None
    issue["updated_at"] = now()
    return issue


def add_comment(store: dict, issue: dict, body: dict) -> dict:
    html = body.get("comment_html") if isinstance(body, dict) else None
    if not isinstance(html, str) or not text_of(html):
        raise Invalid("comment_html", "This field is required.")
    at = now()
    comment = {
        "id": _new_id(),
        "comment_html": html,
        "comment_stripped": text_of(html),
        "issue": issue["id"],
        "project": store["project"]["id"],
        "workspace": store["workspace"]["id"],
        "actor": store["member"]["id"],
        "created_at": at,
        "updated_at": at,
    }
    store["comments"].append(comment)
    return comment


def add_label(store: dict, body: dict) -> dict:
    name = body.get("name") if isinstance(body, dict) else None
    if not isinstance(name, str) or not name.strip():
        raise Invalid("name", "This field is required.")
    if any(label["name"].casefold() == name.strip().casefold() for label in store["labels"]):
        raise Invalid("name", "Label with the same name already exists in the project")
    at = now()
    label = {
        "id": _new_id(),
        "name": name.strip(),
        "color": str(body.get("color") or "#6B7280"),
        "parent": None,
        "workspace": store["workspace"]["id"],
        "project": store["project"]["id"],
        "created_at": at,
        "updated_at": at,
    }
    store["labels"].append(label)
    return label


def page(items: list, query: dict[str, list[str]]) -> dict:
    """A list in Plane's pages: ``per_page`` (at most 100) and the cursor ``<per page>:<page>:0``."""
    try:
        per_page = max(1, min(PAGE_MOST, int(query.get("per_page", [PAGE_MOST])[0])))
    except ValueError:
        per_page = PAGE_MOST
    try:
        number = max(0, int(query.get("cursor", [f"{per_page}:0:0"])[0].split(":")[1]))
    except (ValueError, IndexError):
        number = 0
    chunk = items[number * per_page : (number + 1) * per_page]
    pages = max(1, -(-len(items) // per_page))
    return {
        "grouped_by": None,
        "sub_grouped_by": None,
        "total_count": len(items),
        "next_cursor": f"{per_page}:{number + 1}:0",
        "prev_cursor": f"{per_page}:{max(number - 1, 0)}:0",
        "next_page_results": number + 1 < pages,
        "prev_page_results": number > 0,
        "count": len(chunk),
        "total_pages": pages,
        "total_results": len(items),
        "extra_stats": None,
        "results": chunk,
    }


def answer(slug: str, method: str, parts: list[str], query: dict[str, list[str]], body: Any) -> tuple[int, Any]:
    """The answer to one request of the API in the workspace *slug* the key opens: ``(status, JSON)``. *parts* are the
    path's parts after ``/api/v1/``."""
    if parts == ["users", "me"] and method == "GET":
        return 200, _load(slug)["member"]
    if len(parts) < 2 or parts[0] != "workspaces" or parts[1] != slug:
        return 404, {"error": "Workspace does not exist"}
    rest = ["issues" if p == "work-items" else p for p in parts[2:]]  # Plane's newer name of the same thing
    with _locked():
        store = _load(slug)
        status, result, changed = _route(store, method, rest, query, body)
        if changed:
            _save(store)
    return status, result


def _route(store: dict, method: str, rest: list[str], query: dict, body: Any) -> tuple[int, Any, bool]:
    project = store["project"]
    not_found = (404, {"error": "The requested resource does not exist."}, False)
    if rest == ["members"] and method == "GET":
        return 200, [store["member"]], False
    if rest == ["projects"] and method == "GET":
        return 200, page([project], query), False
    if len(rest) == 2 and rest[0] == "issues" and method == "GET":
        found = _KEY_OF_ISSUE.fullmatch(rest[1])
        if not found or found.group(1).upper() != project["identifier"]:
            return not_found
        issue = next((i for i in store["issues"] if i["sequence_id"] == int(found.group(2))), None)
        return (200, _shown(store, issue), False) if issue else not_found
    if len(rest) < 2 or rest[0] != "projects" or rest[1] != project["id"]:
        return not_found
    inner = rest[2:]
    if not inner and method == "GET":
        return 200, project, False
    if inner == ["members"] and method == "GET":
        return 200, [store["member"]], False
    if inner == ["states"] and method == "GET":
        return 200, page(store["states"], query), False
    if inner == ["labels"] and method == "GET":
        return 200, page(store["labels"], query), False
    if inner == ["labels"] and method == "POST":
        return 201, add_label(store, body), True
    if inner == ["issues"] and method == "GET":
        issues = sorted(store["issues"], key=lambda i: i["created_at"], reverse=True)
        number = query.get("sequence_id", [""])[0]
        if number:
            issues = [i for i in issues if str(i["sequence_id"]) == number]
        return 200, page([_shown(store, i) for i in issues], query), False
    if inner == ["issues"] and method == "POST":
        return 201, _shown(store, create_issue(store, body)), True
    if len(inner) >= 2 and inner[0] == "issues":
        issue = next((i for i in store["issues"] if i["id"] == inner[1]), None)
        if issue is None:
            return not_found
        if len(inner) == 2 and method == "GET":
            return 200, _shown(store, issue), False
        if len(inner) == 2 and method == "PATCH":
            return 200, _shown(store, change_issue(store, issue, body)), True
        if len(inner) == 2 and method == "DELETE":
            store["issues"].remove(issue)
            store["comments"] = [c for c in store["comments"] if c["issue"] != issue["id"]]
            return 204, None, True
        if inner[2:] == ["comments"] and method == "GET":
            comments = [c for c in store["comments"] if c["issue"] == issue["id"]]
            return 200, page(comments, query), False
        if inner[2:] == ["comments"] and method == "POST":
            return 201, add_comment(store, issue, body), True
    return not_found


# --- HTTP ------------------------------------------------------------------------------------------------------------


class Handler(BaseHTTPRequestHandler):
    server_version = "UatPlane/1"

    def log_message(self, *args: object) -> None:  # nothing of a request is logged — it carries a key
        return None

    def _send(self, code: int, result: Any = None) -> None:
        body = b"" if code == 204 or result is None else json.dumps(result, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _handle(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        if length > MOST_BYTES:
            self._send(413, {"error": "Request body too large."})
            return
        raw = self.rfile.read(length) if length else b""
        split = urlsplit(self.path)
        parts = [p for p in split.path.split("/") if p]
        if parts[:2] != ["api", "v1"]:
            self._send(404, {"error": "Page not found."})
            return
        slug = slug_of_key(self.headers.get("X-Api-Key", "").strip())
        if slug is None:
            self._send(401, {"detail": "Authentication credentials were not provided."})
            return
        try:
            body = json.loads(raw) if raw else {}
        except ValueError:
            self._send(400, {"error": "JSON parse error"})
            return
        try:
            status, result = answer(slug, self.command, parts[2:], parse_qs(split.query), body)
        except Invalid as exc:
            self._send(400, {exc.field: [exc.words]})
            return
        except Unknown:
            self._send(404, {"error": "Workspace does not exist"})
            return
        self._send(status, result)

    do_GET = do_POST = do_PATCH = do_PUT = do_DELETE = _handle  # noqa: N815 — the methods' names are the HTTP verbs


def serve() -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()  # noqa: S104 — only on the UAT network


def healthy() -> bool:
    """Whether the server answers on its port — a request without a key is refused 401, so the server is up and
    deciding. The container's health check (``health``): the image's own checks the backend of NEX Studio Visual, which
    does not run here (the test bank stood „unhealthy“ for that, 31.12.2026)."""
    connection = http.client.HTTPConnection("127.0.0.1", PORT, timeout=HEALTH_SECONDS)
    try:
        connection.request("GET", "/api/v1/users/me/")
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
        elif command == "workspace" and len(args) == 1:
            print(json.dumps(workspace(args[0])))
        elif command == "read" and len(args) == 1:
            print(json.dumps(read(args[0]), ensure_ascii=False))
        else:
            print("usage: serve | health | workspace <slug> | read <slug>", file=sys.stderr)
            return 2
    except Unknown as exc:
        print(f"uat-plane: no workspace {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
