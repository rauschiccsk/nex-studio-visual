"""The cockpit's one door to Plane, the ICC ticket register (DEV-117).

**Why.** Director 14.10.2026: Poradca, the Zásobník and a „Plane tikety" tab are to found and show tickets in Plane.
Until now only the Dedos wrote there, through their gate (``/opt/dedo/nastroje/icc_ticket.py``), which reads every
write back and says whether it holds. The cockpit writes the same way, through this one module:

* **its own identity** — a Plane account of its own with its own API key (``PLANE_API_TOKEN``), never a Dedo's key
  and never a person's account. The key's own rate limit (429) is the cockpit's, so it takes nothing from the Dedos;
* **every write read back** — what the person is told is what Plane returned, not what was sent;
* **429 is not retried in a loop** — what the caller does with it is its own (DEV-1384: a move of a version's ticket
  is finished later by the Plane-follow loop, :mod:`backend.services.plane_followups`);
* **one budget per key** (DEV-1384) — every gateway of the process takes its requests from the key's window as Plane
  counts it (:class:`_Budget`), and what a register is made of is read once for all of them (:class:`_Register`);
* **a project's tickets live in the DEV register under the module named after the application** (rule
  „Vývoj patrí do DEV, s modulom aplikácie"); a missing module is created.

DEV-218: a ticket is also read by its identifier („DEV-186“) — the one the agent asks for. Only a ticket of the DEV
register: Director 24.10.2026 „Úplne všetko čo sa týka vývojových prác majú by zachytené v tiketoch DEV. Preto v zadaní
nikde nemá byť iný tiket uvedený ako DEV.“ A ticket of another register is said to need taking over into DEV.

Synchronous (``httpx.Client``); callers in async code run it through ``run_blocking``.
"""

from __future__ import annotations

import hashlib
import html
import re
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Any, Callable, Optional

import httpx

from backend.config.settings import settings
from backend.core.test_seam import for_tests

#: The Plane state a new ticket gets unless told otherwise — work nobody has started (rule „Todo je nezačatá práca").
DEFAULT_STATE = "Todo"

#: What a caller hears when Plane answered 429, or when the key's window has no room within the wait a request may
#: take (DEV-1384) — the same sentence, so both are handled alike.
BUSY = "Plane je práve preťažený (príliš veľa požiadaviek) — skús to o chvíľu znova."


class PlaneError(Exception):
    """A sentence for the person: what went wrong with Plane and what to do about it."""


class PlaneMismatch(PlaneError):
    """Plane accepted a write but reads back something else — the write is not to be reported as done."""


class PlaneThrottled(PlaneError):
    """Plane answered 429 — too many requests on this key; a later try goes through (DEV-935)."""


class PlaneNotFound(PlaneError):
    """Plane answered 404 — what was asked for is not there."""


#: A ticket's identifier as the registers write it: the register's identifier, a dash, the number („DEV-186“).
TICKET_IDENTIFIER = re.compile(r"([A-Za-z][A-Za-z0-9]{0,11})-(\d{1,7})")


def ticket_identifier(identifier: str, register: str) -> str:
    """``identifier`` as ``register`` writes it („dev-186“ → „DEV-186“) — else :class:`PlaneError` with the sentence:
    not a ticket's number, or a ticket of another register, whose content belongs taken over into ``register``."""
    wanted = identifier.strip()
    match = TICKET_IDENTIFIER.fullmatch(wanted)
    own = register.upper()
    if not match:
        raise PlaneError(f"„{wanted}“ nie je číslo tiketu — napíš ho tak, ako ho píše Plane, napríklad {own}-186.")
    prefix, number = match.group(1).upper(), int(match.group(2))
    if prefix != own:
        raise PlaneError(
            f"Vývojová práca sa vedie v tiketoch {own} — tiket {prefix}-{number} NEX Studio Visual nečíta, jeho obsah "
            f"treba prevziať do tiketu {own}."
        )
    return f"{own}-{number}"


@dataclass(frozen=True)
class TicketRef:
    id: str
    sequence_id: int
    identifier: str
    url: str


def _whole(value: Optional[str]) -> Optional[int]:
    try:
        return int(value) if value is not None else None
    except ValueError:
        return None


