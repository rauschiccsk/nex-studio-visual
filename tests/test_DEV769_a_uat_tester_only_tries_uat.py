"""DEV-769 — a „UAT tester“ account tries UAT and records what it found, and nothing else.

16.12.2026 the Director wants all of UAT tried by Dedo now and by an agent of the cockpit later, and checks PROD
himself: „Chcel by som však aby sme opravili kokpit tak, aby si mohol plnohodnotne otestovať celý UAT.“ — on the
role: „Súhlasím, založ tikety a začni rolou UAT tester.“ The cockpit knew only the owner of a project and the
``admin`` account, so an account that tests would have had to be an admin, with PROD and the acceptance in its hands.

What these tests hold:

1. **The boundary is the marked routes** — every route of the application that knows its user refuses a tester before
   its body runs, except the ones marked for it; the marked set is pinned to the Director's decision. No WebSocket takes
   a tester. A person's account is untouched.
2. **What a tester sees** — the projects running in UAT, and on them the UAT deploy alone (DEV-929); the acceptance and
   PROD stay closed.
3. **What a tester records** — „Vyskúšané“ and „Nefunguje“ under its own name; never a postponement, never over the
   Manažér's postponement, and it takes back only its own record. A ticket only „Nefunguje v UAT“; a password only its
   own.
4. **Who becomes a tester** — the admin switches it per account; never the ``admin`` account, his own, or an owner.
"""

from __future__ import annotations

import inspect
import uuid

import pytest

from backend.api.routes.deploy import TESTER_UAT_ONLY
from backend.core import uat_tester
from backend.core.security import get_current_user, require_shu_or_above, verify_ws_token
from backend.db.models.customers import Customer
from backend.db.models.deploy import DeployEvent
from backend.db.models.foundation import User, UserSession
from backend.db.models.projects import Project
from backend.main import app
from backend.services import auth as auth_service
from backend.services import plane_tickets, uat_checks
from backend.tests.fake_plane import FakePlane, gateway_for
from tests.api.conftest import seed_user
from tests.test_dedo_proposal_before_the_work_starts import _bearer, _make_project, _make_user
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_uat_checks import DETAIL, ISDOC, _world

#: The routes a UAT tester may use — Director 16.12.2026 on the role „UAT tester“ (DEV-769): it may open UAT, read the
#: test guide and its files, record „Vyskúšané“ / „Nefunguje“ and file the ticket „Nefunguje v UAT“; it may not build,
#: approve, deploy, accept, postpone or change settings. Plus what any signed-in account needs: who it is, a renewed
#: session, the logout and its own password. A route added here without such a decision is the failure this pins.
GRANTED = {
    # signed in
    ("GET", "/api/v1/auth/me", "me"),
    ("POST", "/api/v1/auth/refresh", "refresh"),
    ("POST", "/api/v1/auth/logout", "logout"),
    ("POST", "/api/v1/users/{user_id}/change-password", "change_password"),
    # the projects it can try
    ("GET", "/api/v1/projects", "list_projects"),
    # UAT — read
    ("GET", "/api/v1/projects/{slug}/deploy-matrix", "get_deploy_matrix"),
    ("GET", "/api/v1/customers/{customer_id}/deploy-progress", "deploy_progress_read"),
    ("GET", "/api/v1/projects/{slug}/uat-guide", "get_uat_guide"),
    ("GET", "/api/v1/projects/{slug}/uat-guide/file", "get_uat_guide_file"),
    ("GET", "/api/v1/projects/{slug}/uat-guide/files.zip", "get_uat_guide_files"),
    ("GET", "/api/v1/customers/{customer_id}/uat-checks", "get_uat_checks"),
    # UAT — open the app, record what was tried, file what does not work
    ("POST", "/api/v1/customers/{customer_id}/uat-launch", "uat_launch"),
    ("PUT", "/api/v1/customers/{customer_id}/uat-checks", "put_uat_check"),
    ("POST", "/api/v1/projects/{slug}/plane-tickets", "file_prepared_ticket"),
    # DEV-929 — Director 25.12.2026: „Súhlasím, chcem aby v UAT si mal právo všetko robiť. UAT je len testovcie
    # prostredie.“ Deploy to UAT (never PROD) and change the UAT values of the customer's plain settings (never a
    # secret, a PROD value or the rest of the card), with the two reads the window of those settings needs.
    ("POST", "/api/v1/customers/{customer_id}/deploy", "deploy_customer"),
    ("PATCH", "/api/v1/customers/{customer_id}", "update_customer"),
    ("GET", "/api/v1/projects/{slug}/customers", "list_customers"),
    ("GET", "/api/v1/projects/{slug}/customer-settings", "customer_settings_contract"),
}


