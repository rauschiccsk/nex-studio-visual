"""DEV-658 — every app is reached over Tailscale only and named in icc.sk, on whichever machine it runs.

DEV-42 (09.10.2026) let a project choose „Prístup len zo súkromnej siete (Tailscale)“: its installations and Vizuál
preview were named in ``*.int.isnex.eu`` (ANDROS in Tailscale), the others publicly in ``*.isnex.eu`` through
Cloudflare. The choice was off by default. 07.12.2026 the Director could not open the UAT of NEX Inbox 2.0.0 — the
cockpit had named it publicly, though the app lets its screens be reached from the private network only — and the
measurement found four UATs and four previews reachable from the whole internet, against his decision „Všetky naše
aplikácie je možné používať len cez Tailscale.“ He decided: „Súhlasím, všetko pod icc.sk, pokračuj.“

Pinned here:
* there is no way to ask for another zone — no function of the cockpit takes a choice of the network, the project has
  none; this machine names every installation and preview in ``icc.sk`` like MAGER does, each in its own place;
* every deploy on this machine makes its names lead here in Tailscale (a record in the zone, DEV-405) before it starts
  and checks afterwards that nobody outside Tailscale gets in; what the check finds reaches the Manažér;
* the check itself: a name outside icc.sk, a name leading outside Tailscale (unless the zone already says it leads
  here) and a server that lets strangers in are each said; a check that cannot ask never passes silently;
* a preview gets its record before it starts; one running under a former zone's name is built anew, not reused.
"""

from __future__ import annotations

import ast
import asyncio
import ipaddress
from pathlib import Path

import pytest
import yaml

from backend.config.settings import settings
from backend.db.models.projects import Project
from backend.schemas.project import NEW_PROJECT_PRESETS, ProjectCreate, ProjectRead, ProjectUpdate
from backend.services import deploy as deploy_service
from backend.services import installation_names, orchestrator, private_access, uat_provisioner, vizual_sandbox
from backend.services.uat_provisioner import _instance_naming, build_uat_compose

#: The real check, taken before the suite's default (the gate lets only Tailscale in) replaces it.
REAL_CHECK = private_access.check
REPO = Path(__file__).resolve().parents[1]

SOURCE = {
    "services": {
        "web": {"image": "app-web:latest", "ports": ["3000:80"]},
        "backend": {"image": "app-be:latest", "ports": ["8000:8000"], "environment": {"POSTGRES_PASSWORD": "x"}},
        "db": {"image": "postgres:16", "environment": {"POSTGRES_PASSWORD": "x"}},
    }
}


def _compose(environment: str) -> dict:
    return build_uat_compose(
        slug="icc-uat" if environment == "uat" else "icc-prod",
        project="career-asistent",
        project_path=Path("/opt/projects/career-asistent"),
        source=SOURCE,
        roles={"frontend": "web", "backend": "backend", "db": "db"},
        db_user="app",
        db_name="app",
        environment=environment,
        customer_slug="icc",
        app="career-asistent",
    )


# ── one zone per machine, and no way to ask for another ──────────────────────────────────────────────────────────


def test_this_machine_is_in_tailscale_and_names_in_icc_sk():
    here = settings.this_machine

    assert here.zone == "icc.sk" == uat_provisioner.this_zone()
    assert ipaddress.ip_address(here.address) in ipaddress.ip_network("100.64.0.0/10")
    assert installation_names.machine(None) is here
    assert installation_names.machine("mager").zone == "icc.sk"


@pytest.mark.parametrize(
    ("environment", "deploy_host", "host"),
    [
        ("uat", None, "uat-icc-career-asistent.icc.sk"),
        ("prod", None, "icc-career-asistent.icc.sk"),
        ("prod", "mager", "icc-career-asistent.icc.sk"),
    ],
)
def test_every_installation_is_named_in_icc_sk(environment, deploy_host, host):
    assert _instance_naming(environment, "x", "icc", "career-asistent", deploy_host=deploy_host)[1] == host


