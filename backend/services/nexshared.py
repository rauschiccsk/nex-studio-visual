"""nex-shared version awareness — the data behind the auto-notify upgrade prompt.

Each ICC app pins nex-shared to an EXACT git tag in ``frontend/package.json``
(``github:rauschiccsk/nex-shared#vX.Y.Z``). When the Manažér founds a new app
version, the cockpit compares the app's pin against the latest published tag and,
if the app is behind, offers an opt-in upgrade (like a venv package bump). This
module supplies the comparison (:func:`status_for_source`) and the opt-in bump
(:func:`upgrade_source_pin`); the pure helpers are network-free + unit-testable,
and the one network call (``git ls-remote``) is injectable via ``tags=``.

MANIFEST vs LOCKFILE: the package.json pin is an INTENTION. Every build path installs
with ``npm ci`` (``frontend/Dockerfile``, the generated CI workflow), which obeys
``frontend/package-lock.json`` and ignores a manifest pin that disagrees with it. So
the cockpit reports the version the lockfile resolves (:func:`effective_version`) — the
one that actually builds — and an upgrade is only done when BOTH files moved.

EVERY FRONTEND (DEV-161): a Web project has two — the administration in ``frontend/`` and the public web in
``web/`` — each with its own pin. The status names each one and the oldest decides how far behind the app is; an
upgrade moves all of them or none, so the two never build on different kits by accident.
"""

from __future__ import annotations

import json
import re
import subprocess
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Optional, TypeVar

from backend.config.settings import settings
from backend.core.test_seam import for_tests

#: The shared-kit remote — every app pins a tag of this repo.
NEX_SHARED_URL = "https://github.com/rauschiccsk/nex-shared.git"
#: The raw CHANGELOG.md — feeds the prompt's "Čo prinesie" (the whole point of the changelog).
CHANGELOG_RAW_URL = "https://raw.githubusercontent.com/rauschiccsk/nex-shared/main/CHANGELOG.md"

#: The package this module upgrades by default; DEV-253 upgrades nex-app-kit's frame with the same steps.
PACKAGE = "nex-shared"

_SEMVER = re.compile(r"^\d+\.\d+\.\d+$")
_PIN_RE = re.compile(r"#v?(\d+\.\d+\.\d+)")
_TAG_RE = re.compile(r"refs/tags/v(\d+\.\d+\.\d+)$")
_SECTION_RE = re.compile(r"^## v(\d+\.\d+\.\d+)\s*$", re.MULTILINE)


