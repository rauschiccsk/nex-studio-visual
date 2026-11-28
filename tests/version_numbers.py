"""DEV-543 — the number a test helper gives the version it makes for a fresh project.

Until 28.11.2026 thirty-six helpers drew it from ``1.{0–9999}.0``. A test that then adds a version with a number it
writes itself (``1.0.0``) to the same project collided once in 10 000 runs on the unique (project, number) pair, and
the suite went red at random. A helper's number starts at :data:`FLOOR`, which no number a test writes reaches; the
guard ``test_a_test_version_never_collides.py`` keeps every helper on these functions."""

from __future__ import annotations

import uuid

#: The lowest minor (or patch) a helper's number takes — above every number a test writes into the same project.
FLOOR = 10_000
_SPREAD = 90_000


def unique_version_number() -> str:
    """``1.N.0`` with N from :data:`FLOOR` up."""
    return f"1.{FLOOR + uuid.uuid4().int % _SPREAD}.0"


def unique_patch_number(base: str = "0.1") -> str:
    """``<base>.N`` with N from :data:`FLOOR` up — for a helper whose version is a patch of *base*."""
    return f"{base}.{FLOOR + uuid.uuid4().int % _SPREAD}"
