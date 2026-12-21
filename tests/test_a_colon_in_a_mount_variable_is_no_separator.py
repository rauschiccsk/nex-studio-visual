"""DEV-828 — a compose mount whose source is a variable with a default holds a colon that is no separator.

21.12.2026 NEX Archive 0.1.0 stopped in Verifikácia: its compose mounts
``${ARCHIVE_HOST_DIR:-archive-unprepared}:/archive`` and the deploy rehearsal split the entry at its first colon. It
asked Docker for a volume at „-archive-unprepared}“; Docker refused („invalid mount path: '-archive-unprepared}' mount
path must be absolute“) and the finding went to the application, which had nothing to fix. The same split stood in
five more places; they all read the entry through ``compose_mount`` now.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.services import compose_mount, deploy_rehearsal, instance_adoption, uat_provisioner

ARCHIVE = "${ARCHIVE_HOST_DIR:-archive-unprepared}:/archive"

#: NEX Archive's compose as it stood on 21.12.2026 (commit f48cd20), cut to what the mounts need.
COMPOSE = {
    "services": {
        "backend": {
            "build": {"context": "backend"},
            "env_file": [".env"],
            "volumes": ["incoming:/data/incoming", ARCHIVE],
        },
        "worker": {"build": {"context": "backend"}, "volumes": ["incoming:/data/incoming", ARCHIVE]},
    },
    "volumes": {"incoming": {}, "archive-unprepared": {}},
}


@pytest.mark.parametrize(
    ("entry", "parts"),
    [
        (ARCHIVE, ["${ARCHIVE_HOST_DIR:-archive-unprepared}", "/archive"]),
        (f"{ARCHIVE}:ro", ["${ARCHIVE_HOST_DIR:-archive-unprepared}", "/archive", "ro"]),
        ("${A:-${B:-x}}:/data:rw,z", ["${A:-${B:-x}}", "/data", "rw,z"]),
        ("${TLS_DIR:?set it}:/run/tls", ["${TLS_DIR:?set it}", "/run/tls"]),
        ("./claude-config:/home/app/.claude:ro", ["./claude-config", "/home/app/.claude", "ro"]),
        ("$HOST_DIR:/data", ["$HOST_DIR", "/data"]),
        ("db-data:/var/lib/postgresql/data", ["db-data", "/var/lib/postgresql/data"]),
        ("/data", ["/data"]),
    ],
)
def test_a_mount_is_split_only_at_the_colons_outside_a_variable(entry, parts):
    assert compose_mount.short_parts(entry) == parts


def test_an_anonymous_volume_has_no_source_and_its_path_is_the_target():
    assert compose_mount.source("/data") is None
    assert compose_mount.target("/data") == "/data"
    assert compose_mount.read_only(f"{ARCHIVE}:ro") is True
    assert compose_mount.read_only(ARCHIVE) is False


def test_the_rehearsal_mounts_the_folder_a_variable_names_as_an_empty_volume_at_its_place(tmp_path: Path):
    rehearsal = deploy_rehearsal.isolated(COMPOSE, "nex-archive-skuska-nasadenia-0", tmp_path / "env")

    assert rehearsal["services"]["backend"]["volumes"] == ["incoming:/data/incoming", "/archive"]
    assert rehearsal["services"]["worker"]["volumes"] == ["incoming:/data/incoming", "/archive"]


def test_every_mount_of_a_rehearsal_is_at_a_path_docker_accepts(tmp_path: Path):
    """Docker takes a mount only at an absolute path in the container — what it refused on 21.12.2026."""
    rehearsal = deploy_rehearsal.isolated(COMPOSE, "nex-archive-skuska-nasadenia-0", tmp_path / "env")

    targets = [
        compose_mount.target(entry) for service in rehearsal["services"].values() for entry in service["volumes"]
    ]
    assert targets and all(target.startswith("/") for target in targets), targets


def test_the_deploy_knows_the_folder_a_variable_mounts():
    assert uat_provisioner._mount_targets(COMPOSE["services"]["backend"]) == ["/data/incoming", "/archive"]
    read_only = {"volumes": [f"{ARCHIVE}:ro"]}
    assert uat_provisioner._mount_targets(read_only) == ["/archive"]
    assert uat_provisioner._mount_targets(read_only, writable_only=True) == []


def test_a_redeploy_stops_when_the_installation_lost_the_folder_a_variable_mounts():
    """DEV-67's guard — the project keeps the archive at ``/archive``; an installation without that mount would write
    beside every storage. With the first colon taken for the separator the project's mount was „-archive-unprepared}“
    and the guard let the installation through."""
    source = {"services": {"backend": {**COMPOSE["services"]["backend"], "environment": {"ARCHIVE_DIR": "/archive"}}}}
    installation = {"services": {"backend": {"volumes": ["incoming:/data/incoming"]}}}

    found = uat_provisioner.paths_without_storage(installation, source)

    assert [(f.service, f.key, f.value, f.mounted) for f in found] == [
        ("backend", "ARCHIVE_DIR", "/archive", ("/data/incoming",))
    ]


def test_the_host_side_of_a_mount_holds_its_whole_variable():
    assert uat_provisioner._mount_source(ARCHIVE) == "${ARCHIVE_HOST_DIR:-archive-unprepared}"
    assert uat_provisioner.mount_source_vars(COMPOSE["services"]) == frozenset({"ARCHIVE_HOST_DIR"})


def test_the_adoption_names_the_folder_with_its_whole_variable():
    facts = uat_provisioner.InstanceFacts(
        host_mounts={"backend": ["/srv/${SITE:-archive}:/archive"]},
        extra_hosts=[],
        network_subnets={},
        unreproducible={},
    )

    assert instance_adoption._facts_in_words(facts) == [
        "pripojenie priečinka /srv/${SITE:-archive} (služba backend) — /srv/${SITE:-archive}:/archive"
    ]