class _Budget:
    """DEV-1384 — the requests of one Plane key in this process, against the window Plane keeps for the key.

    Plane lets a key send a number of requests in a sliding window (``API_KEY_RATE_LIMIT`` on MAGER — measured
    02.01.2027: 100 a minute) and says in every answer how many are left (``X-RateLimit-Remaining``). 02.01.2027 the
    founding of NEX Team Calendar 0.5.1 with 7 tickets came right after the 7 marks on „Nová verzia“ and Plane answered
    429 thirteen times: every gateway sent as fast as it could, not knowing the others. Now a request waits for room in
    the window. The size of the window is learned from Plane's answers, not written here, so it follows Plane when its
    limit changes; until Plane said it, nothing waits. A run in the background takes at most its share of the window
    (``share``), so a person's request still finds room.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        #: When each request of the key still in the window went (``time.monotonic``), oldest first.
        self._sent: deque[float] = deque()
        #: How many requests Plane lets the key send in a window — ``None`` until an answer said it.
        self.limit: Optional[int] = None
        #: Plane answered 429: nothing goes before this moment (its ``Retry-After``).
        self._closed_until = 0.0

    def take(self, share: float) -> float:
        """Wait for room for one request and count it — the moment it goes. Raises :class:`PlaneThrottled` without
        sending when no room comes within ``settings.plane_budget_wait_seconds``."""
        window = settings.plane_rate_window_seconds
        deadline = time.monotonic() + settings.plane_budget_wait_seconds
        while True:
            with self._lock:
                now = time.monotonic()
                while self._sent and self._sent[0] <= now - window:
                    self._sent.popleft()
                allowed = None if self.limit is None else max(1, int(self.limit * share))
                if now >= self._closed_until and (allowed is None or len(self._sent) < allowed):
                    self._sent.append(now)
                    return now
                free_at = self._closed_until
                if allowed is not None and len(self._sent) >= allowed:
                    # Room comes when enough of the oldest requests have left the window.
                    free_at = max(free_at, self._sent[len(self._sent) - allowed] + window)
            if free_at > deadline:
                raise PlaneThrottled(BUSY)
            time.sleep(max(free_at - now, 0.01))

    def note(self, sent_at: float, response: httpx.Response) -> None:
        """What Plane's answer to the request sent at *sent_at* says of the key's window."""
        remaining = _whole(response.headers.get("x-ratelimit-remaining"))
        with self._lock:
            if remaining is not None:
                # Plane counted this request and every one of the key still in its window. Of this process it counted
                # those sent up to this one — the later ones are still on their way. Another process under the same
                # key makes the window look smaller than it is, never larger.
                self.limit = remaining + sum(1 for t in self._sent if t <= sent_at)
            if response.status_code == 429:
                window = settings.plane_rate_window_seconds
                wait = _whole(response.headers.get("retry-after"))
                self._closed_until = time.monotonic() + min(wait if wait is not None else window, window)


class _Register:
    """DEV-1384 — what a register is made of (the project, its columns, labels and modules) and the relations of its
    tickets as Plane last said them, shared by every gateway of this process.

    Every gateway read them anew: 7 marks on „Nová verzia“ read the project, the columns, the labels and the modules 7
    times each, and the relations of the first ticket 7 times (measured 02.01.2027: 63 requests). An answer is kept for
    ``settings.plane_vocabulary_seconds`` (the relations for ``settings.plane_relations_seconds``); what is looked for
    and not found in it is read anew before the gateway says it is not there, and the gateway's own change of a label or
    a module reads them anew, so a kept answer never founds a second label or module.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._read: dict[str, tuple[float, Any]] = {}

    def kept(self, key: str, seconds: float) -> Any:
        with self._lock:
            hit = self._read.get(key)
        if hit is not None and time.monotonic() - hit[0] < seconds:
            return hit[1]
        return None

    def keep(self, key: str, value: Any) -> Any:
        with self._lock:
            self._read[key] = (time.monotonic(), value)
        return value

    def drop(self, key: str) -> None:
        with self._lock:
            self._read.pop(key, None)


_budgets: dict[str, _Budget] = {}
_registers: dict[str, _Register] = {}
_shared_lock = threading.Lock()


def _shared(table: dict, factory: Callable[[], Any], *parts: str) -> Any:
    """The one object of *table* for these parts — the key's value is hashed, never kept as it is."""
    key = hashlib.sha256("\n".join(parts).encode()).hexdigest()
    with _shared_lock:
        if key not in table:
            table[key] = factory()
        return table[key]