def test_no_function_of_the_cockpit_takes_a_choice_of_the_network():
    """The rule, not a list: every function of the backend is read; a parameter ``private``/``private_network`` would
    be a way back to a public name. The one ``private`` that stays is a GitHub repository's visibility."""
    found = []
    for path in sorted((REPO / "backend").rglob("*.py")):
        if "tests" in path.parts:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                params = {a.arg for a in [*node.args.args, *node.args.kwonlyargs]}
                if params & {"private", "private_network"}:
                    found.append(f"{path.relative_to(REPO)}:{node.name}")
    assert found == ["backend/services/github_validation.py:create_github_repo"]


def test_a_project_has_no_choice_of_the_network():
    assert "private_network" not in Project.__table__.columns
    for schema in (ProjectCreate, ProjectUpdate, ProjectRead):
        assert "private_network" not in schema.model_fields
    assert "private_network" not in NEW_PROJECT_PRESETS


@pytest.mark.parametrize("environment", ["uat", "prod"])
def test_an_installation_here_has_no_router_outside_icc_sk(environment):
    compose = _compose(environment)

    assert private_access.public_hosts(compose) == []
    assert private_access._router_hosts(compose)  # it does have routers — all of them in icc.sk


def test_the_links_on_the_deploy_screen_are_in_icc_sk():
    class _Customer:
        subdomain = None
        slug = "icc"
        prod_host = None  # PROD on this machine (DEV-274)

    class _Project:
        slug = "career-asistent"

    assert deploy_service._instance_url(_Customer(), "uat", _Project()) == "https://uat-icc-career-asistent.icc.sk"
    assert deploy_service._instance_url(_Customer(), "prod", _Project()) == "https://icc-career-asistent.icc.sk"
    _Customer.prod_host = "mager"
    assert deploy_service._instance_url(_Customer(), "prod", _Project()) == "https://icc-career-asistent.icc.sk"


# ── the deploy runner: names first, the check afterwards ─────────────────────────────────────────────────────────


def _runner(monkeypatch, *, problems=None, named=(True, ""), uat_slug="icc-uat", deploy_host=None, compose_path=None):
    captured: dict = {"check": [], "ensure": [], "ran": []}
    _compose_path = compose_path or Path("/opt/uat/icc/career-asistent/docker-compose.yml")

    class _Result:
        warnings: list[str] = []
        fe_service = "web"
        compose_path = _compose_path
        previous_files: dict = {}

    def _fake_provision(project_slug, uat_slug, *, version, rotate_secrets, **kw):
        captured["provision"] = kw
        return _Result()

    async def _fake_run_uat(project_slug, uat_slug, **kw):
        captured["ran"].append("uat")
        return True, "OK"

    async def _fake_run_prod(project_slug, customer_slug, app, full_project_slug, **kw):
        captured["ran"].append("prod")
        return True, "OK"

    def _fake_ensure(path, host, owner):
        captured["ensure"].append((path, host, owner))
        return named

    def _fake_check(path, host, via=None):
        captured["check"].append((path, host))
        return list(problems or [])

    monkeypatch.setattr(uat_provisioner, "provision_uat", _fake_provision)
    monkeypatch.setattr(orchestrator, "_run_uat_deploy", _fake_run_uat)
    monkeypatch.setattr(orchestrator, "_run_prod_deploy", _fake_run_prod)
    monkeypatch.setattr(installation_names, "ensure", _fake_ensure)
    monkeypatch.setattr(private_access, "check", _fake_check)
    outcome = asyncio.run(
        deploy_service._default_deploy_runner(
            project_slug="career-asistent",
            uat_slug=uat_slug,
            version_number="0.1.0",
            force_fresh=False,
            deploy_host=deploy_host,
            customer_name="ICC s.r.o.",
        )
    )
    return outcome, captured


