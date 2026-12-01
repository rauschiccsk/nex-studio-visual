"""DEV-585 — a setting that links an app to another app of the same customer is written by the cockpit at the deploy,
from that app's installation in the same environment (UAT from UAT, PROD from PROD), never asked of the Manažér.

01.12.2026 NEX Finance asked the Manažér for „Adresa NEX DualBook (PROD k PROD, UAT k UAT)“ and the key of NEX
DualBook's interface: one value of the customer's card for UAT and PROD, and NEX DualBook ran nowhere yet. Director:
„Ak nejaké nastavenia chýbajú Sprievodca musí ich vypítať, aby nebolo potrebné opustiť Sprievodcu“ — on the proposal
that NEX Studio Visual fills such links itself: „Súhlasím“.
"""

from __future__ import annotations

from pathlib import Path

from backend.services import env_contract, remote_instance
from backend.services import uat_provisioner as P

DUALBOOK = """
name: uat-mager-dualbook
services:
  backend:
    container_name: uat-mager-dualbook-backend
    labels:
      - traefik.http.services.uat-mager-dualbook-backend.loadbalancer.server.port=8000
"""
FINANCE = """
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
  frontend:
    build:
      context: ./frontend
"""
LINKS = (
    "SECRET_KEY=change-me\n"
    "# @app-url required: nex-dualbook\n"
    "NEX_DUALBOOK_BASE_URL=\n"
    "# @app-secret required: nex-dualbook NEX_FINANCE_API_KEY\n"
    "NEX_DUALBOOK_API_KEY=\n"
)
#: Stands in for the key NEX DualBook made for NEX Finance — never a real one.
DUALBOOK_KEY = "dualbook-made-this-for-finance"