@for_tests
def forget() -> None:
    """Drop every key's budget and every register's kept answers — for tests, so one test's Plane never answers
    another's."""
    with _shared_lock:
        _budgets.clear()
        _registers.clear()


def name_key(name: str) -> str:
    """A name as Plane compares it — case and spacing do not matter."""
    return " ".join((name or "").split()).casefold()


def text_to_html(text: str) -> str:
    """Plain text with blank-line paragraphs → the HTML Plane stores (``description_html``)."""
    paragraphs = [p for p in re.split(r"\n\s*\n", (text or "").strip()) if p.strip()]
    return "".join(f"<p>{html.escape(p).replace(chr(10), '<br>')}</p>" for p in paragraphs) or "<p></p>"


def _html_to_text(value: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", value or "")).split())


def html_to_paragraphs(value: str) -> str:
    """The HTML Plane stores → plain text with its paragraphs and line breaks kept (DEV-122: a ticket's text is a
    fast fix's directive, so its shape matters)."""
    text = re.sub(r"(?i)<br\s*/?>", "\n", value or "")
    text = re.sub(r"(?i)</(p|div|li|h[1-6])>", "\n\n", text)
    text = html.unescape(re.sub(r"<[^>]+>", "", text))
    lines = [" ".join(line.split()) for line in text.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


class PlaneGateway:
    """Reads and writes one Plane project (by its identifier, e.g. ``DEV``) under the cockpit's own identity."""

    def __init__(
        self,
        *,
        base_url: Optional[str] = None,
        token: Optional[str] = None,
        workspace: Optional[str] = None,
        project_identifier: Optional[str] = None,
        client: Optional[httpx.Client] = None,
        share: float = 1.0,
    ) -> None:
        """*share* — DEV-1384: the part of the key's window this gateway may fill, less than all of it for a run in the
        background over many tickets, so a person's request still finds room (``settings.plane_background_share``)."""
        self.base_url = (base_url if base_url is not None else settings.plane_url).rstrip("/")
        self._token = token if token is not None else settings.plane_api_token
        self.workspace = workspace or settings.plane_workspace
        self.project_identifier = project_identifier or settings.plane_dev_project
        self._client = client
        self._share = share
        self._budget: _Budget = _shared(_budgets, _Budget, self.base_url, self._token or "")
        self._register: _Register = _shared(
            _registers,
            _Register,
            self.base_url,
            self._token or "",
            self.workspace,
            self.project_identifier.upper(),
        )

    # --- transport ---------------------------------------------------------------------------------------------

    def _request(self, method: str, path: str, payload: Optional[dict] = None) -> Any:
        if not self.base_url or not self._token:
            raise PlaneError(
                "NEX Studio Visual nemá prístup do Plane — chýba adresa alebo kľúč "
                "(PLANE_URL, PLANE_API_TOKEN v nastavení NEX Studio Visual)."
            )
        url = f"{self.base_url}/api/v1/workspaces/{self.workspace}/{path.lstrip('/')}"
        sent_at = self._budget.take(self._share)
        client = self._client or httpx.Client(timeout=30)
        try:
            response = client.request(
                method, url, json=payload, headers={"X-Api-Key": self._token, "Content-Type": "application/json"}
            )
        except httpx.HTTPError as exc:
            raise PlaneError(f"Plane na {self.base_url} je nedostupný ({exc.__class__.__name__}).") from exc
        finally:
            if self._client is None:
                client.close()
        self._budget.note(sent_at, response)
        if response.status_code == 429:
            raise PlaneThrottled(BUSY)
        if response.status_code in (401, 403):
            raise PlaneError(
                "Plane prístup NEX Studio Visual odmietol — kľúč je neplatný, alebo účet NEX Studio Visual nie je "
                f"členom evidencie {self.project_identifier} ({response.status_code})."
            )
        if response.status_code >= 400:
            detail = ""
            try:
                body = response.json()
                detail = str(body.get("detail") or body.get("error") or body)[:200] if isinstance(body, dict) else ""
            except ValueError:
                detail = response.text[:200]
            refused = PlaneNotFound if response.status_code == 404 else PlaneError
            raise refused(f"Plane požiadavku odmietol: {response.status_code} {detail}".strip())
        if not response.content:
            return {}
        try:
            return response.json()
        except ValueError as exc:
            raise PlaneError("Plane odpovedal niečím, čo nie je JSON.") from exc

    @staticmethod
    def _results(body: Any) -> list[dict]:
        if isinstance(body, dict) and isinstance(body.get("results"), list):
            return body["results"]
        return body if isinstance(body, list) else []

    # --- the project and its vocabulary (DEV-1384: one reading for every gateway of the process, :class:`_Register`) --

    def _vocabulary(self, key: str, read: Callable[[], Any], *, fresh: bool = False) -> Any:
        if not fresh:
            kept = self._register.kept(key, settings.plane_vocabulary_seconds)
            if kept is not None:
                return kept
        return self._register.keep(key, read())

    def _forget_vocabulary(self) -> None:
        """A write Plane refused or kept otherwise may rest on a column or label that is no longer there."""
        for key in ("project", "states", "labels", "modules"):
            self._register.drop(key)

    def _mismatch(self, sentence: str) -> PlaneMismatch:
        self._forget_vocabulary()
        return PlaneMismatch(sentence)

    def project(self) -> dict:
        def read() -> dict:
            found = [
                p
                for p in self._results(self._request("GET", "projects/"))
                if (p.get("identifier") or "").upper() == self.project_identifier.upper()
            ]
            if not found:
                raise PlaneError(
                    f"Evidencia {self.project_identifier} v Plane nie je alebo ju účet NEX Studio Visual nevidí."
                )
            return found[0]

        return self._vocabulary("project", read)

    def _project_path(self, rest: str) -> str:
        return f"projects/{self.project()['id']}/{rest.lstrip('/')}"

    def _states(self, *, fresh: bool = False) -> list[dict]:
        return self._vocabulary(
            "states", lambda: self._results(self._request("GET", self._project_path("states/"))), fresh=fresh
        )

    def states(self) -> dict[str, str]:
        return {name_key(s["name"]): s["id"] for s in self._states()}

    def state_names(self) -> dict[str, tuple[str, str]]:
        """Every column by its id: ``(name, group)`` — the group (``completed``, ``cancelled``, …) says whether a
        ticket is closed, whatever the column is called (DEV-120)."""
        return {s["id"]: (s.get("name", ""), s.get("group", "")) for s in self._states()}

    def state_id(self, name: str) -> str:
        for fresh in (False, True):
            found = {name_key(s["name"]): s["id"] for s in self._states(fresh=fresh)}.get(name_key(name))
            if found:
                return found
        raise PlaneError(f"Evidencia {self.project_identifier} nemá stĺpec „{name}“.")

    def labels(self, *, fresh: bool = False) -> list[dict]:
        """The register's labels; *fresh* — read anew, not as kept (a label looked for and not found)."""
        return self._vocabulary(
            "labels", lambda: self._results(self._request("GET", self._project_path("labels/"))), fresh=fresh
        )

    def label_id(self, name: str) -> str:
        for fresh in (False, True):
            found = [lab["id"] for lab in self.labels(fresh=fresh) if name_key(lab.get("name", "")) == name_key(name)]
            if found:
                return found[0]
        raise PlaneError(f"Evidencia {self.project_identifier} nemá štítok „{name}“.")

    def ensure_label(self, name: str, *, color: str, parent: Optional[str] = None) -> str:
        """The id of the label ``name`` in the group ``parent`` (``None``: a group itself) — founded when missing and
        read back (DEV-935)."""

        def same(fresh: bool) -> list[dict]:
            return [
                lab
                for lab in self.labels(fresh=fresh)
                if name_key(lab.get("name", "")) == name_key(name) and (lab.get("parent") or None) == parent
            ]

        for fresh in (False, True):
            found = same(fresh)
            if found:
                return found[0]["id"]
        body: dict[str, Any] = {"name": name, "color": color}
        if parent:
            body["parent"] = parent
        self._request("POST", self._project_path("labels/"), body)
        founded = same(True)
        if len(founded) != 1:
            raise PlaneMismatch(f"Štítok „{name}“ sa v evidencii {self.project_identifier} po založení nenašiel.")
        return founded[0]["id"]

    def rename_label(self, label_id: str, name: str) -> None:
        """DEV-1346 — the label ``label_id`` is named ``name`` — every ticket that carries it shows the new name; read
        back."""
        self._request("PATCH", self._project_path(f"labels/{label_id}/"), {"name": name})
        if not any(
            lab["id"] == label_id and name_key(lab.get("name", "")) == name_key(name) for lab in self.labels(fresh=True)
        ):
            raise PlaneMismatch(f"Štítok „{name}“ sa v evidencii {self.project_identifier} po premenovaní nenašiel.")

    def delete_label(self, label_id: str) -> None:
        """Delete a label — Plane lets go of it on every ticket that carried it (DEV-935)."""
        self._request("DELETE", self._project_path(f"labels/{label_id}/"))
        self._register.drop("labels")

    def modules(self, *, fresh: bool = False) -> list[dict]:
        """Live modules — Plane deletes and archives softly, such a module is still listed but does not count."""
        listed = self._vocabulary(
            "modules", lambda: self._results(self._request("GET", self._project_path("modules/"))), fresh=fresh
        )
        return [m for m in listed if not m.get("archived_at") and not m.get("deleted_at")]

    def ensure_module(self, name: str) -> dict:
        """The module of an application — found by its name, created when it is missing, read back either way."""
        for fresh in (False, True):
            same = [m for m in self.modules(fresh=fresh) if name_key(m.get("name", "")) == name_key(name)]
            if len(same) > 1:
                raise PlaneError(f"V evidencii {self.project_identifier} sú dva moduly „{name}“ — treba ich zlúčiť.")
            if same:
                return same[0]
        self._request("POST", self._project_path("modules/"), {"name": name})
        created = [m for m in self.modules(fresh=True) if name_key(m.get("name", "")) == name_key(name)]
        if len(created) != 1:
            raise PlaneMismatch(f"Modul „{name}“ sa v evidencii {self.project_identifier} po založení nenašiel.")
        return created[0]

    # --- tickets -----------------------------------------------------------------------------------------------

    def ticket_url(self, issue: dict) -> str:
        return f"{self.base_url}/{self.workspace}/projects/{self.project()['id']}/issues/{issue['id']}"

    def _ref(self, issue: dict) -> TicketRef:
        return TicketRef(
            id=issue["id"],
            sequence_id=int(issue.get("sequence_id") or 0),
            identifier=f"{self.project()['identifier']}-{issue.get('sequence_id')}",
            url=self.ticket_url(issue),
        )

    def _known(self, issues: list[dict]) -> list[dict]:
        """DEV-1384 — a ticket that names a column or a label the kept vocabulary does not know says it is old: the
        next look at the columns or labels reads them anew. Whoever maps a ticket's column or labels to names reads the
        ticket first."""
        states = self._register.kept("states", settings.plane_vocabulary_seconds)
        if states is not None:
            known = {s.get("id") for s in states}
            if any(i.get("state") and i["state"] not in known for i in issues):
                self._register.drop("states")
        labels = self._register.kept("labels", settings.plane_vocabulary_seconds)
        if labels is not None:
            known = {lab.get("id") for lab in labels}
            if any(label not in known for i in issues for label in (i.get("labels") or [])):
                self._register.drop("labels")
        return issues

    def module_tickets(self, module_id: str) -> list[dict]:
        """The live tickets of a module — Plane deletes and archives softly, such a ticket is not shown (DEV-120)."""
        return self._known(
            [
                issue
                for issue in self._results(
                    self._request("GET", self._project_path(f"modules/{module_id}/module-issues/"))
                )
                if not issue.get("deleted_at") and not issue.get("archived_at")
            ]
        )

    def find_module(self, module_id: str | None, name: str) -> dict | None:
        """A project's module without founding one — by the id it remembers, else by its name (DEV-120)."""
        for fresh in (False, True):
            live = self.modules(fresh=fresh)
            by_id = [m for m in live if module_id and m.get("id") == module_id]
            if by_id:
                return by_id[0]
            by_name = [m for m in live if name_key(m.get("name", "")) == name_key(name)]
            if len(by_name) > 1:
                raise PlaneError(f"V evidencii {self.project_identifier} sú dva moduly „{name}“ — treba ich zlúčiť.")
            if by_name:
                return by_name[0]
        return None

    def get_ticket(self, issue_id: str) -> dict:
        issue = self._request("GET", self._project_path(f"issues/{issue_id}/"))
        self._known([issue] if isinstance(issue, dict) else [])
        return issue

    def blocked_by(self, issue_id: str) -> list[str]:
        """DEV-1329 — the ids of the tickets this one depends on (Plane's relation „blocked by“, „Závisí od“).

        Plane answers the relations of a work item as lists per relation type (measured 01.01.2027: ``blocked_by``,
        ``blocking``, ``relates_to``, …); an entry is an id or an object carrying it. DEV-1384: kept for
        ``settings.plane_relations_seconds`` — „Nová verzia“ asks for those of every marked ticket at each mark."""
        kept = self._register.kept(f"relations:{issue_id}", settings.plane_relations_seconds)
        if kept is not None:
            return list(kept)
        body = self._request("GET", self._project_path(f"work-items/{issue_id}/relations/"))
        entries = body.get("blocked_by") if isinstance(body, dict) else None
        found = []
        for entry in entries or []:
            if isinstance(entry, dict):
                entry = entry.get("id") or entry.get("issue_id") or entry.get("related_issue")
            if isinstance(entry, str) and entry:
                found.append(entry)
        return list(self._register.keep(f"relations:{issue_id}", tuple(found)))

    def create_ticket(
        self,
        *,
        title: str,
        description: str,
        module: dict,
        labels: tuple[str, ...] = (),
        state: str = DEFAULT_STATE,
        assignee_ids: tuple[str, ...] = (),
    ) -> TicketRef:
        """Found a ticket in ``module`` (from :meth:`ensure_module` or :meth:`modules`) and read all of it back.

        Raises :class:`PlaneMismatch` when Plane keeps something else than was asked — the ticket then exists,
        and the sentence says what differs, so nobody reports it as written.
        """
        wanted_state = self.state_id(state)
        wanted_labels = sorted(self.label_id(name) for name in labels)
        created = self._request(
            "POST",
            self._project_path("issues/"),
            {
                "name": title,
                "description_html": text_to_html(description),
                "state": wanted_state,
                "labels": wanted_labels,
                "assignees": list(assignee_ids),
            },
        )
        if not created.get("id"):
            raise PlaneMismatch("Plane tiket nezaložil — odpoveď nenesie jeho identifikátor.")
        ref = self._ref(created)
        self._request("POST", self._project_path(f"modules/{module['id']}/module-issues/"), {"issues": [ref.id]})

        back = self.get_ticket(ref.id)
        differs: list[str] = []
        if back.get("name") != title:
            differs.append("názov")
        if back.get("state") != wanted_state:
            differs.append("stĺpec")
        if sorted(back.get("labels") or []) != wanted_labels:
            differs.append("štítky")
        if sorted(back.get("assignees") or []) != sorted(assignee_ids):
            differs.append("pridelenie")
        if _html_to_text(back.get("description_html", "")) != _html_to_text(text_to_html(description)):
            differs.append("popis")
        in_module = self._results(self._request("GET", self._project_path(f"modules/{module['id']}/module-issues/")))
        if not any((i.get("id") or i.get("issue")) == ref.id for i in in_module):
            differs.append(f"modul {module.get('name')}")
        if differs:
            raise PlaneMismatch(
                f"Tiket {ref.identifier} vznikol, ale Plane drží iné než sa zapisovalo: {', '.join(differs)}."
            )
        return ref

    def comment(self, issue_id: str, text: str) -> None:
        """Add a comment and read it back among the ticket's comments."""
        body = text_to_html(text)
        self._request("POST", self._project_path(f"issues/{issue_id}/comments/"), {"comment_html": body})
        comments = self._results(self._request("GET", self._project_path(f"issues/{issue_id}/comments/")))
        if not any(_html_to_text(c.get("comment_html", "")) == _html_to_text(body) for c in comments):
            raise PlaneMismatch("Komentár sa po zápise medzi komentármi tiketu nenašiel.")

    def comment_texts(self, issue_id: str) -> list[str]:
        """DEV-1384 — the ticket's live comments as plain text, oldest first."""
        comments = [
            c
            for c in self._results(self._request("GET", self._project_path(f"issues/{issue_id}/comments/")))
            if not c.get("deleted_at")
        ]
        return [
            _html_to_text(c.get("comment_html", "")) for c in sorted(comments, key=lambda c: c.get("created_at") or "")
        ]

    def set_description(self, issue_id: str, text: str) -> None:
        """DEV-1270 — the ticket's text, all of it, read back: a ticket „Chýba príprava v UAT“ lists every card of its
        installation and version, and its text is what the fast fix gets (DEV-122)."""
        body = text_to_html(text)
        self._request("PATCH", self._project_path(f"issues/{issue_id}/"), {"description_html": body})
        if _html_to_text(self.get_ticket(issue_id).get("description_html", "")) != _html_to_text(body):
            raise PlaneMismatch("Text tiketu sa v Plane nezmenil.")

    def set_labels(self, issue_id: str, label_ids: list[str]) -> None:
        """The ticket's labels, all of them — Plane replaces the whole set — read back (DEV-935)."""
        self.update(issue_id, labels=label_ids)

    def set_state(self, issue_id: str, state: str) -> None:
        self.update(issue_id, state=state)

    def update(self, issue_id: str, *, state: Optional[str] = None, labels: Optional[list[str]] = None) -> dict:
        """DEV-1384 — the ticket's column and its labels (all of them — Plane replaces the whole set) in one write, read
        back together; the ticket as Plane keeps it after. A move of a version's ticket wrote them one by one, each read
        back, and read the ticket once more between them — five requests where two do."""
        wanted: dict[str, Any] = {}
        if state is not None:
            wanted["state"] = self.state_id(state)
        if labels is not None:
            wanted["labels"] = sorted(set(labels))
        try:
            self._request("PATCH", self._project_path(f"issues/{issue_id}/"), wanted)
        except PlaneThrottled:
            raise
        except PlaneError:
            self._forget_vocabulary()
            raise
        back = self.get_ticket(issue_id)
        if state is not None and back.get("state") != wanted["state"]:
            raise self._mismatch(f"Tiket sa do stĺpca „{state}“ neposunul.")
        if labels is not None and sorted(back.get("labels") or []) != wanted["labels"]:
            raise self._mismatch("Štítky tiketu sa v Plane nezmenili.")
        return back

    # --- a ticket of this register by its identifier (DEV-218) ------------------------------------------------------

    def member_names(self) -> dict[str, str]:
        """The people of the workspace by their id → the name they go by (first and last name, else the display one)."""
        names = {}
        for m in self._results(self._request("GET", "members/")):
            full = " ".join(p for p in (m.get("first_name"), m.get("last_name")) if p)
            names[m.get("id", "")] = full or m.get("display_name") or ""
        return names

    def ticket_by_identifier(self, identifier: str) -> tuple[dict, list[dict]]:
        """``(ticket, its live comments oldest first)`` of the ticket ``identifier`` of this register (``DEV-186``).

        Raises :class:`PlaneError` with the sentence for a person: not this register's ticket
        (:func:`ticket_identifier`), not there, or deleted. Plane refuses an identifier in small letters (measured
        24.10.2026) — it is sent in capitals."""
        ident = ticket_identifier(identifier, self.project_identifier)
        try:
            issue = self._request("GET", f"issues/{ident}/")
        except PlaneNotFound as exc:
            raise PlaneError(f"Tiket {ident} v Plane nie je.") from exc
        if issue.get("deleted_at"):
            raise PlaneError(f"Tiket {ident} je v Plane zmazaný.")
        comments = [
            c
            for c in self._results(self._request("GET", self._project_path(f"issues/{issue['id']}/comments/")))
            if not c.get("deleted_at")
        ]
        return issue, sorted(comments, key=lambda c: c.get("created_at") or "")

    def who_am_i(self) -> str:
        """The e-mail of the account the key belongs to — proves which identity the cockpit writes under."""
        url = f"{self.base_url}/api/v1/users/me/"
        client = self._client or httpx.Client(timeout=30)
        try:
            response = client.get(url, headers={"X-Api-Key": self._token or ""})
        except httpx.HTTPError as exc:
            raise PlaneError(f"Plane na {self.base_url} je nedostupný ({exc.__class__.__name__}).") from exc
        finally:
            if self._client is None:
                client.close()
        if response.status_code != 200:
            raise PlaneError(f"Plane kľúč NEX Studio Visual neuznal ({response.status_code}).")
        return str(response.json().get("email") or "bez mena")