def _knows_its_user(dependant) -> bool:
    return any(d.call is get_current_user or _knows_its_user(d) for d in dependant.dependencies)


def _http_routes():
    for route in app.routes:
        methods = getattr(route, "methods", None)
        if methods is None or not hasattr(route, "dependant"):
            continue
        for method in sorted(methods - {"HEAD", "OPTIONS"}):
            yield method, route


def _url(path: str) -> str:
    """The route's path with every parameter filled — the tester is refused before any of them is read."""
    out, rest = "", path
    while "{" in rest:
        before, _, after = rest.partition("{")
        _name, _, rest = after.partition("}")
        out += before + str(uuid.uuid4())
    return out + rest


def _tester(db_session, **names) -> User:
    user = _make_user(db_session, role="shu")
    user.uat_tester = True
    for key, value in names.items():
        setattr(user, key, value)
    db_session.flush()
    return user


def _signed_in_for_real():
    """The tests below that sign in with a token go through the real ``get_current_user`` — the boundary lives there."""
    for dep in (get_current_user, require_shu_or_above):
        app.dependency_overrides.pop(dep, None)


# ── 1. the boundary is the marked routes ─────────────────────────────────────────────────────────────────────────────


class TestTheBoundaryIsTheMarkedRoutes:
    def test_every_route_that_knows_its_user_refuses_a_tester_unless_it_is_marked(self, client, db_session):
        tester = _tester(db_session)
        headers = _bearer(tester)
        let_through = []
        swept = 0
        for method, route in _http_routes():
            if not _knows_its_user(route.dependant) or uat_tester.may_use(route.endpoint):
                continue
            swept += 1
            r = client.request(method, _url(route.path), headers=headers)
            detail = (
                r.json().get("detail") if r.headers.get("content-type", "").startswith("application/json") else None
            )
            if (r.status_code, detail) != (403, uat_tester.REFUSED):
                let_through.append((method, route.path, r.status_code))
        assert swept >= 180, (
            f"the sweep reached only {swept} routes — it is not reading the application (16.12.2026: 187)"
        )
        assert let_through == [], f"routes that did not refuse a tester: {let_through}"

    def test_the_marked_routes_are_exactly_the_granted_ones(self):
        marked = {
            (method, route.path, route.name) for method, route in _http_routes() if uat_tester.may_use(route.endpoint)
        }
        assert marked == GRANTED, (
            "a route marked for a UAT tester without the Director's decision (or a granted one gone): "
            f"marked-not-granted={sorted(marked - GRANTED)}, granted-not-marked={sorted(GRANTED - marked)}"
        )

    def test_every_marked_route_knows_its_user(self):
        """A mark on a route that never asks who calls would grant nothing — and say it does."""
        blind = [
            route.path
            for _m, route in _http_routes()
            if uat_tester.may_use(route.endpoint) and not _knows_its_user(route.dependant)
        ]
        assert blind == []

    def test_a_marked_route_lets_the_tester_in_and_says_what_it_is(self, client, db_session):
        tester = _tester(db_session)
        r = client.get("/api/v1/auth/me", headers=_bearer(tester))
        assert r.status_code == 200, r.text
        assert (r.json()["username"], r.json()["uat_tester"]) == (tester.username, True)

    def test_a_persons_account_is_untouched(self, client, db_session):
        person = _make_user(db_session, role="shu")
        r = client.get("/api/v1/projects/brands", headers=_bearer(person))
        assert r.status_code == 200, r.text
        assert client.get("/api/v1/auth/me", headers=_bearer(person)).json()["uat_tester"] is False

    def test_no_websocket_takes_a_tester(self, db_session):
        tester = _tester(db_session)
        person = _make_user(db_session, role="shu")
        token = lambda user: auth_service.create_access_token(user, 0, 60)[0]  # noqa: E731
        assert verify_ws_token(token(person), db_session) is not None
        assert verify_ws_token(token(tester), db_session) is None
        # Every WebSocket of the application decides who connects through that one check — or is Dedo's door.
        unchecked = [
            route.path
            for route in app.routes
            if getattr(route, "methods", None) is None
            and hasattr(route, "endpoint")
            and type(route).__name__ == "APIWebSocketRoute"
            and not any(
                call in inspect.getsource(route.endpoint) for call in ("verify_ws_token(", "require_dedo_identity(")
            )
        ]
        assert unchecked == []