def _finance(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(P, "_docker_image_exists", lambda image: True)
    project = tmp_path / "projects" / "nex-finance"
    project.mkdir(parents=True)
    (project / "docker-compose.yml").write_text(FINANCE, encoding="utf-8")
    (project / ".env.example").write_text(LINKS, encoding="utf-8")


def _dualbook_installed(tmp_path: Path) -> Path:
    here = tmp_path / "uat" / "mager" / "nex-dualbook"
    here.mkdir(parents=True)
    (here / "docker-compose.yml").write_text(DUALBOOK, encoding="utf-8")
    (here / ".env").write_text(f"NEX_FINANCE_API_KEY={DUALBOOK_KEY}\nOTHER=x\n", encoding="utf-8")
    return here


def _deploy(tmp_path: Path):
    return P.provision_uat(
        "nex-finance",
        "mager",
        projects_root=tmp_path / "projects",
        uat_root=tmp_path / "uat",
        customer_slug="mager",
        app="finance",
        full_project_slug="nex-finance",
        version="0.1.0",
    )


# --- the markers ------------------------------------------------------------------------------------------------------


def test_the_markers_name_the_app_and_its_variable_and_ask_the_manazer_nothing() -> None:
    contract = env_contract.parse(LINKS)

    assert [(s.key, s.kind, s.required, s.project, s.variable) for s in contract.app_links] == [
        ("NEX_DUALBOOK_BASE_URL", env_contract.APP_URL, True, "nex-dualbook", ""),
        ("NEX_DUALBOOK_API_KEY", env_contract.APP_SECRET, True, "nex-dualbook", "NEX_FINANCE_API_KEY"),
    ]
    assert contract.customer_keys == set()
    assert contract.problems == ()


def test_a_marker_without_its_app_or_variable_is_said() -> None:
    contract = env_contract.parse(
        "# @app-url: NEX DualBook\nA_URL=\n\n# @app-secret: nex-dualbook\nA_KEY=\n\n"
        "# @app-url: nex-dualbook extra\nB_URL=\n"
    )

    assert contract.app_links == []
    assert contract.problems == (
        "značka @app-url na riadku 1 potrebuje projekt NEX Studio Visual, napr. „nex-dualbook“",
        "značka @app-secret na riadku 4 potrebuje projekt a premennú jeho inštalácie, napr. "
        "„nex-dualbook NEX_FINANCE_API_KEY“",
        "značka @app-url na riadku 7 potrebuje projekt NEX Studio Visual, napr. „nex-dualbook“",
    )


# --- the values -------------------------------------------------------------------------------------------------------


def test_the_values_come_from_the_other_apps_installation_of_the_same_customer_and_environment(tmp_path) -> None:
    _dualbook_installed(tmp_path)

    values, said = P.app_link_values(env_contract.parse(LINKS), tmp_path / "uat", "mager", None)

    assert values == {
        "NEX_DUALBOOK_BASE_URL": "http://uat-mager-dualbook-backend:8000",
        "NEX_DUALBOOK_API_KEY": DUALBOOK_KEY,
    }
    assert said == []


def test_another_customer_or_the_other_environment_gives_nothing(tmp_path) -> None:
    _dualbook_installed(tmp_path)

    for root, customer in ((tmp_path / "uat", "skit"), (tmp_path / "customers", "mager")):
        values, said = P.app_link_values(env_contract.parse(LINKS), root, customer, None)
        assert values == {}
        assert said == [
            P.APP_LINK_MISSING.format(project="nex-dualbook", what="", key="NEX_DUALBOOK_BASE_URL"),
            P.APP_LINK_MISSING.format(
                project="nex-dualbook", what=" alebo nemá NEX_FINANCE_API_KEY", key="NEX_DUALBOOK_API_KEY"
            ),
        ]


def test_on_another_machine_both_are_read_there(tmp_path, monkeypatch) -> None:
    asked: list = []
    files = {
        "docker-compose.yml": DUALBOOK.replace("uat-mager", "mager"),
        ".env": f"NEX_FINANCE_API_KEY={DUALBOOK_KEY}\n",
    }

    def _read(instance_dir, filename, *, deploy_host, timeout=120):
        asked.append((str(instance_dir), filename, deploy_host))
        return files[filename], None

    monkeypatch.setattr(remote_instance, "read_text", _read)

    values, _said = P.app_link_values(env_contract.parse(LINKS), Path("/opt/customers"), "mager", "mager")

    assert values == {
        "NEX_DUALBOOK_BASE_URL": "http://mager-dualbook-backend:8000",
        "NEX_DUALBOOK_API_KEY": DUALBOOK_KEY,
    }
    assert sorted(asked) == [
        ("/opt/customers/mager/nex-dualbook", ".env", "mager"),
        ("/opt/customers/mager/nex-dualbook", "docker-compose.yml", "mager"),
    ]


# --- the deploy -------------------------------------------------------------------------------------------------------


def test_a_new_installation_gets_the_address_and_the_key(tmp_path, monkeypatch) -> None:
    _finance(tmp_path, monkeypatch)
    _dualbook_installed(tmp_path)

    result = _deploy(tmp_path)

    env = P._parse_env_file(result.env_path)
    assert env["NEX_DUALBOOK_BASE_URL"] == "http://uat-mager-dualbook-backend:8000"
    assert env["NEX_DUALBOOK_API_KEY"] == DUALBOOK_KEY
    assert not [w for w in result.warnings if "nex-dualbook" in w]


def test_without_the_other_app_the_link_stays_empty_never_random_and_is_said(tmp_path, monkeypatch) -> None:
    _finance(tmp_path, monkeypatch)

    result = _deploy(tmp_path)

    env = P._parse_env_file(result.env_path)
    assert env.get("NEX_DUALBOOK_BASE_URL", "") == ""
    assert env.get("NEX_DUALBOOK_API_KEY", "") == ""
    assert P.APP_LINK_MISSING.format(project="nex-dualbook", what="", key="NEX_DUALBOOK_BASE_URL") in result.warnings


def test_a_redeploy_writes_the_link_anew_once_the_other_app_runs(tmp_path, monkeypatch) -> None:
    _finance(tmp_path, monkeypatch)
    first = _deploy(tmp_path)
    assert P._parse_env_file(first.env_path).get("NEX_DUALBOOK_API_KEY", "") == ""

    _dualbook_installed(tmp_path)
    again = _deploy(tmp_path)

    env = P._parse_env_file(again.env_path)
    assert env["NEX_DUALBOOK_BASE_URL"] == "http://uat-mager-dualbook-backend:8000"
    assert env["NEX_DUALBOOK_API_KEY"] == DUALBOOK_KEY


def test_prod_takes_the_link_from_prod_never_from_uat(tmp_path, monkeypatch) -> None:
    """The customer's card had one address for UAT and PROD — PROD NEX Finance would have read the UAT NEX DualBook."""
    _finance(tmp_path, monkeypatch)
    _dualbook_installed(tmp_path)  # UAT only

    def deploy():
        return P.provision_uat(
            "nex-finance",
            "mager-prod",
            projects_root=tmp_path / "projects",
            uat_root=tmp_path / "uat",
            prod_root=tmp_path / "customers",
            environment="prod",
            customer_slug="mager",
            app="finance",
            full_project_slug="nex-finance",
            version="0.1.0",
        )

    first = deploy()
    assert P._parse_env_file(first.env_path).get("NEX_DUALBOOK_BASE_URL", "") == ""

    prod = tmp_path / "customers" / "mager" / "nex-dualbook"
    prod.mkdir(parents=True)
    (prod / "docker-compose.yml").write_text(DUALBOOK.replace("uat-mager", "mager"), encoding="utf-8")
    (prod / ".env").write_text("NEX_FINANCE_API_KEY=prod-key-of-dualbook\n", encoding="utf-8")
    env = P._parse_env_file(deploy().env_path)

    assert env["NEX_DUALBOOK_BASE_URL"] == "http://mager-dualbook-backend:8000"
    assert env["NEX_DUALBOOK_API_KEY"] == "prod-key-of-dualbook"


def test_a_redeploy_takes_the_key_the_other_app_has_now(tmp_path, monkeypatch) -> None:
    """The installation's old value is not its own setting (ICCINT-104) — it is the other app's, written anew."""
    _finance(tmp_path, monkeypatch)
    dualbook = _dualbook_installed(tmp_path)
    assert P._parse_env_file(_deploy(tmp_path).env_path)["NEX_DUALBOOK_API_KEY"] == DUALBOOK_KEY

    (dualbook / ".env").write_text("NEX_FINANCE_API_KEY=a-new-key-of-dualbook\n", encoding="utf-8")

    assert P._parse_env_file(_deploy(tmp_path).env_path)["NEX_DUALBOOK_API_KEY"] == "a-new-key-of-dualbook"
