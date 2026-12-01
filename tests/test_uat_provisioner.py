"""Tests for backend/services/uat_provisioner.py (v0.9.0 Phase 2, CR-1 + CR-2 + CR-3).

Derived from the spec's Self-verify (docs/specs/versions/v0.9.0/spec/phase-2-provisioner.md §Self-verify):
given nex-asistent's source compose (qdrant + BE + FE + internal nets + Ollama extra_hosts),
the provisioner renders a UAT compose that (a) includes ALL services incl. qdrant, (b) preserves
extra_hosts, (c) adds nex-proxy-net + the exact Traefik labels to FE+BE with the right internal ports,
(d) routes by Traefik not host ports. Plus derive_uat_slug cases, a 3-service render, and the
external-network guard (icc-deploy §5.3: only nex-proxy-net may be external — any other external
network is a hard provisioning error).
"""

from __future__ import annotations

import textwrap
from itertools import takewhile
from pathlib import Path

import pytest
import yaml

from backend.services import uat_provisioner as P

# A fixture shaped like nex-asistent's source compose, AUGMENTED with the frontend service the
# spec's self-verify describes (the live nex-asistent compose omits its buildable FE — see the DONE
# report gap note). qdrant + Ollama extra_hosts are the real nex-asistent shape. The real compose ALSO
# carries an external ``nex-network`` — but that is the prod-network-collision bug the §5.3 guard now
# rejects, so the happy-path fixture keeps only the internal ``nex-asistent-net``; the external-net bug
# lives in ``ASISTENT_COMPOSE_EXTERNAL_NET`` (the rejection test).
ASISTENT_COMPOSE = textwrap.dedent(
    """
    services:
      backend:
        build:
          context: .
          dockerfile: backend/Dockerfile
        container_name: nex-asistent-backend
        ports: ["10180:8000"]
        env_file: [.env]
        environment:
          DB_HOST: postgres
          QDRANT_URL: "http://qdrant:6333"
          OLLAMA_URL: "http://host.docker.internal:9132"
        extra_hosts:
          - "host.docker.internal:host-gateway"
        volumes:
          - nex-asistent-uploads:/data/uploads
        depends_on:
          postgres:
            condition: service_healthy
          qdrant:
            condition: service_healthy
        networks: [nex-asistent-net]
      frontend:
        build:
          context: ./frontend
          dockerfile: Dockerfile
        container_name: nex-asistent-frontend
        ports: ["10181:80"]
        depends_on:
          backend:
            condition: service_healthy
        networks: [nex-asistent-net]
      postgres:
        image: postgres:16-alpine
        container_name: nex-asistent-postgres
        environment:
          POSTGRES_DB: nex_asistent
          POSTGRES_USER: nex_asistent
          POSTGRES_PASSWORD: ${DB_PASSWORD}
        volumes:
          - nex-asistent-pg-data:/var/lib/postgresql/data
        networks: [nex-asistent-net]
      qdrant:
        image: qdrant/qdrant:v1.13.6
        container_name: nex-asistent-qdrant
        ports: ["10183:6333"]
        volumes:
          - nex-asistent-qdrant-data:/qdrant/storage
        networks: [nex-asistent-net]
    volumes:
      nex-asistent-pg-data:
      nex-asistent-qdrant-data:
      nex-asistent-uploads:
    networks:
      nex-asistent-net:
        driver: bridge
    """
)

# The real nex-asistent shape WITH the disallowed external ``nex-network`` (DB_HOST/container collision +
# cross-environment leak vector) — the §5.3 guard must reject this for ALL archetypes.
ASISTENT_COMPOSE_EXTERNAL_NET = ASISTENT_COMPOSE.replace(
    "    networks: [nex-asistent-net]\n  frontend:",
    "    networks: [nex-asistent-net, nex-network]\n  frontend:",
).replace(
    "networks:\n  nex-asistent-net:\n    driver: bridge\n",
    "networks:\n  nex-asistent-net:\n    driver: bridge\n  nex-network:\n    external: true\n",
)

THREE_SERVICE_COMPOSE = textwrap.dedent(
    """
    services:
      db:
        image: postgres:16-alpine
        environment:
          POSTGRES_USER: appuser
          POSTGRES_DB: appdb
          POSTGRES_PASSWORD: ${DB_PASSWORD}
      backend:
        build:
          context: .
          dockerfile: backend/Dockerfile
        ports: ["8000:8000"]
        env_file: [.env]
        depends_on:
          db:
            condition: service_healthy
      frontend:
        build:
          context: ./frontend
        ports: ["3000:80"]
        depends_on:
          backend:
            condition: service_healthy
    """
)


def _make_project(
    tmp_path: Path,
    slug: str,
    compose: str,
    *,
    env_example: str | None = None,
    pyproject: str | None = None,
    backend_pyproject: str | None = None,
) -> Path:
    project_path = tmp_path / "projects" / slug
    project_path.mkdir(parents=True)
    (project_path / "docker-compose.yml").write_text(compose)
    if env_example is not None:
        (project_path / ".env.example").write_text(env_example)
    if pyproject is not None:
        (project_path / "pyproject.toml").write_text(pyproject)
    if backend_pyproject is not None:
        (project_path / "backend").mkdir(parents=True, exist_ok=True)
        (project_path / "backend" / "pyproject.toml").write_text(backend_pyproject)
    return project_path


