"""DEV-997 — the sign of information is drawn as an icon, never as the letter „i“.

29.12.2026 the Director read the deploy notices of NEX Studio Visual 6.1.0 (DEV-992): „…to informačné hlásenie nemá
ikonu ℹ. len písmeno i, a to vyzerá ako "iProjekt...".“ The screens wrote U+2139 alone; without its emoji form
(U+FE0F) the page's font draws it as a plain letter. The signs of the UAT cards (⚠️, ⏸️, ⏹️) carry U+FE0F and read as
icons.

Judged by a rule over every source file of the screens git holds, not by a list of places: U+2139 in code stands only
with U+FE0F after it. A comment line may name the sign bare — a comment is not drawn.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SIGN = "ℹ"
EMOJI_FORM = "️"
SUFFIXES = {".ts", ".tsx", ".js", ".jsx", ".html", ".css"}
COMMENT_STARTS = ("//", "/*", "*", "{/*")


def _screen_sources() -> list[Path]:
    """Every source file of the screens git holds or would add (tracked and untracked, not ignored)."""
    listed = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z", "frontend"],
        cwd=ROOT,
        capture_output=True,
        check=True,
    ).stdout.decode()
    return [ROOT / n for n in filter(None, listed.split("\0")) if Path(n).suffix in SUFFIXES and (ROOT / n).is_file()]


def bare_signs(text: str) -> list[int]:
    """Line numbers of code (not comment) lines where the sign of information stands without its emoji form."""
    found = []
    for number, line in enumerate(text.splitlines(), 1):
        if line.strip().startswith(COMMENT_STARTS):
            continue
        at = line.find(SIGN)
        while at != -1:
            if line[at + 1 : at + 2] != EMOJI_FORM:
                found.append(number)
                break
            at = line.find(SIGN, at + 1)
    return found


def test_the_guard_reads_the_screens_and_their_tests():
    names = {p.relative_to(ROOT).as_posix() for p in _screen_sources()}
    assert "frontend/src/components/deploy/DeployNotices.tsx" in names
    assert any(n.startswith("frontend/src/__tests__/") for n in names)
    assert any(n.startswith("frontend/e2e/") for n in names)


def test_no_screen_draws_the_sign_of_information_as_a_letter():
    offenders = {
        p.relative_to(ROOT).as_posix(): lines
        for p in _screen_sources()
        if (lines := bare_signs(p.read_text(encoding="utf-8")))
    }
    assert offenders == {}, f"U+2139 without U+FE0F is drawn as the letter „i“: {offenders}"


def test_the_rule_tells_a_drawn_letter_from_an_icon_and_a_comment():
    assert bare_signs(f"<div>{SIGN} said</div>") == [1]
    assert bare_signs(f"<div>{SIGN}{EMOJI_FORM} said</div>") == []
    assert bare_signs(f"const a = '{SIGN}{EMOJI_FORM}'; const b = '{SIGN}';") == [1]
    assert bare_signs(f"  // drawn with {SIGN}\n  * with {SIGN}\nok") == []
