"""DEV-1339 — taking the difference of an installation never mounts the project's volume over the installation's own
mount, and takes back one it mounted there before.

01.01.2027, NEX Inbox 2.5.3 at MÁGERSTAV s.r.o.: the installation mounts the share of NEX Genesis on
``/var/lib/inbox/genesis`` (``/mnt/genesis``, a folder of the machine). The project's compose mounts its development
volume ``inbox_dev_genesis`` on ``/var/lib/inbox/genesis/inbox``. DEV-955 compared mounts only by the same path in the
container, took that one as missing and mounted it over the share: from 13:31 NEX Inbox said „zdieľanie neodpovedá“ and
delivered no invoice to NEX Genesis. The same taking on 30.12.2026 left the UAT of MÁGERSTAV delivering into the
development volume instead of its test share. A mount of the project inside a mount the installation has on its own is
no difference now; one the installation has there exactly as the project writes it is said on the deploy page and
taking removes it, with the declaration of its volume nobody mounts any more; another one there stays.
"""

from __future__ import annotations

import pytest

from backend.services import installation_drift
from backend.services import uat_provisioner as P

#: The project's development share of NEX Genesis — a small tmpfs (the compose of NEX Inbox).
TMPFS = {"driver": "local", "driver_opts": {"type": "tmpfs", "device": "tmpfs", "o": "size=64m"}}
SHARE = "/var/lib/inbox/genesis/inbox"
CLAUDE = "./claude-config:/home/inbox/.claude:ro"


def _render() -> dict:
    """The service as the cockpit writes NEX Inbox for the version the installation runs."""
    return {
        "services": {"backend": {"volumes": [f"inbox_dev_genesis:{SHARE}", CLAUDE]}},
        "volumes": {"inbox_dev_genesis": dict(TMPFS)},
    }


def test_a_mount_of_the_project_inside_the_installations_own_mount_is_no_difference_and_is_not_taken():
    """NEX Inbox PROD at MÁGERSTAV before 13:25: the share one level up, nothing on the project's path."""
    installation = {"name": "x", "services": {"backend": {"volumes": ["/mnt/genesis:/var/lib/inbox/genesis"]}}}
    render = _render()

    drift = P.installation_drift(installation, render, own_keys=frozenset())
    taken = P.take_installation_drift(installation, drift, render, own_keys=frozenset())

    assert drift == {"backend": P.Reconfigured(mounts=("/home/inbox/.claude",))}
    assert taken == drift
    assert installation["services"]["backend"]["volumes"] == ["/mnt/genesis:/var/lib/inbox/genesis", CLAUDE]
    assert "volumes" not in installation, "the development volume is not declared either"
    assert P.installation_drift(installation, render, own_keys=frozenset()) == {}


@pytest.mark.parametrize("installation_has", ["data:/data", None], ids=["parent-kept", "parent-missing"])
def test_a_mount_inside_a_mount_the_project_writes_too_is_taken(installation_has):
    """The project mounting a path inside its own mount is the project's layout, not a cover over the installation."""
    installation = {"name": "x", "services": {"backend": {"volumes": [installation_has] if installation_has else []}}}
    render = {"services": {"backend": {"volumes": ["data:/data", "cache:/data/cache"]}}, "volumes": {"cache": None}}

    drift = P.installation_drift(installation, render, own_keys=frozenset())
    P.take_installation_drift(installation, drift, render, own_keys=frozenset())

    assert drift == {
        "backend": P.Reconfigured(mounts=("/data/cache",) if installation_has else ("/data", "/data/cache"))
    }
    assert sorted(installation["services"]["backend"]["volumes"]) == ["cache:/data/cache", "data:/data"]


@pytest.mark.parametrize(
    "cover",
    [f"inbox_dev_genesis:{SHARE}", f"./inbox_dev_genesis:{SHARE}"],
    ids=["named-volume-uat", "folder-prod"],
)
def test_a_cover_the_cockpit_mounted_before_is_said_and_taking_removes_it_once(cover):
    """The UAT of MÁGERSTAV since 30.12.2026 (a named volume) and its PROD since 01.01.2027 (the volume's folder)."""
    installation = {
        "name": "x",
        "services": {
            "backend": {"volumes": ["/mnt/mager-uat-genesis:/var/lib/inbox/genesis:rslave", cover, CLAUDE]},
            "db": {"volumes": ["pg:/var/lib/postgresql/data"]},
        },
        "volumes": {"inbox_dev_genesis": dict(TMPFS), "pg": None},
    }
    render = _render()

    drift = P.installation_drift(installation, render, own_keys=frozenset())
    found = installation_drift.service_drifts(installation, drift)
    taken = P.take_installation_drift(installation, drift, render, own_keys=frozenset())

    assert drift == {"backend": P.Reconfigured(shadowing=(SHARE,))}
    assert [s.said() for s in found] == [f"backend: pripojenie {SHARE} prekrýva pripojenie inštalácie"]
    assert [s.preview("2.5.3") for s in found] == [
        f"backend: odstráni sa pripojenie {SHARE}, ktoré prekrýva pripojenie inštalácie"
    ]
    assert taken == drift
    assert P.drift_taken_said(taken, version="2.5.3") == [
        P.information(
            "NEX Studio Visual prevzalo do inštalácie nastavenie verzie 2.5.3: backend (odstránené pripojenie "
            f"{SHARE}, ktoré prekrývalo pripojenie inštalácie)."
        )
    ]
    assert installation["services"]["backend"]["volumes"] == [
        "/mnt/mager-uat-genesis:/var/lib/inbox/genesis:rslave",
        CLAUDE,
    ]
    assert installation["volumes"] == {"pg": None}, "the declaration nobody mounts goes, the others stay"
    assert P.installation_drift(installation, render, own_keys=frozenset()) == {}


def test_another_mount_inside_the_installations_own_mount_stays():
    """What was written there by hand is not what the cockpit writes — it is neither taken over nor removed."""
    installation = {
        "name": "x",
        "services": {"backend": {"volumes": ["/mnt/genesis:/var/lib/inbox/genesis", f"own_share:{SHARE}", CLAUDE]}},
        "volumes": {"own_share": None},
    }

    assert P.installation_drift(installation, _render(), own_keys=frozenset()) == {}


def test_a_removed_covers_volume_another_service_mounts_or_declared_otherwise_stays_declared():
    installation = {
        "name": "x",
        "services": {
            "backend": {"volumes": ["/mnt/genesis:/var/lib/inbox/genesis", f"inbox_dev_genesis:{SHARE}"]},
            "worker": {"volumes": ["inbox_dev_genesis:/spool"]},
        },
        "volumes": {"inbox_dev_genesis": dict(TMPFS)},
    }
    render = _render()

    drift = P.installation_drift(installation, render, own_keys=frozenset())
    P.take_installation_drift(installation, drift, render, own_keys=frozenset())

    assert drift == {"backend": P.Reconfigured(mounts=("/home/inbox/.claude",), shadowing=(SHARE,))}
    assert installation["volumes"] == {"inbox_dev_genesis": TMPFS}, "the worker still mounts it"

    alone = {
        "name": "y",
        "services": {"backend": {"volumes": ["/mnt/genesis:/var/lib/inbox/genesis", f"inbox_dev_genesis:{SHARE}"]}},
        "volumes": {"inbox_dev_genesis": {"driver": "local"}},
    }
    P.take_installation_drift(
        alone, P.installation_drift(alone, render, own_keys=frozenset()), render, own_keys=frozenset()
    )

    assert alone["volumes"] == {"inbox_dev_genesis": {"driver": "local"}}, "declared otherwise than the cockpit writes"