def _provision(tmp_path, project_slug, uat_slug, compose, **kw):
    _make_project(
        tmp_path,
        project_slug,
        compose,
        env_example=kw.pop("env_example", None),
        pyproject=kw.pop("pyproject", None),
        backend_pyproject=kw.pop("backend_pyproject", None),
    )
    return P.provision_uat(
        project_slug,
        uat_slug,
        projects_root=tmp_path / "projects",
        uat_root=tmp_path / "uat",
        **kw,
    )


# ---------- CR-3: derive_uat_slug ----------


@pytest.mark.parametrize(
    "slug, expected",
    [
        ("nex-ledger", "ledger"),
        ("nex-inbox", "inbox"),
        ("nex-asistent", "asistent"),
        ("demo", "demo"),  # no prefix → unchanged
        ("nex-nex-thing", "nex-thing"),  # only ONE leading nex- stripped
    ],
)
def test_derive_uat_slug_cases(slug, expected):
    assert P.derive_uat_slug(slug) == expected


def test_derive_uat_slug_accepts_project_object():
    class _P:
        slug = "nex-ledger"

    assert P.derive_uat_slug(_P()) == "ledger"


def test_derive_uat_slug_rejects_invalid_result():
    with pytest.raises(ValueError):
        P.derive_uat_slug("BAD/slug")


# ---------- CR-1: generalized N-service passthrough (nex-asistent shape) ----------


def test_provision_includes_all_services_incl_qdrant(tmp_path):
    res = _provision(tmp_path, "nex-asistent", "asistent", ASISTENT_COMPOSE)
    data = yaml.safe_load(res.compose_path.read_text())
    assert set(data["services"]) == {"backend", "frontend", "postgres", "qdrant"}
    assert res.services == ["backend", "frontend", "postgres", "qdrant"]


def test_provision_preserves_extra_hosts(tmp_path):
    res = _provision(tmp_path, "nex-asistent", "asistent", ASISTENT_COMPOSE)
    data = yaml.safe_load(res.compose_path.read_text())
    # Ollama host-gateway survives.
    assert "host.docker.internal:host-gateway" in data["services"]["backend"]["extra_hosts"]
    # The internal net is kept (name stripped so it cannot collide with the source project).
    assert "nex-asistent-net" in data["networks"]
    assert "nex-asistent-net" in data["services"]["backend"]["networks"]


def test_provision_rejects_disallowed_external_network(tmp_path):
    """icc-deploy §5.3: an external network other than nex-proxy-net (nex-asistent's ``nex-network``) is a
    hard provisioning error for ALL archetypes — the prod-network collision/leak fix. Catch, don't strip."""
    with pytest.raises(ValueError, match="nex-network"):
        _provision(tmp_path, "nex-asistent", "asistent", ASISTENT_COMPOSE_EXTERNAL_NET)


def test_provision_allows_nex_proxy_net_external_in_source(tmp_path):
    """A source that already declares ``nex-proxy-net`` external is allowed and produces exactly ONE
    external nex-proxy-net entry (no duplication, no error)."""
    compose = ASISTENT_COMPOSE.replace(
        "networks:\n  nex-asistent-net:\n    driver: bridge\n",
        "networks:\n  nex-asistent-net:\n    driver: bridge\n  nex-proxy-net:\n    external: true\n",
    )
    res = _provision(tmp_path, "nex-asistent", "asistent", compose)
    data = yaml.safe_load(res.compose_path.read_text())
    assert data["networks"]["nex-proxy-net"] == {"external": True}


def test_provision_adds_proxy_network_and_exact_traefik_labels(tmp_path):
    res = _provision(tmp_path, "nex-asistent", "asistent", ASISTENT_COMPOSE)
    data = yaml.safe_load(res.compose_path.read_text())

    assert data["networks"]["nex-proxy-net"] == {"external": True}
    assert "nex-proxy-net" in data["services"]["frontend"]["networks"]
    assert "nex-proxy-net" in data["services"]["backend"]["networks"]

    # Exact FE labels (catch-all Host route @ priority 10, FE internal port 80).
    assert data["services"]["frontend"]["labels"] == [
        "traefik.enable=true",
        "traefik.docker.network=nex-proxy-net",
        "traefik.http.routers.uat-asistent.rule=Host(`uat-asistent.isnex.eu`)",
        "traefik.http.routers.uat-asistent.entrypoints=web",
        "traefik.http.routers.uat-asistent.priority=10",
        "traefik.http.services.uat-asistent.loadbalancer.server.port=80",
    ]
    # Exact BE labels (/api PathPrefix @ priority 20, BE internal port 8000 — container side of 10180:8000).
    assert data["services"]["backend"]["labels"] == [
        "traefik.enable=true",
        "traefik.docker.network=nex-proxy-net",
        "traefik.http.routers.uat-asistent-api.rule=Host(`uat-asistent.isnex.eu`) && PathPrefix(`/api`)",
        "traefik.http.routers.uat-asistent-api.entrypoints=web",
        "traefik.http.routers.uat-asistent-api.priority=20",
        "traefik.http.services.uat-asistent-api.loadbalancer.server.port=8000",
    ]