def test_a_deploy_here_names_its_installation_first_and_checks_it_afterwards(monkeypatch):
    outcome, captured = _runner(monkeypatch, named=(True, "Meno uat-icc-career-asistent.icc.sk dostalo záznam."))

    ok, detail, url = outcome
    assert ok is True
    assert "private" not in captured["provision"] and "zone" not in captured["provision"]
    assert url == "https://uat-icc-career-asistent.icc.sk"
    path = Path("/opt/uat/icc/career-asistent/docker-compose.yml")
    assert captured["ensure"] == [(path, None, "ICC s.r.o. / career-asistent")]
    assert captured["check"] == [(path, "uat-icc-career-asistent.icc.sk")]
    assert detail == "OK Meno uat-icc-career-asistent.icc.sk dostalo záznam."
    assert outcome.warnings == []


def test_a_name_that_does_not_lead_here_stops_the_deploy_before_it_starts(monkeypatch):
    refused = "Meno uat-icc-career-asistent.icc.sk má v Cloudflare vlastný záznam … — nasadenie nezačalo."
    outcome, captured = _runner(monkeypatch, named=(False, refused))

    ok, detail, _url = outcome
    assert ok is False
    assert refused in detail
    assert captured["ran"] == [] and captured["check"] == []


def test_what_the_check_finds_reaches_the_manager_as_a_deploy_warning(monkeypatch):
    problem = "Server pustil uat-icc-career-asistent.icc.sk aj mimo Tailscale (odpoveď 200, mala byť 403)."
    outcome, _ = _runner(monkeypatch, problems=[problem])

    ok, _detail, _url = outcome
    assert ok is True  # the app runs; what is wrong is who can reach it — said, not hidden
    assert outcome.warnings == [problem]


def test_a_prod_on_another_machine_is_named_and_routed_by_that_machine(monkeypatch, tmp_path):
    _, captured = _runner(monkeypatch, uat_slug="icc-prod", deploy_host="mager", compose_path=tmp_path / "c.yml")

    assert [host for _path, host, _owner in captured["ensure"]] == ["mager"]
    assert captured["check"] == []  # that machine routes it; this check speaks only for this one
    assert captured["ran"] == ["prod"]


# ── the check itself ─────────────────────────────────────────────────────────────────────────────────────────────


def _write(tmp_path: Path, compose: dict) -> Path:
    path = tmp_path / "docker-compose.yml"
    path.write_text(yaml.safe_dump(compose), encoding="utf-8")
    return path


@pytest.fixture
def real_check(monkeypatch):
    monkeypatch.setattr(private_access, "check", REAL_CHECK)
    return private_access.check


def _net(monkeypatch, *, addresses=("100.107.134.104",), status=403, zone_says_here=False):
    monkeypatch.setattr(
        private_access.socket, "getaddrinfo", lambda host, port, proto=0: [(0, 0, 0, "", (a, port)) for a in addresses]
    )
    monkeypatch.setattr(installation_names, "_zone_leads_there", lambda name, target: zone_says_here)
    calls = []

    def _status(host, via):
        calls.append((host, via))
        return status

    monkeypatch.setattr(private_access, "status_from_outside", _status)
    return calls


HOST = "uat-icc-career-asistent.icc.sk"


def test_an_installation_in_tailscale_passes(tmp_path, monkeypatch, real_check):
    calls = _net(monkeypatch)

    assert real_check(_write(tmp_path, _compose("uat")), HOST, via="192.168.32.1") == []
    assert calls == [(HOST, "192.168.32.1")]


def test_a_name_outside_icc_sk_is_said(tmp_path, monkeypatch, real_check):
    _net(monkeypatch)
    compose = _compose("uat")
    compose["services"]["web"]["labels"].append("traefik.http.routers.leak.rule=Host(`career.isnex.eu`)")

    problems = real_check(_write(tmp_path, compose), HOST, via="192.168.32.1")

    assert problems == [
        "Inštalácia má aj meno career.isnex.eu mimo icc.sk — aplikácie sú dostupné len cez Tailscale "
        "pod menom v icc.sk."
    ]


