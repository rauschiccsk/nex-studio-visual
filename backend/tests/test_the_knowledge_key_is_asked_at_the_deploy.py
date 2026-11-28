"""DEV-508 — the key an app reads its customer's NEX Knowledge with is asked of the NEX Knowledge of the same customer
and environment at the deploy, with the cockpit's machine key; a key it accepts is never changed.

24.11.2026 NEX HelpDesk on ICC's UAT got 401 from the UAT NEX Knowledge: its key came from the customer's card, which
holds one value for UAT and PROD, while the two NEX Knowledge installations issue keys of their own. Director
24.11.2026 to the proposal „kokpit si pri nasadení vypýta kľúč od NEX Knowledge toho istého prostredia sám, rovnako ako
s NEX Managerom“: „Súhlasím“.
"""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from backend.services import env_contract, remote_instance
from backend.services import knowledge_registration as K
from backend.services import uat_provisioner as P

TOKEN = "prov-" + "F" * 40
#: Keys of the shape NEX Knowledge issues — fakes, never a real key.
HELD = "nkapp_HELD" + "h" * 39
ISSUED = "nkapp_NEW1" + "n" * 39
ROTATED = "nkapp_ROT1" + "r" * 39
KNOWLEDGE = K.Knowledge({K.TOKEN_ENV: TOKEN}, api_url="http://uat-icc-knowledge-backend:8000")


def _app(slug: str, key: str, status: str = "active", id_: str = "a-1") -> dict:
    return {"id": id_, "slug": slug, "name": slug, "status": status, "key_hint": key[: K.HINT_LENGTH]}


@pytest.fixture()
def knowledge_api(monkeypatch):
    """NEX Knowledge's applications' routes under the machine key: who asked what, and each door's answer."""
    calls: list[tuple[str, str, dict]] = []
    answers: dict = {"list": (200, {"apps": []}), "create": (201, {"key": ISSUED}), "rotate": (200, {"key": ROTATED})}

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else {}
        calls.append((request.method, request.url.path, body))
        if request.headers.get(K.HEADER) != TOKEN:
            return httpx.Response(401, json={"detail": "Neprihlásený."})
        if request.url.path.endswith("/rotate-key"):
            status, answer = answers["rotate"]
        elif request.method == "POST":
            status, answer = answers["create"]
        else:
            status, answer = answers["list"]
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(status, json=answer)

    real = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    return calls, answers


def _ensure(current, knowledge=KNOWLEDGE):
    return K.ensure(knowledge, slug="nex-helpdesk", name="NEX HelpDesk", current=current)


# --- asking NEX Knowledge -------------------------------------------------------------------------------------------


def test_a_new_app_is_registered_and_gets_its_key(knowledge_api):
    calls, _ = knowledge_api

    assert _ensure(None) == (ISSUED, K.REGISTERED)
    assert calls == [
        ("GET", "/api/v1/client-apps", {}),
        ("POST", "/api/v1/client-apps", {"name": "NEX HelpDesk", "slug": "nex-helpdesk"}),
    ]


def test_a_key_nex_knowledge_accepts_stays_and_nothing_is_said(knowledge_api):
    calls, answers = knowledge_api
    answers["list"] = (200, {"apps": [_app("nex-helpdesk", HELD)]})

    assert _ensure(HELD) == (None, None)
    assert [c[:2] for c in calls] == [("GET", "/api/v1/client-apps")]


def test_a_key_registered_by_hand_under_another_slug_stays(knowledge_api):
    """ICC's PROD: NEX HelpDesk was registered in NEX Knowledge by hand and its key works — no second app, no new key
    either."""
    calls, answers = knowledge_api
    answers["list"] = (200, {"apps": [_app("helpdesk", HELD)]})

    assert _ensure(HELD) == (None, None)
    assert [c[:2] for c in calls] == [("GET", "/api/v1/client-apps")]