def test_provision_routes_by_traefik_not_host_ports(tmp_path):
    """By default (no loopback base) NO service binds a host port — Traefik routes by network."""
    res = _provision(tmp_path, "nex-asistent", "asistent", ASISTENT_COMPOSE)
    data = yaml.safe_load(res.compose_path.read_text())
    for name, svc in data["services"].items():
        assert "ports" not in svc, f"{name} must not bind host ports (Traefik routing)"


def test_provision_renames_containers_and_built_images(tmp_path):
    res = _provision(tmp_path, "nex-asistent", "asistent", ASISTENT_COMPOSE)
    data = yaml.safe_load(res.compose_path.read_text())
    assert data["name"] == "uat-asistent"
    assert data["services"]["backend"]["container_name"] == "uat-asistent-backend"
    # ICCINT-103: obraz nesie ČÍSLO NASADENEJ VERZIE, nie ``latest`` — pri ``latest`` by po ďalšom
    # zostavení tá istá inštalácia po reštarte nabehla na iný kód. ``v0.0.0-dev`` je predvolená
    # verzia ``provision_uat``, ktorú táto skúška nemení.
    assert data["services"]["backend"]["image"] == "uat-asistent-backend:v0.0.0-dev"
    assert data["services"]["qdrant"]["container_name"] == "uat-asistent-qdrant"
    # Pull-through image preserved (qdrant not rebuilt).
    assert data["services"]["qdrant"]["image"] == "qdrant/qdrant:v1.13.6"
    # DEV-11: a UAT installation comes back after a server restart, like PROD (Director 15.07.2026).
    for svc in data["services"].values():
        assert svc["restart"] == "unless-stopped"


def test_provision_absolutizes_build_context(tmp_path):
    res = _provision(tmp_path, "nex-asistent", "asistent", ASISTENT_COMPOSE)
    data = yaml.safe_load(res.compose_path.read_text())
    project_path = str(tmp_path / "projects" / "nex-asistent")
    assert data["services"]["backend"]["build"]["context"] == project_path
    assert data["services"]["frontend"]["build"]["context"] == str(Path(project_path) / "frontend")


def test_provision_forces_synthetic_db_password(tmp_path):
    res = _provision(tmp_path, "nex-asistent", "asistent", ASISTENT_COMPOSE)
    data = yaml.safe_load(res.compose_path.read_text())
    # DB password is sourced from .env (never the source ${DB_PASSWORD} passthrough).
    assert data["services"]["postgres"]["environment"]["POSTGRES_PASSWORD"] == "${POSTGRES_PASSWORD}"


def test_provision_result_reports_roles_and_ports(tmp_path):
    res = _provision(tmp_path, "nex-asistent", "asistent", ASISTENT_COMPOSE)
    assert res.fe_service == "frontend"
    assert res.be_service == "backend"
    assert res.db_service == "postgres"
    assert res.be_internal_port == 8000
    assert res.fe_internal_port == 80
    assert res.warnings == []


# ---------- .env synthesis (§4) ----------


def test_env_has_synthetic_db_creds_and_chmod_600(tmp_path):
    res = _provision(tmp_path, "nex-asistent", "asistent", ASISTENT_COMPOSE)
    env = res.env_path.read_text()
    assert "POSTGRES_USER=nex_asistent" in env
    assert "POSTGRES_DB=nex_asistent" in env
    # POSTGRES_PASSWORD + DB_PASSWORD share one synthetic value (no ${...} left).
    pw_lines = {ln.split("=", 1)[1] for ln in env.splitlines() if ln.startswith(("POSTGRES_PASSWORD=", "DB_PASSWORD="))}
    assert len(pw_lines) == 1 and "${" not in next(iter(pw_lines))
    assert len(next(iter(pw_lines))) >= 32
    assert oct(res.env_path.stat().st_mode)[-3:] == "600"


def test_database_url_preserves_source_sqlalchemy_dialect():
    """The rewritten UAT DATABASE_URL keeps the source dialect (e.g. ``+pg8000``). A bare
    ``postgresql://`` makes SQLAlchemy default to psycopg2 → a pg8000-only project's migrate
    service dies "No module named 'psycopg2'" (gate-g-hardening followup, nex-manager dogfood)."""
    pg8000 = P._rewrite_db_connection_var(
        "DATABASE_URL",
        "postgresql+pg8000://old:oldpw@db:5432/nexmanager",
        user="u",
        db_name="nexmanager",
        password="newpw",
        db_host="db",
    )
    assert pg8000 == f"postgresql+pg8000://u:newpw@db:{P.UAT_DB_PORT}/nexmanager"
    assert "oldpw" not in pg8000  # source creds rewritten, dialect preserved
    bare = P._rewrite_db_connection_var(
        "DATABASE_URL", "postgresql://u:p@db/x", user="u", db_name="x", password="p", db_host="db"
    )
    assert bare.startswith("postgresql://") and "+pg8000" not in bare  # bare source stays bare