def test_a_name_pointing_outside_tailscale_is_said(tmp_path, monkeypatch, real_check):
    _net(monkeypatch, addresses=("104.21.7.140", "172.67.187.149"))

    problems = real_check(_write(tmp_path, _compose("uat")), HOST, via="192.168.32.1")

    assert problems == [f"Meno {HOST} ukazuje mimo Tailscale (104.21.7.140, 172.67.187.149)."]


def test_a_name_a_resolver_still_remembers_wrong_passes_when_the_zone_leads_here(tmp_path, monkeypatch, real_check):
    """A record the deploy has just made: a resolver may keep the zone's catch-all for its TTL (DEV-405)."""
    _net(monkeypatch, addresses=("104.21.7.140",), zone_says_here=True)

    assert real_check(_write(tmp_path, _compose("uat")), HOST, via="192.168.32.1") == []


def test_a_server_that_lets_strangers_in_is_said(tmp_path, monkeypatch, real_check):
    _net(monkeypatch, status=200)

    problems = real_check(_write(tmp_path, _compose("uat")), HOST, via="192.168.32.1")

    assert problems == [f"Server pustil {HOST} aj mimo Tailscale (odpoveď 200, mala byť 403)."]


def test_a_check_that_cannot_ask_the_server_never_passes_silently(tmp_path, monkeypatch, real_check):
    _net(monkeypatch)

    def _boom(host, via):
        raise ConnectionRefusedError

    monkeypatch.setattr(private_access, "status_from_outside", _boom)

    problems = real_check(_write(tmp_path, _compose("uat")), HOST, via="192.168.32.1")

    assert problems == [f"Nepodarilo sa overiť, či server púšťa {HOST} len z Tailscale (ConnectionRefusedError)."]


def test_dict_shaped_labels_are_read_too():
    compose = {
        "services": {"web": {"labels": {"traefik.http.routers.web.rule": "Host(`a.isnex.eu`) || Host(`b.icc.sk`)"}}}
    }

    assert private_access.public_hosts(compose) == ["a.isnex.eu"]


# ── the Vizuál preview ───────────────────────────────────────────────────────────────────────────────────────────


def test_the_preview_is_named_in_icc_sk(tmp_path):
    labels = vizual_sandbox._traefik_labels("career-asistent")
    argv = vizual_sandbox.build_run_argv(slug="career-asistent", frontend_host_path=tmp_path)

    assert "traefik.http.routers.vizual-career-asistent.rule=Host(`vizual-career-asistent.icc.sk`)" in labels
    assert "VIZUAL_PUBLIC_HOST=vizual-career-asistent.icc.sk" in argv
    assert not [a for a in argv if "isnex.eu" in a]


def _preview(monkeypatch, tmp_path, *, running_host, named=(True, "")):
    calls: list = []
    state = {"running": running_host is not None}
    monkeypatch.setattr(vizual_sandbox, "_resolve_frontend_path", lambda slug, fp, directory="frontend": tmp_path)
    monkeypatch.setattr(
        vizual_sandbox, "_inspect_state", lambda name: {"exists": state["running"] or bool(calls), "running": True}
    )
    monkeypatch.setattr(vizual_sandbox, "_running_public_host", lambda name: running_host)
    # DEV-241: a preview is reused only on the libraries its frontend has now — these previews are; the name decides.
    monkeypatch.setattr(
        vizual_sandbox, "_running_dependencies", lambda name: vizual_sandbox.dependencies_fingerprint(tmp_path)
    )
    monkeypatch.setattr(vizual_sandbox, "_running_config", lambda name: vizual_sandbox.PREVIEW_CONFIG_VERSION)
    monkeypatch.setattr(vizual_sandbox, "reinstalled_since_start", lambda name, path: False)  # DEV-628
    monkeypatch.setattr(vizual_sandbox, "_force_remove", lambda name: calls.append(("rm", name)))
    monkeypatch.setattr(vizual_sandbox, "_ensure_node_modules", lambda path, slug: None)
    monkeypatch.setattr(vizual_sandbox, "_write_override_config", lambda path: path)

    def _ensure_names(names, deploy_host, owner):
        calls.append(("name", list(names), deploy_host))
        return named

    monkeypatch.setattr(installation_names, "ensure_names", _ensure_names)

    class _Proc:
        returncode = 0
        stderr = ""

    def _run(argv, **kw):
        calls.append(("run", [a for a in argv if a.startswith("VIZUAL_PUBLIC_HOST=")]))
        return _Proc()

    monkeypatch.setattr(vizual_sandbox.subprocess, "run", _run)
    return vizual_sandbox.spin_up("career-asistent"), calls