def test_a_known_app_without_a_key_gets_a_new_one(knowledge_api):
    calls, answers = knowledge_api
    answers["list"] = (200, {"apps": [_app("nex-helpdesk", HELD, id_="a-7")]})

    assert _ensure(None) == (ROTATED, K.RENEWED.format(why=K.HAD_NONE))
    assert [c[:2] for c in calls] == [("GET", "/api/v1/client-apps"), ("POST", "/api/v1/client-apps/a-7/rotate-key")]


def test_a_key_nex_knowledge_does_not_know_is_replaced(knowledge_api):
    """The 24.11.2026 case: the UAT installation held the key the PROD NEX Knowledge issued."""
    calls, answers = knowledge_api
    answers["list"] = (200, {"apps": [_app("nex-helpdesk", HELD, id_="a-7")]})

    assert _ensure("nkapp_PROD" + "p" * 39) == (ROTATED, K.RENEWED.format(why=K.NOT_KNOWN))
    assert calls[-1][:2] == ("POST", "/api/v1/client-apps/a-7/rotate-key")


def test_a_revoked_app_gets_no_new_key_even_when_its_old_key_is_held(knowledge_api):
    calls, answers = knowledge_api
    answers["list"] = (200, {"apps": [_app("nex-helpdesk", HELD, status="revoked")]})

    assert _ensure(HELD) == (None, K.REVOKED.format(slug="nex-helpdesk"))
    assert [c[0] for c in calls] == ["GET"]


def test_a_knowledge_that_refuses_the_machine_key_does_not_stop_the_deploy(knowledge_api):
    """Point 4 — NEX Knowledge before 1.2.0 answers the machine key as a caller without a session."""
    calls, _ = knowledge_api

    assert _ensure(HELD, K.Knowledge({K.TOKEN_ENV: "another-" + "x" * 40}, api_url=KNOWLEDGE.api_url)) == (
        None,
        K.REFUSED.format(code=401),
    )
    assert [c[0] for c in calls] == ["GET"]


def test_without_a_machine_key_or_an_address_nothing_is_asked(knowledge_api):
    calls, _ = knowledge_api

    assert _ensure(None, K.Knowledge({}, api_url=KNOWLEDGE.api_url)) == (None, K.NO_TOKEN)
    assert _ensure(None, K.Knowledge({K.TOKEN_ENV: TOKEN}, api_url=None)) == (None, K.NO_ADDRESS)
    assert _ensure(None, K.Knowledge({}, error="stroj mager neodpovedá")) == (
        None,
        K.FAILED.format(why="stroj mager neodpovedá"),
    )
    assert calls == []


def test_a_name_another_app_has_is_said_with_nex_knowledges_reason(knowledge_api):
    _calls, answers = knowledge_api
    answers["create"] = (409, {"detail": "Aplikácia s týmto názvom už existuje."})

    assert _ensure(None) == (None, K.TAKEN.format(slug="nex-helpdesk", why="Aplikácia s týmto názvom už existuje."))


def test_an_unreachable_knowledge_is_a_sentence(knowledge_api):
    _calls, answers = knowledge_api
    answers["list"] = (200, httpx.ConnectError("refused"))

    assert _ensure(None) == (None, K.FAILED.format(why="ConnectError"))


def test_the_hint_is_what_nex_knowledge_shows_of_a_key():
    assert K.hint(HELD) == "nkapp_HELD"
    assert K.hint("not-a-key") is None
    assert K.hint(None) is None
    assert K.hint("nkapp_") is None


# --- the customer's card --------------------------------------------------------------------------------------------

HELPDESK_EXAMPLE = """SECRET_KEY=change-me
# Address of NEX Knowledge of the same customer — written by the cockpit together with the link (no marker).
NEX_KNOWLEDGE_BASE_URL=
# @customer-secret required: „Kľúč aplikácie NEX HelpDesk v NEX Knowledge (nkapp_…)“
NEX_KNOWLEDGE_APP_KEY=
"""