def test_env_secrets_synthetic_and_var_placeholder(tmp_path):
    env_example = "JWT_SECRET_KEY=\nLLM_API_TOKEN=${LLM_API_TOKEN}\nPLAIN_SETTING=keepme\n"
    res = _provision(tmp_path, "nex-asistent", "asistent", ASISTENT_COMPOSE, env_example=env_example)
    env = {ln.split("=", 1)[0]: ln.split("=", 1)[1] for ln in res.env_path.read_text().splitlines() if "=" in ln}
    # *_KEY → base64 (decodes to 32 bytes); ${VAR} → placeholder; plain value preserved.
    import base64

    assert len(base64.b64decode(env["JWT_SECRET_KEY"], validate=True)) == 32
    # ICCINT-67: tajomstvo už NEDOSTÁVA známu zástupnú hodnotu — tá je konštanta v našom kóde a aplikácia,
    # ktorej pravidlo je „prázdne = zamknuté", ju číta ako odomknuté. Na verejnom UAT to 06.09.2026
    # pustilo dnu kohokoľvek. Zmysel testu zostáva (default sa nesmie dostať von, medzera je označená),
    # mení sa forma: skutočná náhodná hodnota nesie ten istý odkaz a neotvára nič.
    assert env["LLM_API_TOKEN"] != "__UAT_SYNTHETIC__"
    assert len(env["LLM_API_TOKEN"]) >= 32
    assert env["PLAIN_SETTING"] == "keepme"


def test_a_secret_nobody_supplied_is_named_with_the_way_to_supply_it(tmp_path):
    """DEV-129: Career Asistent's BACKUP_SSH_KEY (a key that must match the backup target) got a random value that is
    valid nowhere. The warning names the secrets and says how a project marks the one that must match another system,
    so the Manažér supplies it and the cockpit stops inventing it."""
    env_example = "SESSION_SECRET=\nBACKUP_SSH_KEY=\n# @customer-secret: „Heslo k pošte“\nSMTP_PASSWORD=\n"
    res = _provision(tmp_path, "nex-asistent", "asistent", ASISTENT_COMPOSE, env_example=env_example)
    [said] = [w for w in res.warnings if w.startswith("Tieto tajomstvá nikto nedodal")]
    assert said == (
        "Tieto tajomstvá nikto nedodal, tak dostali náhodné hodnoty: BACKUP_SSH_KEY, SESSION_SECRET. Aplikácia je "
        "bezpečná (nič nie je otvorené). Ak však niektoré musí sedieť s iným systémom (napríklad kľúč na cieľ "
        "zálohy), náhodná hodnota nikde neplatí — projekt ho má v .env.example označiť „# @customer-secret“; potom "
        "ho zadáš pri zákazníkovi a NEX Studio Visual ho nevymyslí."
    )
    env = {ln.split("=", 1)[0]: ln.split("=", 1)[1] for ln in res.env_path.read_text().splitlines() if "=" in ln}
    assert "SMTP_PASSWORD" not in env or env["SMTP_PASSWORD"] == ""  # marked: never invented


def test_env_honours_var_default_for_nonsecret(tmp_path):
    """v4.0.18: a NON-secret ``${VAR:-default}`` renders the compose DEFAULT — not the __UAT_SYNTHETIC__
    placeholder, which crashed apps that VALIDATE the value (nex-shopify UAT 2026-07-20: the backend exited 1
    because genesis_source ∈ {mock,http} rejected __UAT_SYNTHETIC__). A bare ${VAR} and secrets stay synthetic."""
    env_example = (
        "GENESIS_SOURCE=${GENESIS_SOURCE:-mock}\n"
        "SHOPIFY_SOURCE=${SHOPIFY_SOURCE:-fake}\n"
        "BARE_UNKNOWN=${BARE_UNKNOWN}\n"
        "API_TOKEN=${API_TOKEN:-should-not-leak}\n"
    )
    res = _provision(tmp_path, "nex-asistent", "asistent", ASISTENT_COMPOSE, env_example=env_example)
    env = {ln.split("=", 1)[0]: ln.split("=", 1)[1] for ln in res.env_path.read_text().splitlines() if "=" in ln}
    assert env["GENESIS_SOURCE"] == "mock"  # the compose default is honoured (was __UAT_SYNTHETIC__ → app crash)
    assert env["SHOPIFY_SOURCE"] == "fake"
    assert env["BARE_UNKNOWN"] == "__UAT_SYNTHETIC__"  # no default → genuine unknown → synthetic
    # A SECRET never carries its compose default into UAT — that part is unchanged and is what this line
    # guards. Only the FORM of "nobody supplied this" changed: a real random value instead of the constant.
    assert "should-not-leak" not in env["API_TOKEN"]
    assert env["API_TOKEN"] != "__UAT_SYNTHETIC__"