@pytest.mark.parametrize("former", ["vizual-career-asistent.isnex.eu", "vizual-career-asistent.int.isnex.eu"])
def test_a_preview_running_under_a_former_name_gets_its_record_and_is_built_anew(monkeypatch, tmp_path, former):
    url, calls = _preview(monkeypatch, tmp_path, running_host=former)

    assert url == "https://vizual-career-asistent.icc.sk"
    assert calls == [
        ("rm", "vizual-career-asistent"),
        ("name", ["vizual-career-asistent.icc.sk"], None),
        ("run", ["VIZUAL_PUBLIC_HOST=vizual-career-asistent.icc.sk"]),
    ]


def test_a_preview_already_running_under_its_name_is_reused(monkeypatch, tmp_path):
    url, calls = _preview(monkeypatch, tmp_path, running_host="vizual-career-asistent.icc.sk")

    assert url == "https://vizual-career-asistent.icc.sk"
    assert calls == []


def test_a_preview_whose_name_cannot_lead_here_does_not_start(monkeypatch, tmp_path):
    refused = "Meno vizual-career-asistent.icc.sk má v Cloudflare vlastný záznam … — nasadenie nezačalo."

    with pytest.raises(RuntimeError, match="vlastný záznam"):
        _preview(monkeypatch, tmp_path, running_host=None, named=(False, refused))


def test_a_preview_under_a_former_name_is_not_current(monkeypatch, tmp_path):
    (tmp_path / "package.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(vizual_sandbox, "_resolve_frontend_path", lambda slug, fp, directory="frontend": tmp_path)
    monkeypatch.setattr(
        vizual_sandbox, "_running_dependencies", lambda name: vizual_sandbox.dependencies_fingerprint(tmp_path)
    )
    monkeypatch.setattr(vizual_sandbox, "_running_config", lambda name: vizual_sandbox.PREVIEW_CONFIG_VERSION)
    monkeypatch.setattr(vizual_sandbox, "reinstalled_since_start", lambda name, path: False)

    monkeypatch.setattr(vizual_sandbox, "_running_public_host", lambda name: "vizual-career-asistent.int.isnex.eu")
    assert vizual_sandbox.preview_is_current("career-asistent") is False
    monkeypatch.setattr(vizual_sandbox, "_running_public_host", lambda name: "vizual-career-asistent.icc.sk")
    assert vizual_sandbox.preview_is_current("career-asistent") is True


async def test_the_vizual_round_previews_in_icc_sk(db_session, monkeypatch):
    from tests.test_orchestrator_v2_vizual import _make_version, _msgs, _patch_spin_up, _seed_drawn, _seed_state

    version, project = _make_version(db_session)
    _seed_state(db_session, version.id, stage="vizual", actor="ai_agent")
    _seed_drawn(db_session, version.id)
    calls: dict = {}
    _patch_spin_up(monkeypatch, calls)

    await orchestrator.run_dispatch(db_session, version.id)

    assert calls["slug"] == project.slug
    assert "private" not in calls["kw"]
    [note] = [m for m in _msgs(db_session, version.id) if m.payload and m.payload.get("vizual_url")]
    assert note.payload["vizual_url"] == f"https://vizual-{project.slug}.icc.sk"