# ── 2. what a tester sees ─────────────────────────────────────────────────────────────────────────────────────────────


def _on_uat(db, running: Project, status: str = "ok") -> None:
    customer = Customer(project_id=running.id, name=f"Z {running.slug}", slug=f"z-{running.slug}")
    db.add(customer)
    db.flush()
    db.add(
        DeployEvent(
            customer_id=customer.id,
            project_id=running.id,
            version_number="1.5.5",
            environment="uat",
            event_type="deploy",
            status=status,
        )
    )
    db.flush()


class TestWhatATesterSees:
    def test_the_projects_running_in_uat_and_not_archived(self, client, db_session):
        owner = _make_user(db_session)
        running = _make_project(db_session, owner)
        never = _make_project(db_session, owner)
        failed = _make_project(db_session, owner)
        archived = _make_project(db_session, owner)
        archived.status = "archived"
        _on_uat(db_session, running)
        _on_uat(db_session, failed, status="failed")
        _on_uat(db_session, archived)
        tester = _tester(db_session)

        r = client.get("/api/v1/projects", headers=_bearer(tester), params={"limit": 100})

        assert r.status_code == 200, r.text
        seen = {p["slug"] for p in r.json()["items"]}
        assert running.slug in seen
        assert not seen & {never.slug, failed.slug, archived.slug}
        assert r.json()["total"] == len(seen)

    def test_the_matrix_offers_a_tester_the_uat_deploy_and_nothing_of_prod(self, client, db_session, project):  # noqa: F811
        """DEV-929 — since 25.12.2026 a tester deploys to UAT; the acceptance and PROD stay the Manažér's."""
        _db, _owner, _version, _customer, _other = _world(project)
        _signed_in_for_real()
        slug = db_session.get(Project, _version.project_id).slug
        tester = _tester(db_session)

        r = client.get(f"/api/v1/projects/{slug}/deploy-matrix", headers=_bearer(tester))

        assert r.status_code == 200, r.text
        assert (r.json()["can_deploy"], r.json()["can_accept"], r.json()["can_deploy_prod"]) == (True, False, False)
        refused = client.post(
            f"/api/v1/customers/{_customer.id}/accept", headers=_bearer(tester), json={"version_number": "1.0.0"}
        )
        assert (refused.status_code, refused.json()["detail"]) == (403, uat_tester.REFUSED)
        prod = client.post(
            f"/api/v1/customers/{_customer.id}/deploy",
            headers=_bearer(tester),
            json={"version_number": "1.0.0", "environment": "prod"},
        )
        assert (prod.status_code, prod.json()["detail"]) == (403, TESTER_UAT_ONLY)


# ── 3. what a tester records ──────────────────────────────────────────────────────────────────────────────────────────


@pytest.fixture
def uat(client, db_session, project):  # noqa: F811
    _db, owner, _version, customer, _other = _world(project)
    _signed_in_for_real()
    db_session.add(UserSession(user_id=owner.id, token_version=0))
    db_session.flush()
    return owner, customer, _tester(db_session)