def test_env_never_contains_var_expansion_for_secrets(tmp_path):
    res = _provision(tmp_path, "nex-asistent", "asistent", ASISTENT_COMPOSE)
    assert "${" not in res.env_path.read_text()


# ---------- Redeploy preservation ----------


def test_redeploy_preserves_secrets_and_extra_hosts(tmp_path):
    # First provision establishes the instance.
    res1 = _provision(tmp_path, "nex-asistent", "asistent", ASISTENT_COMPOSE)
    env1 = {ln.split("=", 1)[0]: ln.split("=", 1)[1] for ln in res1.env_path.read_text().splitlines() if "=" in ln}

    # Simulate a live instance that grew an extra host (IMAP hairpin) on the backend. The generated-by
    # header is written back with it: it is the instance's provenance mark, and a compose without it is
    # (correctly) refused as somebody else's deployment — see tests/test_provisioner_overwrite_guard.py.
    text1 = res1.compose_path.read_text()
    header = "".join(f"{ln}\n" for ln in takewhile(lambda ln: ln.startswith("#"), text1.splitlines()))
    compose1 = yaml.safe_load(text1)
    compose1["services"]["backend"].setdefault("extra_hosts", []).append("mail.isnex.eu:192.168.55.250")
    res1.compose_path.write_text(header + yaml.safe_dump(compose1, sort_keys=False))

    # Redeploy (default — preserve).
    res2 = P.provision_uat("nex-asistent", "asistent", projects_root=tmp_path / "projects", uat_root=tmp_path / "uat")
    assert res2.is_redeploy is True
    env2 = {ln.split("=", 1)[0]: ln.split("=", 1)[1] for ln in res2.env_path.read_text().splitlines() if "=" in ln}
    assert env2["POSTGRES_PASSWORD"] == env1["POSTGRES_PASSWORD"]  # DB password preserved
    data2 = yaml.safe_load(res2.compose_path.read_text())
    assert "mail.isnex.eu:192.168.55.250" in data2["services"]["backend"]["extra_hosts"]
    assert "host.docker.internal:host-gateway" in data2["services"]["backend"]["extra_hosts"]


def test_rotate_secrets_forces_fresh(tmp_path):
    res1 = _provision(tmp_path, "nex-asistent", "asistent", ASISTENT_COMPOSE)
    env1 = {ln.split("=", 1)[0]: ln.split("=", 1)[1] for ln in res1.env_path.read_text().splitlines() if "=" in ln}
    res2 = P.provision_uat(
        "nex-asistent",
        "asistent",
        projects_root=tmp_path / "projects",
        uat_root=tmp_path / "uat",
        rotate_secrets=True,
    )
    assert res2.is_redeploy is False
    env2 = {ln.split("=", 1)[0]: ln.split("=", 1)[1] for ln in res2.env_path.read_text().splitlines() if "=" in ln}
    assert env2["POSTGRES_PASSWORD"] != env1["POSTGRES_PASSWORD"]  # rotated


# ---------- Loopback debug ports (CLI path) ----------


def test_loopback_base_port_binds_fe_be_db(tmp_path):
    res = _provision(tmp_path, "nex-asistent", "asistent", ASISTENT_COMPOSE, loopback_base_port=19500)
    data = yaml.safe_load(res.compose_path.read_text())
    assert data["services"]["frontend"]["ports"] == ["127.0.0.1:19500:80"]
    assert data["services"]["backend"]["ports"] == ["127.0.0.1:19600:8000"]
    assert data["services"]["postgres"]["ports"] == ["127.0.0.1:19700:5432"]
    # Non-FE/BE/DB services still get no host port.
    assert "ports" not in data["services"]["qdrant"]


# ---------- 3-service render (CLI parity) + valid YAML ----------


def test_three_service_render_is_valid_and_labelled(tmp_path):
    res = _provision(tmp_path, "dev", "dev", THREE_SERVICE_COMPOSE)
    data = yaml.safe_load(res.compose_path.read_text())  # parses → valid compose YAML
    assert set(data["services"]) == {"db", "backend", "frontend"}
    assert res.db_service == "db"
    assert "traefik.http.routers.uat-dev.rule=Host(`uat-dev.isnex.eu`)" in data["services"]["frontend"]["labels"]
    assert (
        "traefik.http.routers.uat-dev-api.rule=Host(`uat-dev.isnex.eu`) && PathPrefix(`/api`)"
        in data["services"]["backend"]["labels"]
    )


# ---------- Role detection by convention (non-standard names) ----------


def test_identify_roles_by_image_and_build_not_just_name(tmp_path):
    compose = textwrap.dedent(
        """
        services:
          api:
            build:
              context: .
              dockerfile: backend/Dockerfile
            ports: ["8000:8000"]
          web:
            image: nginx:1.27-alpine
            ports: ["80:80"]
          store:
            image: postgres:16-alpine
        """
    )
    roles = P.identify_service_roles(yaml.safe_load(compose)["services"])
    assert roles["backend"] == "api"  # build points at backend/
    assert roles["frontend"] == "web"  # nginx image
    assert roles["db"] == "store"  # postgres image