def parse_lock_version(package_lock_text: str, package: str = PACKAGE) -> Optional[str]:
    """Extract the RESOLVED version of *package* (``'0.11.0'``) from a package-lock.json, or None.

    ``packages["node_modules/nex-shared"].version`` is what ``npm ci`` installs. None when the
    lockfile is unparseable / has no nex-shared entry / the version is not a bare semver — an
    unknown version must stay unknown rather than become a number the build does not use.
    """
    try:
        data = json.loads(package_lock_text)
    except (ValueError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    entry = (data.get("packages") or {}).get(f"node_modules/{package}")
    if not isinstance(entry, dict):
        return None
    version = entry.get("version")
    return version if isinstance(version, str) and _SEMVER.match(version) else None


#: The frontend directory of every project — a Web project adds ``web/`` (callers pass the project's directories).
DEFAULT_DIRECTORIES: tuple[str, ...] = ("frontend",)


def effective_version(source_path: str, directory: str = "frontend", package: str = PACKAGE) -> Optional[str]:
    """The version of *package* the app ACTUALLY builds with, from ``<directory>/package-lock.json``.

    NOT the package.json pin (see the module note): the two disagree after any manual bump, and
    reporting the pin would show one version while building another. A missing / unreadable
    lockfile yields None — offer nothing, never a false number.
    """
    lock = Path(source_path) / directory / "package-lock.json"
    try:
        text = lock.read_text(encoding="utf-8")
    except OSError:
        return None
    return parse_lock_version(text, package)


def _key(v: str) -> tuple[int, int, int]:
    a, b, c = (int(x) for x in v.split("."))
    return (a, b, c)


def pick_latest(tags: list[str]) -> Optional[str]:
    """Highest semver among ``tags`` (bare ``X.Y.Z``), or None."""
    vs = [t for t in tags if _SEMVER.match(t)]
    return max(vs, key=_key) if vs else None


def count_behind(current: Optional[str], tags: list[str]) -> int:
    """How many published versions are newer than ``current``."""
    if not current or not _SEMVER.match(current):
        return 0
    ck = _key(current)
    return sum(1 for t in tags if _SEMVER.match(t) and _key(t) > ck)


# DEV-1329 — what GitHub answered about a library's releases (its tags, its CHANGELOG), shared by the proposal of a
# new version, the upgrade offers and the two status endpoints for ``settings.library_releases_cache_seconds``. „Nová
# verzia“ asks the proposal again after every ticket marked, and each question took ~0.65 s (measured 01.01.2027). A
# question that failed is never kept — the next ask tries again; within :func:`fresh_releases` GitHub is always asked.
_Answer = TypeVar("_Answer")
_releases: dict[tuple[str, str], tuple[float, object]] = {}
_releases_lock = threading.Lock()
_fresh: ContextVar[bool] = ContextVar("nexshared_fresh_releases", default=False)
#: The clock the shared answers age by (a test seam).
_clock = time.monotonic


@contextmanager
def fresh_releases() -> Iterator[None]:
    """Within this block every question about the releases goes to GitHub and its answer is shared from then on — the
    founding that takes an upgrade moves the pins to what is published now, not to an answer minutes old."""
    token = _fresh.set(True)
    try:
        yield
    finally:
        _fresh.reset(token)


@for_tests
def forget_releases() -> None:
    """Drop every shared answer (the tests start each from GitHub)."""
    with _releases_lock:
        _releases.clear()


def _shared(what: str, url: str, ask: Callable[[], Optional[_Answer]]) -> Optional[_Answer]:
    """The answer to *what* about *url* — the one shared while it is young enough, otherwise *ask*'s; ``None`` (the
    question failed) is returned and not kept."""
    key = (what, url)
    if not _fresh.get():
        with _releases_lock:
            kept = _releases.get(key)
        if kept is not None and _clock() - kept[0] < settings.library_releases_cache_seconds:
            return kept[1]  # type: ignore[return-value]
    answer = ask()
    if answer is not None:
        with _releases_lock:
            _releases[key] = (_clock(), answer)
    return answer


def _ask_tags(url: str, timeout: int) -> Optional[list[str]]:
    """The version tags of *url* via ``git ls-remote --tags``; ``None`` when git could not ask."""
    try:
        proc = subprocess.run(
            ["git", "ls-remote", "--tags", url],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    out: list[str] = []
    for line in proc.stdout.splitlines():
        m = _TAG_RE.search(line.strip())
        if m:
            out.append(m.group(1))
    return out


def list_remote_tags(url: str = NEX_SHARED_URL, *, timeout: int = 30) -> list[str]:
    """The repo's version tags via ``git ls-remote --tags`` (``[]`` on failure), shared a while (DEV-1329)."""
    return list(_shared("tags", url, lambda: _ask_tags(url, timeout)) or [])


#: DEV-1330 — the three lines every release section of nex-app-kit and nex-shared opens with, in their order: what
#: people using the app notice, whether the upgrade changes the app's behaviour, what the app itself has to add. The
#: libraries' CI refuses a release without them (their ``check-changelog-manager-notes``).
MANAGER_FIELDS = ("Pre Manažéra:", "Mení správanie:", "Aplikácia doplní:")
#: How the libraries spell „Mení správanie“, and what the cockpit calls it; a section without the block is ``unknown``.
CHANGES_BEHAVIOR = {"áno": "yes", "nie": "no"}
UNKNOWN_BEHAVIOR = "unknown"
#: „Aplikácia doplní: nič“ — the app adds nothing.
ADDS_NOTHING = "nič"


def manager_note(body: str) -> dict:
    """DEV-1330 — one section's body split into what the Manažér reads and what the developer reads:
    ``{manager, changes_behavior, app_adds, technical}``.

    The block is the first three non-empty lines under the heading (:data:`MANAGER_FIELDS`); ``app_adds`` is ``None``
    for „nič“. A section without the whole block (older releases) says nothing for the Manažér: ``manager`` ``None``,
    ``changes_behavior`` ``unknown`` and the whole body is the technical text."""
    lines = body.strip().split("\n")
    opening = [i for i, line in enumerate(lines) if line.strip()][: len(MANAGER_FIELDS)]
    values = [
        lines[i][len(field) :].strip()
        for i, field in zip(opening, MANAGER_FIELDS, strict=False)
        if lines[i].startswith(field)
    ]
    if len(values) != len(MANAGER_FIELDS) or not values[0] or values[1] not in CHANGES_BEHAVIOR or not values[2]:
        return {"manager": None, "changes_behavior": UNKNOWN_BEHAVIOR, "app_adds": None, "technical": body.strip()}
    return {
        "manager": values[0],
        "changes_behavior": CHANGES_BEHAVIOR[values[1]],
        "app_adds": None if values[2] == ADDS_NOTHING else values[2],
        "technical": "\n".join(lines[opening[-1] + 1 :]).strip(),
    }


def upgrade_summary(entries: list[dict], latest: Optional[str] = None) -> dict:
    """DEV-1330 — what an upgrade over *entries* (:func:`parse_changelog_sections`) means as a whole: it changes the
    app's behaviour when any release does — a release that does not say counts as one that does; the releases that do
    not say; and what the app adds, release by release, oldest first. An upgrade to *latest* whose notes could not be
    read at all says nothing either — it counts as one that changes behaviour."""
    if latest and not entries:
        return {"changes_behavior": True, "undescribed": [latest], "app_adds": []}
    oldest_first = sorted(entries, key=lambda e: _key(e["version"]))
    return {
        "changes_behavior": any(e["changes_behavior"] != "no" for e in entries),
        "undescribed": [e["version"] for e in oldest_first if e["changes_behavior"] == UNKNOWN_BEHAVIOR],
        "app_adds": [{"version": e["version"], "text": e["app_adds"]} for e in oldest_first if e["app_adds"]],
    }


def parse_changelog_sections(text: str, current: Optional[str], latest: Optional[str]) -> list[dict]:
    """The ``## vX.Y.Z`` changelog sections in the half-open range ``(current, latest]``.

    Returns ``[{version, body, manager, changes_behavior, app_adds, technical}]`` newest-first — ``body`` the whole
    section, the rest its block for the Manažér and the technical text (:func:`manager_note`, DEV-1330). Empty when
    nothing is in range.
    """
    ck = _key(current) if current and _SEMVER.match(current) else None
    lk = _key(latest) if latest and _SEMVER.match(latest) else None
    matches = list(_SECTION_RE.finditer(text))
    out: list[dict] = []
    for i, m in enumerate(matches):
        vk = _key(m.group(1))
        if (ck is not None and vk <= ck) or (lk is not None and vk > lk):
            continue
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[m.end() : end].strip()
        out.append({"version": m.group(1), "body": body, **manager_note(body)})
    out.sort(key=lambda e: _key(e["version"]), reverse=True)
    return out


def _ask_changelog(url: str, timeout: int) -> Optional[str]:
    """The raw CHANGELOG.md at *url*; ``None`` when it could not be read."""
    import urllib.request

    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:  # noqa: S310 — fixed https URL
            return resp.read().decode("utf-8", "replace")
    except Exception:  # noqa: BLE001 — network/parse failure → no changelog, never a crash
        return None


def fetch_changelog(url: str = CHANGELOG_RAW_URL, *, timeout: int = 15) -> str:
    """Fetch the raw CHANGELOG.md (``""`` on any failure — the prompt degrades gracefully), shared a while
    (DEV-1329)."""
    return _shared("changelog", url, lambda: _ask_changelog(url, timeout)) or ""


def status_for_source(
    source_path: str,
    *,
    directories: tuple[str, ...] = DEFAULT_DIRECTORIES,
    tags: Optional[list[str]] = None,
    changelog_text: Optional[str] = None,
) -> dict:
    """Compare the nex-shared an app actually BUILDS with vs the latest published tag.

    ``current`` is :func:`effective_version` (the lockfile), not the package.json pin — the
    cockpit must never show a version other than the one ``npm ci`` installs.

    ``tags`` / ``changelog_text`` (test seams) skip the network; otherwise ``git ls-remote`` +
    the raw CHANGELOG.md are fetched. Returns ``{current, latest, behind, up_to_date, changelog}``
    — ``current``/``latest`` may be None (no lockfile / no reachable tags → offer nothing, never a
    false prompt); ``changelog`` = the "Čo prinesie" sections in ``(current, latest]``.

    ``frontends`` names the version of each of *directories*; ``current`` is the OLDEST of them (the app is as far
    behind as its most outdated frontend) and None when any of them builds with no readable lockfile.
    """
    frontends = [{"directory": d, "current": effective_version(source_path, d)} for d in directories]
    versions = [f["current"] for f in frontends]
    current = None if None in versions or not versions else min(versions, key=_key)
    all_tags = tags if tags is not None else list_remote_tags()
    latest = pick_latest(all_tags)
    behind = count_behind(current, all_tags)
    changelog: list[dict] = []
    if behind > 0:
        text = changelog_text if changelog_text is not None else fetch_changelog()
        changelog = parse_changelog_sections(text, current, latest)
    return {
        "current": current,
        "latest": latest,
        "behind": behind,
        "up_to_date": bool(current) and behind == 0,
        "changelog": changelog,
        # DEV-1330: whether the upgrade changes behaviour and what the app adds — the prompt and the version proposal.
        "summary": upgrade_summary(changelog, latest if behind > 0 else None),
        "frontends": frontends,
    }


def rewrite_pin(package_json_text: str, target_version: str, package: str = PACKAGE) -> Optional[str]:
    """Return package.json text with the *package* pin set to ``#v<target>``, or None.

    None when there is no such dependency to rewrite (never invents one) or the
    target is not a bare semver. Preserves the file otherwise byte-for-byte except the pin.
    """
    if not _SEMVER.match(target_version):
        return None
    new_ref = git_dependency(package, target_version)

    def _sub(m: re.Match) -> str:
        return f'{m.group(1)}"{package}": "{new_ref}"'

    # Match the "<package>": "<anything>" entry, keep leading indentation/comma context.
    pattern = re.compile(r'(^|\{|,|\s)"' + re.escape(package) + r'"\s*:\s*"[^"]*"')
    new_text, n = pattern.subn(_sub, package_json_text, count=1)
    return new_text if n == 1 else None


def git_dependency(package: str, version: str) -> str:
    """The single spelling of an ICC kit's git dependency. The manifest rewrite and the lockfile spec MUST agree —
    a divergence would rewrite package.json to one ref and resolve the lockfile to another."""
    return f"github:rauschiccsk/{package}#v{version}"


def resolve_lockfile(frontend_dir: Path, *specs: str, timeout: int = 300) -> bool:
    """Re-resolve ``package-lock.json`` to ``specs`` (``npm install --package-lock-only <spec>…``) — DEV-257: an
    upgrade of nex-app-kit names nex-shared too when the new release stands on a newer one.

    Lockfile only — no ``node_modules`` churn. This is the step that makes an upgrade real:
    without it ``npm ci`` keeps installing the OLD version.

    The EXPLICIT spec is load-bearing. A bare ``npm install --package-lock-only`` does not
    re-resolve a git dependency that is already present in the lockfile's virtual tree — npm
    prints "up to date", exits 0, and leaves the old commit pinned. The upgrade would then fail
    verification every single time and roll itself back, i.e. the button would never work. Naming
    the target forces the re-resolution (the same step done by hand for every manual bump).

    Network-bound (it resolves the git dep), hence a module-level seam the tests replace.
    False on any failure.
    """
    try:
        proc = subprocess.run(
            ["npm", "install", "--package-lock-only", *specs],
            cwd=str(frontend_dir),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return proc.returncode == 0


def upgrade_source_pin(
    source_path: str, target_version: str, *, directories: tuple[str, ...] = DEFAULT_DIRECTORIES
) -> bool:
    """Bump the app's nex-shared to ``target_version`` — manifest AND lockfile of every frontend in *directories*.

    Rewrites ``<dir>/package.json``, re-resolves ``<dir>/package-lock.json`` (:func:`resolve_lockfile`), then
    VERIFIES the lockfile really resolves to the target. All three must hold: builds install from the lockfile, so a
    manifest-only bump would build the old version while the cockpit reported the new one.

    All frontends or none: when any of them does not follow, every file touched so far is restored, so a failed
    upgrade leaves no half-applied state behind — and never two frontends on two kits. Returns False when there is
    nothing to rewrite (no pin / bad target / missing file) or a lockfile did not follow. Does NOT commit — the
    caller decides (see :func:`commit_pin_upgrade`).
    """
    undo: list[tuple[Path, Optional[str]]] = []
    for directory in directories:
        touched = _upgrade_directory(source_path, directory, target_version)
        if touched is None:
            _restore(undo)
            return False
        undo.extend(touched)
    return bool(directories)


def _restore(undo: list[tuple[Path, Optional[str]]]) -> None:
    """Put back the files an upgrade touched: the original text, or no file where there was none."""
    for path, original in reversed(undo):
        if original is not None:
            path.write_text(original, encoding="utf-8")
        else:
            path.unlink(missing_ok=True)


def _upgrade_directory(
    source_path: str, directory: str, target_version: str
) -> Optional[list[tuple[Path, Optional[str]]]]:
    """Upgrade one frontend. Returns what it touched (path, original text) for a later undo, or None — and then the
    directory is already restored."""
    frontend = Path(source_path) / directory
    pkg = frontend / "package.json"
    lock = frontend / "package-lock.json"
    if not pkg.is_file():
        return None
    original_pkg = pkg.read_text(encoding="utf-8")
    rewritten = rewrite_pin(original_pkg, target_version)
    if rewritten is None:
        return None
    # Snapshot the lockfile so a failed re-resolve can be undone. None = there was none, and in
    # that case a failed attempt REMOVES whatever npm generated: leaving a brand-new several-hundred-
    # kilobyte lockfile behind after an upgrade that reported failure is the same half-applied state
    # the rollback exists to prevent — the very next screen is the dirty-tree guard asking the Manager
    # to commit a file he never chose to create.
    try:
        original_lock = lock.read_text(encoding="utf-8") if lock.is_file() else None
    except OSError:
        return None

    pkg.write_text(rewritten, encoding="utf-8")
    touched: list[tuple[Path, Optional[str]]] = [(pkg, original_pkg), (lock, original_lock)]
    spec = git_dependency(PACKAGE, target_version)
    if resolve_lockfile(frontend, spec) and effective_version(source_path, directory) == target_version:
        return touched
    _restore(touched)
    return None


def commit_pin_upgrade(
    source_path: str,
    target_version: str,
    *,
    directories: tuple[str, ...] = DEFAULT_DIRECTORIES,
    package: str = PACKAGE,
    also: tuple[str, ...] = (),
    timeout: int = 30,
) -> bool:
    """Stage + commit the pin bump so it is durable + lands in the new version's build.

    Stages the lockfile alongside the manifest — ``npm ci`` reads the LOCKFILE, so a commit
    without it would ship the old version. *also* names further files of the same upgrade (DEV-253: nex-app-kit's
    server pin in ``backend/pyproject.toml``) — one commit, so the two sides never part. Best-effort, never raises:
    no ``.git`` / nothing staged → returns False. A redeploy bakes the result into the nginx bundle.

    DEV-400: the commit names its paths (``--only``) — whatever else is staged in the project stays out of it — and runs
    without the project's pre-commit check (``--no-verify``), as the template's frame is committed at founding. The
    check type-checks a frontend with its installed packages; a project nothing has been built in yet has none, so the
    check refused the pins of a release the kit's own CI verified (16.11.2026 Orthodox Hermenia: „tsc: not found“, the
    upgrade stayed on disk unsaved). The project's CI checks the commit as every other one.
    """
    root = Path(source_path)
    if not (root / ".git").is_dir():
        return False
    # Only existing paths — `git add` fails the whole call on a pathspec that matches nothing.
    paths = [
        f"{d}/{name}"
        for d in directories
        for name in ("package.json", "package-lock.json")
        if (root / d / name).is_file()
    ] + [path for path in also if (root / path).is_file()]
    if not paths:
        return False
    try:
        add = subprocess.run(
            ["git", "-C", str(root), "add", *paths],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if add.returncode != 0:
            return False
        # DEV-452: the pins already in git as they are on disk — an upgrade to what the project has — is saved, not
        # „neuložené“: ``git commit`` would end 1 („nothing to commit“).
        unchanged = subprocess.run(
            ["git", "-C", str(root), "diff", "--cached", "--quiet", "HEAD", "--", *paths],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if unchanged.returncode == 0:
            return True
        commit = subprocess.run(
            [
                "git",
                "-C",
                str(root),
                "commit",
                "--no-verify",
                "-m",
                f"chore(deps): bump {package} → v{target_version}",
                "--only",
                "--",
                *paths,
            ],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return commit.returncode == 0