def _put(client, user, customer, item, status, note=None):
    return client.put(
        f"/api/v1/customers/{customer.id}/uat-checks",
        headers=_bearer(user),
        json={"version_number": "0.2.0", "item": item, "status": status, "note": note},
    )


class TestWhatATesterRecords:
    def test_works_and_does_not_work_under_its_own_name(self, client, uat):
        _owner, customer, tester = uat
        assert _put(client, tester, customer, DETAIL, "tested").status_code == 200
        found = _put(client, tester, customer, ISDOC, "broken", "Kód chýba pri 3 položkách.")
        assert found.status_code == 200, found.text
        assert {(c["item"], c["status"], c["checked_by"]) for c in found.json()["checks"]} == {
            (DETAIL, "tested", tester.username),
            (ISDOC, "broken", tester.username),
        }

    def test_postponing_is_the_managers(self, client, uat):
        owner, customer, tester = uat
        refused = _put(client, tester, customer, DETAIL, "postponed", "Čaká na VERTECO.")
        assert (refused.status_code, refused.json()["detail"]) == (403, uat_checks.TESTER_POSTPONES)
        assert _put(client, owner, customer, DETAIL, "postponed", "Čaká na VERTECO.").status_code == 200
        for status in ("tested", "broken", None):
            over = _put(client, tester, customer, DETAIL, status, "Funguje.")
            assert (over.status_code, over.json()["detail"]) == (403, uat_checks.TESTER_OVER_POSTPONED), status

    def test_a_fixed_change_is_found_working_over_the_managers_does_not_work(self, client, uat):
        owner, customer, tester = uat
        assert _put(client, owner, customer, ISDOC, "broken", "Kód chýba.").status_code == 200
        again = _put(client, tester, customer, ISDOC, "tested")
        assert again.status_code == 200, again.text
        assert [(c["status"], c["checked_by"]) for c in again.json()["checks"] if c["item"] == ISDOC] == [
            ("tested", tester.username)
        ]

    def test_it_takes_back_only_its_own_record(self, client, uat):
        owner, customer, tester = uat
        _put(client, owner, customer, DETAIL, "tested")
        refused = _put(client, tester, customer, DETAIL, None)
        assert (refused.status_code, refused.json()["detail"]) == (403, uat_checks.TESTER_TAKES_BACK_FOREIGN)
        _put(client, tester, customer, ISDOC, "broken", "Kód chýba.")
        assert _put(client, tester, customer, ISDOC, None).json()["broken"] == []

    def test_a_record_says_whose_account_it_is_not_only_the_persons_name(self, client, db_session, uat):
        """DEV-839 — the panel knows a tester's own record by the account: the person's name is not the user name."""
        owner, customer, tester = uat
        tester.first_name, tester.last_name = "Skúšobný", "Tester"
        db_session.flush()
        _put(client, owner, customer, DETAIL, "broken", "Padá.")
        found = _put(client, tester, customer, ISDOC, "broken", "Kód chýba.")
        assert found.status_code == 200, found.text
        assert {(c["item"], c["checked_by"], c["checked_by_id"]) for c in found.json()["checks"]} == {
            (DETAIL, owner.username, str(owner.id)),
            (ISDOC, "Skúšobný Tester", str(tester.id)),
        }


@pytest.fixture
def plane(monkeypatch):
    fake = FakePlane()
    monkeypatch.setattr(plane_tickets, "gateway", lambda: gateway_for(fake))
    return fake