# ---------- provision_uat guards + warnings ----------


def test_provision_warns_when_no_frontend_service(tmp_path):
    """The REAL nex-asistent shape (no FE service) → render succeeds but warns (no default route)."""
    no_fe = textwrap.dedent(
        """
        services:
          backend:
            build: { context: . }
            ports: ["8000:8000"]
          postgres:
            image: postgres:16-alpine
        """
    )
    res = _provision(tmp_path, "nex-asistent", "asistent", no_fe)
    assert res.fe_service is None
    assert any("no frontend service" in w for w in res.warnings)


def test_provision_missing_project_dir_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        P.provision_uat("ghost", "ghost", projects_root=tmp_path / "projects", uat_root=tmp_path / "uat")


def test_provision_missing_source_compose_raises(tmp_path):
    (tmp_path / "projects" / "dev").mkdir(parents=True)
    with pytest.raises(FileNotFoundError):
        P.provision_uat("dev", "dev", projects_root=tmp_path / "projects", uat_root=tmp_path / "uat")


# ---------- health-path resolution ----------


def test_resolve_health_path_from_compose_healthcheck(tmp_path):
    svc = {"healthcheck": {"test": ["CMD", "curl", "-sf", "http://localhost:8000/api/v1/health"]}}
    assert P.resolve_be_health_path(svc, tmp_path) == "/api/v1/health"


def test_resolve_health_path_from_dockerfile(tmp_path):
    project = tmp_path / "proj"
    (project / "backend").mkdir(parents=True)
    (project / "backend" / "Dockerfile").write_text(
        "FROM x\nHEALTHCHECK CMD curl -sf http://127.0.0.1:8000/api/v1/health || exit 1\n"
    )
    svc = {"build": {"context": ".", "dockerfile": "backend/Dockerfile"}}
    assert P.resolve_be_health_path(svc, project) == "/api/v1/health"


def test_resolve_health_path_defaults(tmp_path):
    assert P.resolve_be_health_path({}, tmp_path) == "/health"
    assert P.resolve_be_health_path(None, tmp_path) == "/health"


# ---------- CR-2: teardown_uat + reclaim_port (project-delete orphan prevention) ----------


class _Proc:
    def __init__(self, returncode=0, stdout=""):
        self.returncode = returncode
        self.stdout = stdout


def test_teardown_uat_compose_present_runs_down_and_reclaims(tmp_path, monkeypatch):
    import json

    uat_root = tmp_path / "uat"
    (uat_root / "asistent").mkdir(parents=True)
    (uat_root / "asistent" / "docker-compose.yml").write_text("name: uat-asistent\nservices: {}\n")
    state = tmp_path / ".uat-ports.json"
    state.write_text('{"asistent": 19500, "other": 19501}')

    captured = {}

    def _run(cmd, **kw):
        captured["cmd"] = cmd
        return _Proc(returncode=0)

    monkeypatch.setattr(P.subprocess, "run", _run)
    ok, detail = P.teardown_uat("asistent", uat_root=uat_root, port_state_file=state)

    assert ok is True and detail == "OK"
    assert captured["cmd"][:3] == ["docker", "compose", "-f"]
    assert "down" in captured["cmd"] and "-v" in captured["cmd"]
    assert str(uat_root / "asistent" / "docker-compose.yml") in captured["cmd"]
    remaining = json.loads(state.read_text())
    assert "asistent" not in remaining and remaining == {"other": 19501}  # only this slug's port reclaimed


def test_teardown_uat_compose_absent_is_noop_but_reclaims_port(tmp_path, monkeypatch):
    import json

    uat_root = tmp_path / "uat"  # no compose at all
    state = tmp_path / ".uat-ports.json"
    state.write_text('{"gone": 19500}')

    def _run(*a, **kw):
        raise AssertionError("docker must NOT run when there is no compose")

    monkeypatch.setattr(P.subprocess, "run", _run)
    ok, detail = P.teardown_uat("gone", uat_root=uat_root, port_state_file=state)

    assert ok is True and "nothing to tear down" in detail
    assert json.loads(state.read_text()) == {}  # port still reclaimed


def test_teardown_uat_nonzero_returns_failure(tmp_path, monkeypatch):
    uat_root = tmp_path / "uat"
    (uat_root / "x").mkdir(parents=True)
    (uat_root / "x" / "docker-compose.yml").write_text("services: {}\n")
    monkeypatch.setattr(P.subprocess, "run", lambda *a, **kw: _Proc(returncode=1, stdout="boom failure"))
    ok, detail = P.teardown_uat("x", uat_root=uat_root, port_state_file=tmp_path / ".p.json")
    assert ok is False and "exit 1" in detail and "boom failure" in detail