def test_the_card_no_longer_asks_for_the_key_and_the_deploy_does_not_wait_for_it():
    contract = env_contract.parse(HELPDESK_EXAMPLE)

    assert "NEX_KNOWLEDGE_APP_KEY" not in contract.customer_keys
    assert contract.problems == ()
    assert env_contract.deploy_blockers(contract, template_keys=["SECRET_KEY"], values={}) == []
    assert env_contract.customer_values(contract, {}, {"NEX_KNOWLEDGE_APP_KEY": "card-FAKE"}) == {}
    assert env_contract.COCKPIT_WRITTEN == (K.KEY_ENV,)


# --- the deploy -----------------------------------------------------------------------------------------------------

READER = """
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
    environment:
      NEX_KNOWLEDGE_BASE_URL: ${NEX_KNOWLEDGE_BASE_URL:-}
      NEX_KNOWLEDGE_APP_KEY: ${NEX_KNOWLEDGE_APP_KEY:-}
  frontend:
    build:
      context: ./frontend
"""
KNOWLEDGE_COMPOSE = """
name: uat-icc-knowledge
services:
  backend:
    container_name: uat-icc-knowledge-backend
    labels:
      - traefik.http.services.uat-icc-knowledge-backend.loadbalancer.server.port=8000
  frontend:
    container_name: uat-icc-knowledge-frontend
    labels:
      - traefik.http.routers.uat-icc-knowledge.rule=Host(`icc-knowledge.icc.sk`)
      - traefik.http.routers.uat-icc-knowledge.entrypoints=websecure
      - traefik.http.routers.uat-icc-knowledge.tls=true
"""


def _app_project(tmp_path: Path, monkeypatch, example: str = HELPDESK_EXAMPLE) -> None:
    monkeypatch.setattr(P, "_docker_image_exists", lambda image: True)
    project = tmp_path / "projects" / "nex-helpdesk"
    project.mkdir(parents=True)
    (project / "docker-compose.yml").write_text(READER, encoding="utf-8")
    (project / ".env.example").write_text(example, encoding="utf-8")


def _knowledge_installed(tmp_path: Path, token: str = TOKEN) -> None:
    here = tmp_path / "uat" / "icc" / "nex-knowledge"
    here.mkdir(parents=True)
    (here / "docker-compose.yml").write_text(KNOWLEDGE_COMPOSE, encoding="utf-8")
    (here / ".env").write_text(f"{K.TOKEN_ENV}={token}\n", encoding="utf-8")


def _deploy(tmp_path: Path):
    return P.provision_uat(
        "nex-helpdesk",
        "icc",
        projects_root=tmp_path / "projects",
        uat_root=tmp_path / "uat",
        customer_slug="icc",
        app="helpdesk",
        full_project_slug="nex-helpdesk",
        version="0.1.0",
        customer_values={"NEX_KNOWLEDGE_APP_KEY": "card-FAKE"},
    )


def test_a_new_installation_gets_the_key_its_knowledge_issued_not_the_cards(tmp_path, monkeypatch, knowledge_api):
    calls, _ = knowledge_api
    _app_project(tmp_path, monkeypatch)
    _knowledge_installed(tmp_path)

    result = _deploy(tmp_path)

    env = P._parse_env_file(result.env_path)
    assert env["NEX_KNOWLEDGE_APP_KEY"] == ISSUED
    assert env["NEX_KNOWLEDGE_BASE_URL"] == "http://uat-icc-knowledge-backend:8000"
    assert K.REGISTERED in result.warnings
    assert not any(ISSUED in w or "card-FAKE" in w for w in result.warnings)
    assert calls[-1] == (
        "POST",
        "/api/v1/client-apps",
        {"name": P._module_display_name("nex-helpdesk"), "slug": "nex-helpdesk"},
    )


