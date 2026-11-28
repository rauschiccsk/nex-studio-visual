"""DEV-543 — a version a test helper makes never takes a number a test writes into the same project.

28.11.2026 the whole backend suite went red once on ``uq_versions_project_id_version_number``: a helper drew its
version's number from ``1.{0–9999}.0``, the test then added ``1.0.0`` to the same project, and once in 10 000 runs the
two were the same. Thirty-six helpers had copied that line. The rule, not a list: every random version number in the
tests goes through ``tests/version_numbers.py``, whose numbers start above anything a test writes.
"""

from __future__ import annotations

import re
from pathlib import Path

from tests import version_numbers
from tests.version_numbers import FLOOR, unique_patch_number, unique_version_number

ROOT = Path(__file__).resolve().parents[1]
#: A version number built from something random — uuid, random, secrets — inside an f-string.
RANDOM_NUMBER = re.compile(r"""version_number\s*=\s*f["'][^"']*\{[^}]*\b(uuid|random|randint|secrets)\b""")
#: A version number a test writes itself: ``"1.0.0"``, ``"2.0.1"``.
WRITTEN = re.compile(r"""["']v?(\d+)\.(\d+)\.(\d+)["']""")


def _test_sources() -> list[Path]:
    return [p for folder in ("tests", "backend/tests") for p in sorted((ROOT / folder).rglob("*.py"))]


def test_no_test_draws_a_version_number_of_its_own():
    own = Path(version_numbers.__file__).resolve()
    found = [
        f"{path.relative_to(ROOT)}:{number}"
        for path in _test_sources()
        if path.resolve() != own
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
        if RANDOM_NUMBER.search(line)
    ]
    assert found == [], "a random version number outside tests/version_numbers.py — use unique_version_number()"


def test_a_helpers_number_is_above_every_number_a_test_writes():
    written = {
        (int(m.group(1)), int(m.group(2)), int(m.group(3)))
        for path in _test_sources()
        for m in WRITTEN.finditer(path.read_text(encoding="utf-8"))
    }
    assert written, "the tests write no version number at all — the measurement found nothing to compare"
    assert max(minor for _major, minor, _patch in written) < FLOOR
    assert max(patch for _major, _minor, patch in written) < FLOOR
    for _ in range(2000):
        _major, minor, _patch = (int(x) for x in unique_version_number().split("."))
        assert minor >= FLOOR
        assert int(unique_patch_number("0.1").rsplit(".", 1)[1]) >= FLOOR