def test_teardown_uat_spawn_error_never_raises(tmp_path, monkeypatch):
    uat_root = tmp_path / "uat"
    (uat_root / "x").mkdir(parents=True)
    (uat_root / "x" / "docker-compose.yml").write_text("services: {}\n")

    def _boom(*a, **kw):
        raise OSError("docker binary missing")

    monkeypatch.setattr(P.subprocess, "run", _boom)
    ok, detail = P.teardown_uat("x", uat_root=uat_root, port_state_file=tmp_path / ".p.json")
    assert ok is False and "failed to run" in detail


def test_teardown_uat_invalid_slug_returns_false(tmp_path):
    ok, detail = P.teardown_uat("BAD/slug", uat_root=tmp_path)
    assert ok is False and "invalid uat_slug" in detail


def test_reclaim_port_removes_and_handles_missing(tmp_path):
    import json

    state = tmp_path / ".uat-ports.json"
    state.write_text('{"a": 19500, "b": 19501}')
    assert P.reclaim_port("a", port_state_file=state) is True
    assert json.loads(state.read_text()) == {"b": 19501}
    assert P.reclaim_port("missing", port_state_file=state) is False  # slug not present
    assert P.reclaim_port("a", port_state_file=tmp_path / "nope.json") is False  # no state file


# ---------- CR-1 (H1): driver↔URL self-validation guard ----------
#
# The nex-manager dogfood bug: the app ships pg8000 only, but a bare ``postgresql://`` makes SQLAlchemy
# default to the absent psycopg2 → the UAT migrate service dies "No module named 'psycopg2'". The guard
# fails LOUD at provision time for that unambiguous signature and WARNs everywhere ambiguous.

_PG8000_PYPROJECT = textwrap.dedent(
    """
    [tool.poetry.dependencies]
    python = "^3.12"
    sqlalchemy = "^2.0"
    pg8000 = "^1.31"
    """
)
_PSYCOPG2_PYPROJECT = textwrap.dedent(
    """
    [tool.poetry.dependencies]
    python = "^3.12"
    psycopg2-binary = "^2.9"
    """
)
_ASYNCPG_PYPROJECT = textwrap.dedent(
    """
    [tool.poetry.dependencies]
    python = "^3.12"
    asyncpg = "^0.29"
    """
)
_BARE_URL_ENV = "DATABASE_URL=postgresql://app:secret@db:5432/app\n"
_PG8000_URL_ENV = "DATABASE_URL=postgresql+pg8000://app:secret@db:5432/app\n"


def test_provision_fails_when_bare_url_but_project_ships_pg8000_only(tmp_path):
    """The exact nex-manager bug: pg8000-only project + a bare postgresql:// source URL → FAIL at provision
    time, and NOTHING is written (fail-before-write)."""
    with pytest.raises(ValueError, match="pg8000"):
        _provision(
            tmp_path,
            "nex-manager",
            "manager",
            THREE_SERVICE_COMPOSE,
            env_example=_BARE_URL_ENV,
            backend_pyproject=_PG8000_PYPROJECT,
        )
    # Fail-before-write: no UAT .env / compose was rendered.
    assert not (tmp_path / "uat" / "manager" / ".env").exists()
    assert not (tmp_path / "uat" / "manager" / "docker-compose.yml").exists()


def test_provision_ok_when_source_url_has_pg8000_driver(tmp_path):
    """The post-0033d36 happy path: pg8000 declared + ``postgresql+pg8000://`` source → succeeds, no warning."""
    res = _provision(
        tmp_path,
        "nex-manager",
        "manager",
        THREE_SERVICE_COMPOSE,
        env_example=_PG8000_URL_ENV,
        backend_pyproject=_PG8000_PYPROJECT,
    )
    assert (res.uat_dir / ".env").is_file()
    assert not any("pg8000" in w or "driver" in w.lower() for w in res.warnings)
    # The rendered URL keeps the +pg8000 dialect.
    env = res.env_path.read_text()
    assert "DATABASE_URL=postgresql+pg8000://" in env


def test_provision_allows_bare_url_for_asyncpg_only_project(tmp_path):
    """nex-ledger regression guard: an asyncpg-only project (no SQLAlchemy pg driver) + a bare URL → the set
    is EMPTY, so it WARNs but NEVER fails."""
    res = _provision(
        tmp_path,
        "nex-ledger",
        "ledger",
        THREE_SERVICE_COMPOSE,
        env_example=_BARE_URL_ENV,
        backend_pyproject=_ASYNCPG_PYPROJECT,
    )
    assert (res.uat_dir / ".env").is_file()  # no raise — provisioned


def test_provision_allows_bare_url_when_psycopg2_shipped(tmp_path):
    """psycopg2-binary declared + a bare URL → legitimate (psycopg2 IS the SQLAlchemy default) → no warning."""
    res = _provision(
        tmp_path,
        "demo",
        "demo",
        THREE_SERVICE_COMPOSE,
        env_example=_BARE_URL_ENV,
        backend_pyproject=_PSYCOPG2_PYPROJECT,
    )
    assert (res.uat_dir / ".env").is_file()
    assert res.warnings == []