def test_a_redeploy_keeps_an_accepted_key_and_replaces_one_nex_knowledge_forgot(tmp_path, monkeypatch, knowledge_api):
    calls, answers = knowledge_api
    _app_project(tmp_path, monkeypatch)
    _knowledge_installed(tmp_path)
    first = _deploy(tmp_path)
    answers["list"] = (200, {"apps": [_app("nex-helpdesk", ISSUED, id_="a-3")]})
    calls.clear()

    again = _deploy(tmp_path)

    assert P._parse_env_file(again.env_path)["NEX_KNOWLEDGE_APP_KEY"] == ISSUED
    assert not any(w.startswith("Prepojenie s NEX Knowledge: kokpit") for w in again.warnings)
    assert [c[0] for c in calls] == ["GET"]

    answers["list"] = (200, {"apps": [_app("nex-helpdesk", HELD, id_="a-3")]})  # NEX Knowledge was rebuilt
    renewed = _deploy(tmp_path)

    assert renewed.env_path == first.env_path
    assert P._parse_env_file(renewed.env_path)["NEX_KNOWLEDGE_APP_KEY"] == ROTATED
    assert K.RENEWED.format(why=K.NOT_KNOWN) in renewed.warnings


def test_a_knowledge_without_the_machine_key_leaves_the_key_empty_never_random(tmp_path, monkeypatch, knowledge_api):
    calls, _ = knowledge_api
    _app_project(tmp_path, monkeypatch)
    _knowledge_installed(tmp_path, token="")

    result = _deploy(tmp_path)

    assert P._parse_env_file(result.env_path).get("NEX_KNOWLEDGE_APP_KEY", "") == ""
    assert K.NO_TOKEN in result.warnings
    assert calls == []


def test_without_a_knowledge_installed_nothing_is_asked(tmp_path, monkeypatch, knowledge_api):
    calls, _ = knowledge_api
    _app_project(tmp_path, monkeypatch)

    result = _deploy(tmp_path)

    assert P.KNOWLEDGE_MISSING in result.warnings
    assert calls == []


def test_an_app_with_its_key_under_another_name_is_told_and_nothing_is_asked(tmp_path, monkeypatch, knowledge_api):
    """Point 6 — NEX Legal Watch reads its key from NEX_KNOWLEDGE_API_KEY; it renames it in its next version."""
    calls, _ = knowledge_api
    _app_project(
        tmp_path,
        monkeypatch,
        example="SECRET_KEY=change-me\nNEX_KNOWLEDGE_BASE_URL=\n"
        "# @customer-secret: „Kľúč tejto aplikácie v NEX Knowledge“\nNEX_KNOWLEDGE_API_KEY=\n",
    )
    _knowledge_installed(tmp_path)

    result = _deploy(tmp_path)

    assert K.OTHER_NAME.format(names="NEX_KNOWLEDGE_API_KEY") in result.warnings
    assert calls == []


def test_on_another_machine_the_knowledge_is_read_there_and_asked_at_its_own_address(monkeypatch):
    asked: list = []

    def _read(instance_dir, filename, *, deploy_host, timeout=120):
        asked.append((str(instance_dir), filename, deploy_host))
        return (f"{K.TOKEN_ENV}={TOKEN}\n" if filename == ".env" else KNOWLEDGE_COMPOSE), None

    monkeypatch.setattr(remote_instance, "read_text", _read)

    knowledge = P.load_knowledge(Path("/opt/customers/icc/nex-knowledge"), "mager")

    assert knowledge.api_url == "https://icc-knowledge.icc.sk"
    assert knowledge.env == {K.TOKEN_ENV: TOKEN}
    assert knowledge.error is None
    assert asked == [
        ("/opt/customers/icc/nex-knowledge", ".env", "mager"),
        ("/opt/customers/icc/nex-knowledge", "docker-compose.yml", "mager"),
    ]


def test_another_machine_that_cannot_be_read_is_the_reason(monkeypatch):
    monkeypatch.setattr(remote_instance, "read_text", lambda *a, **kw: (None, "stroj mager neodpovedá"))

    assert P.load_knowledge(Path("/opt/customers/icc/nex-knowledge"), "mager").error == "stroj mager neodpovedá"
