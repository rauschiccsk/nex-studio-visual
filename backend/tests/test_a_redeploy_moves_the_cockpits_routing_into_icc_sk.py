"""DEV-423, DEV-658 — a redeploy moves the routing the cockpit wrote in a former zone into icc.sk; an own one stays.

17.11.2026 (DEV-423) NEX Manager 1.7.0 was deployed to the UAT of SKIT o.z. after the project had been switched to the
private network: a redeploy kept the routing the cockpit itself had written in the public zone, the installation
answered at ``uat-skit-manager.isnex.eu`` only and the check after the deploy got 404.

07.12.2026 (DEV-658) the Director decided that every app is reached over Tailscale only and named in ``icc.sk`` on
whichever machine it runs: „Súhlasím, všetko pod icc.sk, pokračuj.“ This machine's installations stood in two zones,
``isnex.eu`` (public, through Cloudflare) and ``int.isnex.eu`` (Tailscale) — a redeploy moves both into ``icc.sk``.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from backend.config.settings import settings
from backend.services import uat_provisioner as P

PROJECT = {
    "services": {
        "db": {"image": "postgres:16", "environment": {"POSTGRES_USER": "nm", "POSTGRES_DB": "nm"}},
        "backend": {"build": {"context": "./backend"}, "depends_on": ["db"]},
        "frontend": {"build": {"context": "./frontend"}, "depends_on": ["backend"]},
    }
}
NOW = "uat-skit-manager.icc.sk"


@pytest.fixture
def manager(tmp_path, monkeypatch) -> tuple[Path, Path]:
    projects, uat = tmp_path / "projects", tmp_path / "uat"
    project = projects / "nex-manager"
    for d in ("backend", "frontend"):
        (project / d).mkdir(parents=True)
    (project / "docker-compose.yml").write_text(yaml.safe_dump(PROJECT), encoding="utf-8")
    (project / ".env.example").write_text("# @public-url\nAPP_PUBLIC_URL=https://example.invalid\nSECRET_KEY=\n")
    monkeypatch.setattr(P, "_docker_image_exists", lambda image: True)
    return projects, uat


def _deploy(manager: tuple[Path, Path], version: str) -> P.ProvisionResult:
    projects, uat = manager
    return P.provision_uat(
        "nex-manager",
        "skit",
        version=version,
        projects_root=projects,
        uat_root=uat,
        customer_slug="skit",
        app="manager",
        full_project_slug="nex-manager",
    )


def _deployed_in(manager: tuple[Path, Path], zone: str, version: str = "1.6.0") -> None:
    """An installation the cockpit made while this machine named installations in ``zone``."""
    with pytest.MonkeyPatch.context() as m:
        m.setattr(P, "this_zone", lambda: zone)
        _deploy(manager, version)


def _compose_path(manager: tuple[Path, Path]) -> Path:
    return manager[1] / "skit" / "nex-manager" / "docker-compose.yml"


def _hosts(manager: tuple[Path, Path]) -> dict[str, list[str]]:
    services = yaml.safe_load(_compose_path(manager).read_text(encoding="utf-8"))["services"]
    return {
        name: sorted(label.split("=", 1)[1] for label in P._labels_as_list(svc.get("labels")) if ".rule=" in label)
        for name, svc in services.items()
        if any(".rule=" in label for label in P._labels_as_list(svc.get("labels")))
    }


def _env(manager: tuple[Path, Path]) -> dict[str, str]:
    return P._parse_env_file(manager[1] / "skit" / "nex-manager" / ".env")


def test_this_machine_names_its_installations_in_icc_sk_and_knows_its_former_zones() -> None:
    assert P.this_zone() == "icc.sk"
    assert settings.this_machine_former_zones == ("int.isnex.eu", "isnex.eu")


@pytest.mark.parametrize("former", ["isnex.eu", "int.isnex.eu"])
def test_an_installation_in_a_former_zone_moves_into_icc_sk(manager, former) -> None:
    _deployed_in(manager, former)
    password = _env(manager)["POSTGRES_PASSWORD"]
    old = f"uat-skit-manager.{former}"

    result = _deploy(manager, "1.7.0")

    assert _hosts(manager) == {
        "backend": [f"Host(`{NOW}`) && PathPrefix(`/api`)"],
        "frontend": [f"Host(`{NOW}`)"],
    }
    assert _env(manager)["APP_PUBLIC_URL"] == f"https://{NOW}"
    assert _env(manager)["POSTGRES_PASSWORD"] == password, "the installation's database password changed"
    assert (
        "Smerovanie: aplikácie sú dostupné len cez Tailscale pod menom v icc.sk — inštalácia je odteraz na adrese "
        f"{NOW}; doterajšie meno {old} už do nej nevedie."
    ) in result.warnings


def test_a_routing_of_its_own_stays_in_place(manager) -> None:
    _deployed_in(manager, "isnex.eu")
    path = _compose_path(manager)
    path.write_text(path.read_text(encoding="utf-8").replace("uat-skit-manager.isnex.eu", "manager.skit.sk"))

    result = _deploy(manager, "1.7.0")

    assert _hosts(manager)["frontend"] == ["Host(`manager.skit.sk`)"]
    assert not [w for w in result.warnings if w.startswith("Smerovanie:")]


def test_a_redeploy_in_icc_sk_changes_nothing_of_the_routing(manager) -> None:
    _deploy(manager, "1.6.0")
    before = _hosts(manager)

    result = _deploy(manager, "1.7.0")

    assert before["frontend"] == [f"Host(`{NOW}`)"]
    assert _hosts(manager) == before
    assert not [w for w in result.warnings if w.startswith("Smerovanie:")]


def test_only_the_routing_moves() -> None:
    """The other labels of a routed service stay, and a service the cockpit does not route gets nothing."""
    bumped = {
        "services": {
            "frontend": {"labels": ["nex.customer=SKIT", "traefik.http.routers.a.rule=Host(`old`)"], "networks": ["n"]},
            "db": {"labels": ["nex.role=db"]},
        }
    }
    former = {"services": {"frontend": {"labels": ["traefik.http.routers.a.rule=Host(`old`)"]}, "db": {}}}
    now = {"services": {"frontend": {"labels": ["traefik.http.routers.a.rule=Host(`new`)"]}, "db": {}}}

    assert P.cockpits_routing_into_the_projects_zone(bumped, now, former, network="nex-proxy-net")

    assert bumped["services"]["frontend"]["labels"] == ["nex.customer=SKIT", "traefik.http.routers.a.rule=Host(`new`)"]
    assert "nex-proxy-net" in P._networks_as_list(bumped["services"]["frontend"]["networks"])
    assert bumped["services"]["db"] == {"labels": ["nex.role=db"]}


def test_an_installation_nobody_routes_is_not_moved() -> None:
    unrouted = {"services": {"worker": {"labels": ["nex.role=worker"]}}}

    assert not P.cockpits_routing_into_the_projects_zone(unrouted, unrouted, unrouted, network="nex-proxy-net")