def test_provision_warns_when_pyproject_undetectable(tmp_path):
    """No parsable pyproject + a bare URL → succeeds with a "could not verify" warning (no false FAIL)."""
    res = _provision(tmp_path, "demo", "demo", THREE_SERVICE_COMPOSE, env_example=_BARE_URL_ENV)
    assert (res.uat_dir / ".env").is_file()
    assert any("could not verify" in w for w in res.warnings)


def test_provision_skips_non_postgres_urls(tmp_path):
    """A sqlite:// URL is out of scope even with a pg8000 pyproject → no raise, no driver warning."""
    res = _provision(
        tmp_path,
        "demo",
        "demo",
        THREE_SERVICE_COMPOSE,
        env_example="DATABASE_URL=sqlite:///./app.db\n",
        backend_pyproject=_PG8000_PYPROJECT,
    )
    assert (res.uat_dir / ".env").is_file()
    assert res.warnings == []


def test_validate_rendered_db_drivers_multiple_db_url_vars():
    """A second ``*_DATABASE_URL`` var is checked too: a bare READ_DATABASE_URL with a pg8000-only project
    yields exactly one FAIL; the primary +pg8000 DATABASE_URL is fine."""
    env = "DATABASE_URL=postgresql+pg8000://u:p@db:5432/x\nREAD_DATABASE_URL=postgresql://u:p@db:5432/x\n"
    fails, warns = P.validate_rendered_db_drivers(env, {"pg8000"}, project_slug="nex-manager")
    assert len(fails) == 1
    assert "pg8000" in fails[0]
    assert warns == []


def test_detect_sqlalchemy_pg_drivers_root_pyproject_fallback(tmp_path):
    """No backend/pyproject.toml → fall back to the root pyproject (nex-asistent/nex-studio layout)."""
    project = tmp_path / "proj"
    project.mkdir()
    (project / "pyproject.toml").write_text(_PG8000_PYPROJECT)
    assert P.detect_sqlalchemy_pg_drivers(project) == {"pg8000"}


def test_detect_sqlalchemy_pg_drivers_pep621(tmp_path):
    """A PEP-621 ``[project].dependencies`` list parses (bare name taken up to the first version specifier)."""
    project = tmp_path / "proj"
    project.mkdir()
    (project / "pyproject.toml").write_text(
        textwrap.dedent(
            """
            [project]
            name = "demo"
            dependencies = ["pg8000>=1.31", "fastapi"]
            """
        )
    )
    assert P.detect_sqlalchemy_pg_drivers(project) == {"pg8000"}


def test_detect_sqlalchemy_pg_drivers_poetry_group_and_pep621_extra(tmp_path):
    """Scope-widen (Director 2026-06-23): a pg driver declared in a Poetry GROUP, a PEP-621 optional-deps
    EXTRA, or a PEP-735 dependency-group is detected too — else a real bare-URL + pg8000 bug would be
    downgraded to a WARN. Both forms detect, and a bare DATABASE_URL with such a pyproject FAILs (not WARN)."""
    _POETRY_GROUP = textwrap.dedent(
        """
        [tool.poetry.dependencies]
        python = "^3.12"

        [tool.poetry.group.db.dependencies]
        pg8000 = "^1.31"
        """
    )
    # (a) pg8000 declared ONLY in a Poetry 1.2+ group.
    group_proj = tmp_path / "g"
    group_proj.mkdir()
    (group_proj / "pyproject.toml").write_text(_POETRY_GROUP)
    assert P.detect_sqlalchemy_pg_drivers(group_proj) == {"pg8000"}

    # (b) pg8000 declared ONLY in a PEP-621 [project.optional-dependencies] extra.
    extra_proj = tmp_path / "e"
    extra_proj.mkdir()
    (extra_proj / "pyproject.toml").write_text(
        textwrap.dedent(
            """
            [project]
            name = "demo"
            dependencies = ["fastapi"]
            [project.optional-dependencies]
            db = ["pg8000>=1.31; python_version >= '3.8'"]
            """
        )
    )
    assert P.detect_sqlalchemy_pg_drivers(extra_proj) == {"pg8000"}

    # (c) pg8000 declared ONLY in a PEP-735 [dependency-groups] list.
    pep735_proj = tmp_path / "p"
    pep735_proj.mkdir()
    (pep735_proj / "pyproject.toml").write_text(
        textwrap.dedent(
            """
            [dependency-groups]
            db = ["pg8000>=1.31"]
            """
        )
    )
    assert P.detect_sqlalchemy_pg_drivers(pep735_proj) == {"pg8000"}

    # End-to-end: a bare DATABASE_URL with pg8000 in a group FAILs at provision time (not a WARN).
    with pytest.raises(ValueError, match="pg8000"):
        _provision(
            tmp_path,
            "nex-grp",
            "grp",
            THREE_SERVICE_COMPOSE,
            env_example=_BARE_URL_ENV,
            backend_pyproject=_POETRY_GROUP,
        )