class TestATicketAndAPassword:
    def test_a_tester_files_only_the_ticket_of_a_change_that_does_not_work_in_uat(self, client, db_session, plane):
        owner = _make_user(db_session)
        tried = _make_project(db_session, owner)
        tried.plane_module_id = "m1"
        plane.modules += [{"id": "m1", "name": tried.name}]
        tester = _tester(db_session, first_name="Zoltán")
        db_session.flush()
        body = {"title": "Nefunguje v UAT: Detail", "description": "Kroky: …", "work_kind": "fix"}
        url = f"/api/v1/projects/{tried.slug}/plane-tickets"

        for other in ({**body, "source": "dead_code"}, {**body, "source": "uat"}):
            refused = client.post(url, headers=_bearer(tester), json=other)
            assert (refused.status_code, refused.json()["detail"]) == (403, plane_tickets_route().TESTER_FILES_ONLY_UAT)
        assert plane.issues == {}

        customer_id = str(uuid.uuid4())
        filed = client.post(
            url,
            headers=_bearer(tester),
            json={
                **body,
                "source": "uat",
                "uat_check": {"customer_id": customer_id, "version_number": "1.5.5", "item": "Detail"},
            },
        )
        assert filed.status_code == 201, filed.text
        assert len(plane.issues) == 1

    def test_a_tester_changes_only_its_own_password(self, client, db_session):
        # The passwords are made for the run — the repository carries none (its secret scan reads a literal as one).
        current, foreign_new, own_new = (uuid.uuid4().hex for _ in range(3))
        tester = seed_user(db_session, username=f"t_{uuid.uuid4().hex[:6]}", password=current, role="ri")
        tester.uat_tester = True
        other = _make_user(db_session, role="shu")
        db_session.flush()
        url = "/api/v1/users/{}/change-password"

        foreign = client.post(url.format(other.id), headers=_bearer(tester), json={"new_password": foreign_new})
        assert (foreign.status_code, foreign.json()["detail"]) == (403, "Tester si mení len vlastné heslo.")
        own = client.post(
            url.format(tester.id),
            headers=_bearer(tester),
            json={"current_password": current, "new_password": own_new},
        )
        assert own.status_code == 200, own.text


def plane_tickets_route():
    from backend.api.routes import plane_tickets as route

    return route


# ── 4. who becomes a tester ───────────────────────────────────────────────────────────────────────────────────────────


class TestWhoBecomesATester:
    def test_the_admin_switches_it_per_account_and_says_who_cannot_be_one(self, client, db_session):
        from backend.api.routes import users as route

        boss = _make_user(db_session, role="ri")
        plain = _make_user(db_session, role="shu")
        owner = _make_user(db_session, role="shu")
        _make_project(db_session, owner)
        admin = db_session.query(User).filter(User.username == "admin").one_or_none() or seed_user(db_session)
        url = "/api/v1/users/{}/uat-tester"

        on = client.put(url.format(plain.id), headers=_bearer(boss), json={"on": True})
        assert on.status_code == 200, on.text
        assert (on.json()["on"], db_session.get(User, plain.id).uat_tester) == (True, True)
        for who, why in (
            (admin, route.TESTER_NOT_ADMIN),
            (boss, route.TESTER_NOT_YOURSELF),
            (owner, route.TESTER_NOT_AN_OWNER),
        ):
            refused = client.put(url.format(who.id), headers=_bearer(boss), json={"on": True})
            assert (refused.status_code, refused.json()["detail"]) == (409, why), who.username
            assert db_session.get(User, who.id).uat_tester is False
        listed = {a["username"]: a for a in client.get("/api/v1/users/uat-tester", headers=_bearer(boss)).json()}
        assert (listed[plain.username]["on"], listed[plain.username]["why_not"]) == (True, None)
        assert listed[owner.username]["why_not"] == route.TESTER_NOT_AN_OWNER
        off = client.put(url.format(plain.id), headers=_bearer(boss), json={"on": False})
        assert (off.status_code, off.json()["on"]) == (200, False)

    def test_only_the_admin_role_switches_it(self, client, db_session):
        person = _make_user(db_session, role="shu")
        plain = _make_user(db_session, role="shu")
        r = client.put(f"/api/v1/users/{plain.id}/uat-tester", headers=_bearer(person), json={"on": True})
        assert r.status_code == 403
        assert db_session.get(User, plain.id).uat_tester is False
