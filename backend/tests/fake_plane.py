"""Plane's API as far as the cockpit uses it, in memory.

Shared by the tests of every door to Plane (DEV-117, DEV-121). DEV-218: a ticket read by its identifier, as Plane
answers (measured 24.10.2026: a register the account is not a member of is 403, an identifier in small letters too, a
missing ticket 404), and the workspace's members.
"""

from __future__ import annotations

import itertools
import json
import time

import httpx

from backend.services.plane_gateway import PlaneGateway

KEY = "cockpit-key"
P = "/api/v1/workspaces/icc/projects/p1"


class FakePlane:
    """Plane's API as far as the cockpit uses it, in memory."""

    def __init__(
        self,
        *,
        status: int | None = None,
        drop_labels: bool = False,
        ignore_patch: bool = False,
        drop_comments: bool = False,
        fail_writes: int | None = None,
    ):
        self.status, self.drop_labels, self.ignore_patch = status, drop_labels, ignore_patch
        self.drop_comments = drop_comments
        #: Plane that reads but refuses every write with this status (a ticket read, but not moved).
        self.fail_writes = fail_writes
        #: DEV-1344 — Plane under a burst: once it has answered this many requests, it answers 429 to every other one.
        self.throttle_after: int | None = None
        #: DEV-1384 — the ``Retry-After`` Plane sends with its 429 (seconds): 0 — calm again at once.
        self.retry_after = 0
        #: DEV-1384 — Plane's limit of the key in its window of a minute, as Plane keeps it (measured 02.01.2027): every
        #: answer says how many are left (``X-RateLimit-Remaining``), one past it is 429 with ``Retry-After`` — when the
        #: oldest leaves. ``None``: no limit and no header. ``clock`` — the fake's time, a test may share it.
        self.limit: int | None = None
        self.clock = time.monotonic
        self._window: list[float] = []
        self.requests: list[httpx.Request] = []
        #: The status of every answer, in order (DEV-1384: how many Plane refused).
        self.answers: list[int] = []
        self.labels = [
            {"id": "l-task", "name": "Typ: Task"},
            {"id": "l-bug", "name": "Typ: Bug"},
            {"id": "l-andros", "name": "Zodpovedný: Andros Dedo"},
            {"id": "l-zoltan", "name": "Zodpovedný: Zoltán"},
            {"id": "l-fix", "name": "Druh práce: Oprava (BUG)"},
            {"id": "l-gift", "name": "Druh práce: Dar (GIFT)"},
            {"id": "l-change", "name": "Druh práce: Požiadavka (CHR)"},
        ]
        self.modules: list[dict] = []
        self.issues: dict[str, dict] = {}
        self.module_issues: dict[str, list[str]] = {}
        self.comments: dict[str, list[dict]] = {}
        self._seq = itertools.count(1)
        #: Every register the account sees — only of a member may it read the tickets.
        self.registers: list[dict] = [{"id": "p1", "identifier": "DEV", "is_member": True}]
        self.members: list[dict] = []
        #: DEV-1329 — the ids of the tickets each ticket depends on (Plane's relation „blocked by“).
        self.blocked_by: dict[str, list[str]] = {}

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        response = self._counted(request)
        self.answers.append(response.status_code)
        return response

    def _counted(self, request: httpx.Request) -> httpx.Response:
        if self.limit is None:
            return self._answer(request)
        now = self.clock()
        self._window = [t for t in self._window if t > now - 60]
        if len(self._window) >= self.limit:
            wait = int(self._window[0] + 60 - now) + 1
            return httpx.Response(429, json={"detail": "Request was throttled."}, headers={"Retry-After": str(wait)})
        self._window.append(now)
        response = self._answer(request)
        response.headers["X-RateLimit-Remaining"] = str(self.limit - len(self._window))
        return response

    def _answer(self, request: httpx.Request) -> httpx.Response:
        if self.throttle_after is not None and len(self.requests) > self.throttle_after:
            return self._throttled()
        if self.status == 429:
            return self._throttled()
        if self.status:
            return httpx.Response(self.status, json={"detail": "nope"})
        if self.fail_writes and request.method != "GET":
            if self.fail_writes == 429:
                return self._throttled()
            return httpx.Response(self.fail_writes, json={"detail": "nope"})
        path, method = request.url.path, request.method
        body = json.loads(request.content) if request.content else {}
        if path == "/api/v1/users/me/":
            return httpx.Response(200, json={"email": "nex-studio@icc.sk"})
        if path == "/api/v1/workspaces/icc/projects/":
            return httpx.Response(200, json={"results": self.registers})
        if path == "/api/v1/workspaces/icc/members/":
            return httpx.Response(200, json=self.members)
        if path.startswith("/api/v1/workspaces/icc/issues/"):
            return self._by_identifier(path.removeprefix("/api/v1/workspaces/icc/issues/").strip("/"))
        if path == f"{P}/states/":
            return httpx.Response(
                200,
                json={
                    "results": [
                        {"id": "s-todo", "name": "Todo", "group": "unstarted"},
                        {"id": "s-ip", "name": "In Progress", "group": "started"},
                        {"id": "s-review", "name": "In Review", "group": "started"},
                        {"id": "s-done", "name": "Done", "group": "completed"},
                        {"id": "s-cancelled", "name": "Cancelled", "group": "cancelled"},
                    ]
                },
            )
        if path == f"{P}/labels/":
            if method == "POST":
                # DEV-935: the cockpit founds the labels of its versions.
                label = {"id": f"l-new-{len(self.labels) + 1}", "name": body["name"], "parent": body.get("parent")}
                label["color"] = body.get("color")
                self.labels.append(label)
                return httpx.Response(201, json=label)
            return httpx.Response(200, json={"results": self.labels})
        if path.startswith(f"{P}/labels/") and method == "PATCH":
            # DEV-1346: a label renamed; Plane holds no two labels of one name in a project (read in Plane 1.3.1's
            # model: the constraint unique_project_name_when_not_deleted).
            label_id = path.removeprefix(f"{P}/labels/").strip("/")
            if any(lab["name"] == body.get("name") and lab["id"] != label_id for lab in self.labels):
                return httpx.Response(400, json={"detail": "Label with the same name already exists in the project"})
            label = next(lab for lab in self.labels if lab["id"] == label_id)
            if not self.ignore_patch:
                label.update(body)
            return httpx.Response(200, json=label)
        if path.startswith(f"{P}/labels/") and method == "DELETE":
            # Plane lets go of a deleted label on every ticket that carried it.
            label_id = path.removeprefix(f"{P}/labels/").strip("/")
            self.labels = [lab for lab in self.labels if lab["id"] != label_id]
            for issue in self.issues.values():
                issue["labels"] = [lab for lab in issue.get("labels") or [] if lab != label_id]
            return httpx.Response(204)
        if path == f"{P}/modules/":
            if method == "POST":
                self.modules.append({"id": f"m{len(self.modules) + 1}", "name": body["name"]})
                return httpx.Response(201, json=self.modules[-1])
            return httpx.Response(200, json={"results": self.modules})
        if path == f"{P}/issues/" and method == "POST":
            issue = {
                "id": f"i{len(self.issues) + 1}",
                "sequence_id": next(self._seq),
                "name": body["name"],
                "description_html": body["description_html"],
                "state": body["state"],
                "labels": [] if self.drop_labels else body["labels"],
                "assignees": body["assignees"],
                "updated_at": f"2026-10-15T08:{len(self.issues):02d}:00Z",
                "deleted_at": None,
                "archived_at": None,
            }
            self.issues[issue["id"]] = issue
            return httpx.Response(201, json=issue)
        parts = path.removeprefix(P + "/").strip("/").split("/")
        if parts[0] == "work-items" and parts[2:] == ["relations"]:
            # As Plane answers it (measured 01.01.2027): a list per relation type.
            relations = {kind: [] for kind in ("blocked_by", "blocking", "duplicate", "relates_to")}
            return httpx.Response(200, json={**relations, "blocked_by": self.blocked_by.get(parts[1], [])})
        if parts[0] == "issues" and len(parts) == 2:
            if method == "PATCH" and not self.ignore_patch:
                self.issues[parts[1]].update(body)
            return httpx.Response(200, json=self.issues[parts[1]])
        if parts[0] == "issues" and parts[2:] == ["comments"]:
            if method == "POST":
                if not self.drop_comments:
                    self.comments.setdefault(parts[1], []).append({"comment_html": body["comment_html"]})
                return httpx.Response(201, json={})
            return httpx.Response(200, json={"results": self.comments.get(parts[1], [])})
        if parts[0] == "modules" and parts[2:] == ["module-issues"]:
            if method == "POST":
                self.module_issues.setdefault(parts[1], []).extend(body["issues"])
                return httpx.Response(201, json={})
            # Plane returns the whole tickets of the module (measured 15.10.2026), soft-deleted ones included.
            return httpx.Response(
                200, json={"results": [self.issues.get(i, {"id": i}) for i in self.module_issues.get(parts[1], [])]}
            )
        return httpx.Response(404, json={"detail": f"unknown {method} {path}"})

    def _throttled(self) -> httpx.Response:
        return httpx.Response(
            429, json={"detail": "Request was throttled."}, headers={"Retry-After": str(self.retry_after)}
        )

    def _by_identifier(self, identifier: str) -> httpx.Response:
        prefix, _, number = identifier.rpartition("-")
        register = next((r for r in self.registers if r["identifier"] == prefix), None)
        if register is None or not register.get("is_member"):
            return httpx.Response(403, json={"detail": "You do not have permission to perform this action."})
        for issue in self.issues.values():
            if issue.get("project", "p1") == register["id"] and str(issue.get("sequence_id")) == number:
                return httpx.Response(200, json=issue)
        return httpx.Response(404, json={"detail": "The requested resource does not exist."})


def gateway_for(plane: FakePlane, token: str = KEY) -> PlaneGateway:
    client = httpx.Client(transport=httpx.MockTransport(plane.handler))
    return PlaneGateway(
        base_url="http://plane.test", token=token, workspace="icc", project_identifier="DEV", client=client
    )
