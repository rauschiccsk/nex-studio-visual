"""DEV-253 — a new project on an app template: the frame, the sign-in, Nastavenia and the server from nex-app-kit.

The Manažér picks the template when founding the project (Director 28.10.2026: „pri každom novom projekte by som mal
možnosť vybrať vytvoriť vizuál novej aplikácie podľa nejakého šablónu“). After init.sh and the agents' charters, the
founding fetches the newest release of nex-app-kit, fills the template's scaffold with the project's values
(``scaffold/render.py`` of that release — the same tool the kit's CI fills it with) over the folder init.sh made,
writes the frontend's lockfile and commits it all, so the first push already carries the template.

The template is the kit's, not the cockpit's: a better frame is a new release of nex-app-kit, a new template a new
folder in it. The cockpit only knows which templates exist (:data:`TEMPLATES`) and what to give the renderer."""

from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from backend.services import app_guide, app_languages, nexshared
from backend.services import create_project_postscaffold as postscaffold

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Template:
    #: The name the Manažér sees in the new-project form.
    label: str
    #: One sentence under the name: what the project gets from the template.
    description: str


#: The templates a project can be founded on, by the ids of nex-app-kit's scaffold folders.
TEMPLATES: dict[str, Template] = {
    "nsv-standard": Template(
        label="NSV štandard",
        description="Ľavý panel, prihlásenie, Nastavenia a server ako v NSV — agent stavia len obrazovky aplikácie.",
    ),
}
#: What the new-project form offers first.
DEFAULT_TEMPLATE = "nsv-standard"

KIT_PACKAGE = "nex-app-kit"
KIT_REPO = f"rauschiccsk/{KIT_PACKAGE}"
KIT_GIT_URL = f"https://github.com/{KIT_REPO}.git"
TAG = re.compile(r"refs/tags/v(\d+)\.(\d+)\.(\d+)$")
#: How long each outside step may take — the clone and the lockfile go over the network.
STEP_TIMEOUT = 600

Runner = Callable[..., subprocess.CompletedProcess]


class AppTemplateError(RuntimeError):
    """Founding on the template failed — the message says what, in a sentence for the Manažér."""


@dataclass(frozen=True)
class TemplateChoice:
    template: str
    #: An agent role „assistant“ in the manifest to start with — the app renames or adds roles later.
    ai: bool
    #: DEV-395 — the languages the app speaks, the main one first; its catalogs are scaffolded for each.
    languages: tuple[str, ...] = ("sk",)
    #: DEV-737 — the app has Sprievodca; chosen once, when the project is founded, like AI.
    guide: bool = True


def template_of_slug(slug: str) -> str | None:
    """The app template the project was founded on (``projects.template``), or ``None`` — for the steps that know a
    project only by its slug (a build turn's rules, the Vizuál brief, the boot check)."""
    from sqlalchemy import select

    from backend.db.models.projects import Project
    from backend.db.session import SessionLocal

    with SessionLocal() as db:
        return db.execute(select(Project.template).where(Project.slug == slug)).scalar_one_or_none()


def _run(argv: list[str], **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run(argv, capture_output=True, text=True, timeout=STEP_TIMEOUT, check=False, **kwargs)


def latest_kit_version(run: Runner = _run) -> str:
    """The newest release of nex-app-kit (its highest vX.Y.Z tag)."""
    result = run(["git", "ls-remote", "--tags", KIT_GIT_URL])
    if result.returncode != 0:
        raise AppTemplateError(
            "Šablónu aplikácie sa nepodarilo načítať — GitHub neodpovedal na zoznam verzií nex-app-kit."
        )
    versions = [tuple(int(x) for x in m.groups()) for line in result.stdout.splitlines() if (m := TAG.search(line))]
    if not versions:
        raise AppTemplateError("Šablóna aplikácie nex-app-kit nemá žiadnu vydanú verziu.")
    return ".".join(str(x) for x in max(versions))


def initials_of(name: str) -> str:
    """The app's initials for the brand square: the first letters of up to four words („NEX Knowledge“ → NK)."""
    words = [w for w in re.split(r"[\s\-_]+", name.strip()) if w and w[0].isalnum()]
    letters = "".join(w[0] for w in words[:4]).upper()
    if len(letters) == 1:
        letters = "".join(ch for ch in words[0] if ch.isalnum())[:2].upper()
    return letters or "AP"


def scaffold_values(
    *,
    name: str,
    slug: str,
    auth_mode: str,
    ai: bool,
    ports: tuple[int, int, int],
    version: str,
    languages: tuple[str, ...] = ("sk",),
    web_port: int | None = None,
    guide: bool = True,
) -> dict:
    backend_port, frontend_port, db_port = ports
    # DEV-737: only an app founded without Sprievodca says so — the scaffold before 0.35.0 does not know the value.
    if not guide and app_languages._key(version) < app_languages._key(app_guide.FOUND_WITHOUT_SINCE):
        raise AppTemplateError(
            f"Aplikáciu bez Sprievodcu vie založiť šablóna od verzie {app_guide.FOUND_WITHOUT_SINCE} — najnovšia je "
            f"{version}."
        )
    # DEV-395: only a multilingual app names its languages — a kit release before 0.14.1 does not know the key, and a
    # Slovak app's scaffold stays what it was.
    told = {"languages": list(languages)} if app_languages.is_multilingual(languages) else {}
    return {
        "app_name": name,
        "app_initials": initials_of(name),
        "slug": slug,
        # The cockpit says token for an app launched from NEX Manager; the template says manager.
        "auth": "manager" if auth_mode == "token" else "password",
        "ai": ai,
        "backend_port": backend_port,
        "frontend_port": frontend_port,
        "db_port": db_port,
        "kit_frontend": nexshared.git_dependency(KIT_PACKAGE, version),
        "kit_server": kit_server_dependency(version),
        **told,
        # DEV-523: a Web project on the template — its web (web/) beside the administration, on the web's port.
        **({"web": True, "web_port": web_port} if web_port is not None else {}),
        **({} if guide else {"guide": False}),
    }


def kit_server_dependency(version: str) -> str:
    """The server's dependency on a nex-app-kit release (``backend/pyproject.toml``): the archive's ``server``."""
    return f"{KIT_PACKAGE} @ https://github.com/{KIT_REPO}/archive/refs/tags/v{version}.tar.gz#subdirectory=server"


def _fetch_kit(version: str, destination: Path, run: Runner) -> None:
    result = run(["git", "clone", "--depth", "1", "--branch", f"v{version}", KIT_GIT_URL, str(destination)])
    if result.returncode != 0:
        raise AppTemplateError(f"Šablónu aplikácie (nex-app-kit v{version}) sa nepodarilo stiahnuť z GitHubu.")


def _render(
    template: str,
    values: dict,
    mode: str,
    destination: Path,
    tmp: Path,
    run: Runner,
    fetch_kit: Callable[[str, Path, Runner], None],
    extra: tuple[str, ...] = (),
) -> None:
    """Fill *template*'s scaffold of the kit release in *values* — ``--into`` a founded project, ``--out`` a fresh
    folder; *extra* e.g. ``--add-web`` (DEV-523) — with the release's own renderer (the one its CI fills it with)."""
    version = values["kit_frontend"].rsplit("#v", 1)[1]
    kit = tmp / "kit"
    fetch_kit(version, kit, run)
    values_file = tmp / "values.json"
    values_file.write_text(json.dumps(values), encoding="utf-8")
    filled = run(
        [
            "python3",
            str(kit / "scaffold" / "render.py"),
            template,
            "--values",
            str(values_file),
            mode,
            str(destination),
            *extra,
        ]
    )
    if filled.returncode != 0:
        raise AppTemplateError(
            f"Kostru šablóny sa nepodarilo vyplniť: {filled.stderr.strip() or filled.stdout.strip()}"
        )


def apply_template(
    target: Path,
    choice: TemplateChoice,
    *,
    name: str,
    slug: str,
    auth_mode: str,
    ports: tuple[int, int, int],
    web_port: int | None = None,
    run: Runner = _run,
    fetch_kit: Callable[[str, Path, Runner], None] = _fetch_kit,
) -> str | None:
    """Fill the template over the project init.sh founded and commit it — a Web project (DEV-523) with its web too.
    Returns the kit's version, or ``None`` when there is no checkout on disk (dry-run / disabled bootstrap — like the
    charters, nothing to fill)."""
    if choice.template not in TEMPLATES:
        raise AppTemplateError(f"Šablóna „{choice.template}“ neexistuje.")
    if not (target / ".git").is_dir():
        logger.info("App template skipped for %s — no checkout at %s", slug, target)
        return None
    version = latest_kit_version(run)
    values = scaffold_values(
        name=name,
        slug=slug,
        auth_mode=auth_mode,
        ai=choice.ai,
        ports=ports,
        version=version,
        languages=choice.languages,
        web_port=web_port,
        guide=choice.guide,
    )
    with tempfile.TemporaryDirectory(prefix="nex-app-kit-") as tmp:
        _render(choice.template, values, "--into", target, Path(tmp), run, fetch_kit)
    frontends = ["frontend", *(["web"] if web_port is not None else [])]
    for frontend in frontends:
        lock = run(["npm", "install", "--package-lock-only", "--no-audit", "--no-fund"], cwd=str(target / frontend))
        if lock.returncode != 0:
            raise AppTemplateError("Frontendu šablóny sa nepodarilo pripraviť zoznam balíkov (npm install).")
    paths = [*frontends, "backend", "docker-compose.yml", "docs/AKO_ZACAT.md", ".env.example"]
    added = run(["git", "add", "--all", "--", *paths], cwd=str(target))
    committed = run(
        [
            "git",
            "commit",
            "-m",
            f"feat(scaffold): the frame of the template {choice.template} (nex-app-kit v{version})",
        ],
        cwd=str(target),
    )
    if added.returncode != 0 or committed.returncode != 0:
        raise AppTemplateError("Kostru šablóny sa nepodarilo zapísať do gitu projektu.")
    logger.info("App template %s v%s filled for %s", choice.template, version, slug)
    return version


# ── DEV-254: an existing project onto the template ───────────────────────────────────────────────────────────────
# Director 29.10.2026: „Začneme s projektom nex-knowledge“ — a project built before the template keeps its screens,
# routes and tables. The cockpit adds what makes it a project on the template (the manifest, nex-app-kit on both
# sides, nex-shared at least as new as the release was proven with) in one commit; the next version moves the screens
# into the frame and removes the project's own frame (the agents read the template's rules from then on, and the boot
# check refuses a frame that is not whole). Nothing of the project is deleted here.

MANIFEST = "frontend/app.manifest.json"
#: DEV-325: the conversion's commit carries the cockpit's current pre-commit hook too — an older project (NEX Websites,
#: July) kept a hook that runs ruff on a backend change, the cockpit has no ruff, and the commit died; the cockpit's
#: hook skips a linter that is not there.
_HOOK = ".githooks/pre-commit"
_CONVERTED_PATHS = (MANIFEST, "frontend/package.json", "frontend/package-lock.json", "backend/pyproject.toml", _HOOK)
#: The first ``dependencies = [`` of the ``[project]`` table, written one item per line.
_PROJECT_DEPENDENCIES_RE = re.compile(
    r"^\[project\][ \t]*\n(?:(?!\[).*\n)*?dependencies[ \t]*=[ \t]*\[[ \t]*\n", re.MULTILINE
)
_PIN_VERSION_RE = re.compile(r"#v(\d+\.\d+\.\d+)$")


def conversion_refusal(db, project) -> str | None:
    """Why *project* cannot be put onto an app template now, in a sentence for the Manažér — ``None`` when it can.
    The form offers the conversion greyed out with this sentence; the route refuses it with the same one."""
    from sqlalchemy import select

    from backend.db.models.versions import Version

    if project.template:
        return "Projekt už je na šablóne aplikácie."
    if project.type != "standard":
        return "Na šablónu sa zatiaľ prevádza len bežný projekt — Web projekt nie."
    if not project.source_path:
        return "Projekt nemá zdrojový priečinok, prevod nemá kam zapísať."
    active = (
        db.execute(select(Version.version_number).where(Version.project_id == project.id, Version.status == "active"))
        .scalars()
        .first()
    )
    if active:
        return f"Projekt má rozpracovanú verziu {active} — prevod počká, kým ju dokončíš."
    # DEV-287 — a project that runs at a customer is converted too: the version it goes onto the frame with carries
    # the carry-over of its data as an item of its scope (orchestrator: the transfer of data into the frame).
    return None


def has_installation(db, project_id) -> bool:
    """Does the project run anywhere — a deploy that went through, at any customer, UAT or PROD (DEV-287)?"""
    from sqlalchemy import select

    from backend.db.models.deploy import DeployEvent

    deployed = db.execute(
        select(DeployEvent.id).where(
            DeployEvent.project_id == project_id, DeployEvent.event_type == "deploy", DeployEvent.status == "ok"
        )
    ).first()
    return deployed is not None


_KIT_SERVER_LINE_RE = re.compile(r'^(?P<indent>[ \t]*)"nex-app-kit @ [^"]*",?[ \t]*$', re.MULTILINE)


def with_kit_server(pyproject_text: str, dependency: str) -> str | None:
    """``backend/pyproject.toml`` on the kit server *dependency*: the project's own nex-app-kit line replaced, or the
    line added (:func:`with_server_dependency`); ``None`` when the file has no list the cockpit can write into."""
    if _KIT_SERVER_LINE_RE.search(pyproject_text):
        return _KIT_SERVER_LINE_RE.sub(lambda m: f'{m["indent"]}"{dependency}",', pyproject_text, count=1)
    return with_server_dependency(pyproject_text, dependency)


def with_server_dependency(pyproject_text: str, dependency: str) -> str | None:
    """``backend/pyproject.toml`` with *dependency* first in ``[project].dependencies``, or ``None`` when the file has
    no such list written one item per line (then the cockpit does not guess where it goes)."""
    match = _PROJECT_DEPENDENCIES_RE.search(pyproject_text)
    if match is None:
        return None
    return pyproject_text[: match.end()] + f'    "{dependency}",\n' + pyproject_text[match.end() :]


def _pinned(spec: str) -> str | None:
    match = _PIN_VERSION_RE.search(spec or "")
    return match.group(1) if match else None


def with_template_packages(project_package: dict, scaffold_package: dict) -> tuple[dict, list[str]]:
    """The project's ``package.json`` with what the template's frontend needs: nex-app-kit at the release, nex-shared at
    least at the release's own pin, every other package of the template the project lacks (in the same section). The
    project's own packages and versions stay. Returns the package and the git specs npm must re-resolve — a git
    dependency already in the lockfile is not re-resolved by a bare install (:func:`nexshared.resolve_lockfile`)."""
    package = json.loads(json.dumps(project_package))
    present = {**package.get("devDependencies", {}), **package.get("dependencies", {})}
    resolve: list[str] = []
    for section in ("dependencies", "devDependencies"):
        for name, spec in (scaffold_package.get(section) or {}).items():
            if name == KIT_PACKAGE:
                package.setdefault(section, {})[name] = spec
                resolve.append(spec)
            elif name == nexshared.PACKAGE:
                own, wanted = _pinned(present.get(name, "")), _pinned(spec)
                if own is None or (wanted and nexshared._key(own) < nexshared._key(wanted)):
                    where = "dependencies" if name in package.get("dependencies", {}) else section
                    package.setdefault(where, {})[name] = spec
                    resolve.append(spec)
            elif name not in present:
                package.setdefault(section, {})[name] = spec
    return package, resolve


@dataclass(frozen=True)
class RaisedPackage:
    """DEV-504 — a frontend package the conversion raised because nex-app-kit asks for a newer one."""

    name: str
    old: str
    new: str

    def __str__(self) -> str:
        return f"{self.name} {self.old} → {self.new}"


@dataclass(frozen=True)
class Conversion:
    """What putting a project onto the template did: the kit's release and the packages it had to raise."""

    kit_version: str
    raised: tuple[RaisedPackage, ...] = ()


def kit_peers(kit: Path) -> dict[str, str]:
    """The packages the fetched kit release asks the app for (``peerDependencies``) — none when it says nothing."""
    try:
        return dict(json.loads((kit / "package.json").read_text(encoding="utf-8")).get("peerDependencies") or {})
    except (OSError, ValueError):
        return {}


def _floors(spec: str) -> list[tuple[int, ...]]:
    """The lowest version of each alternative of an npm range (``^6.28.0 || ^7`` → [(6, 28, 0), (7, 0, 0)]); none for
    what is not a version range (git, a path, ``*``, ``latest``)."""
    if any(mark in spec for mark in (":", "/", "#")):
        return []
    floors = []
    for alternative in spec.split("||"):
        found = re.search(r"\d+(?:\.\d+){0,2}", alternative)
        if found:
            floors.append(tuple(int(x) for x in (found.group(0).split(".") + ["0", "0"])[:3]))
    return floors


def _breaking_part(version: tuple[int, ...]) -> tuple[int, ...]:
    """What npm's caret keeps: the major, or below 1.0 the minor too."""
    return version[:1] if version[0] else version[:2]


def raise_for_kit_peers(
    project_package: dict, peers: dict[str, str], scaffold_package: dict
) -> tuple[dict, list[RaisedPackage]]:
    """DEV-504 — the project's ``package.json`` with every package it has that nex-app-kit cannot take raised to the
    template's version (the kit's own range when the template does not name it). „Cannot take“: none of the project's
    alternatives reaches the kit's breaking part (a major; below 1.0 a minor). A newer version is never lowered, what
    is not a version range is left alone, a package the project lacks is not added here
    (:func:`with_template_packages`).
    """
    package = json.loads(json.dumps(project_package))
    template = {**scaffold_package.get("devDependencies", {}), **scaffold_package.get("dependencies", {})}
    raised: list[RaisedPackage] = []
    for name, wanted in peers.items():
        needs = _floors(wanted)
        for section in ("dependencies", "devDependencies"):
            own = (package.get(section) or {}).get(name)
            if own is None or not needs:
                continue
            has = _floors(own)
            if not has or max(_breaking_part(v) for v in has) >= min(_breaking_part(v) for v in needs):
                continue
            new = template.get(name)
            if not new or not _floors(new) or min(_floors(new)) < min(needs):
                new = wanted
            package[section][name] = new
            raised.append(RaisedPackage(name, own, new))
    return package, raised


def _npm_reason(result: subprocess.CompletedProcess) -> str:
    """Why npm refused, in one line: which package the kit wants at which range and what the project has — else npm's
    last word."""
    text = f"{result.stderr or ''}\n{result.stdout or ''}"
    peer = re.search(r'peer (\S+?)@"([^"]+)" from (\S+)', text)
    found = re.search(r"Found: (\S+)@(\S+)", text)
    if peer and found and found.group(1) == peer.group(1):
        return f"{peer.group(3)} žiada {peer.group(1)} {peer.group(2)}, projekt má {found.group(2)}"
    return re.sub(r"^npm (error|ERR!) ", "", _last_words(result))


def _last_words(result: subprocess.CompletedProcess) -> str:
    """The last line git or its hook printed (stderr first) — the reason a commit was refused, short enough to show."""
    lines = [line.strip() for line in f"{result.stdout or ''}\n{result.stderr or ''}".splitlines() if line.strip()]
    errors = [line.strip() for line in (result.stderr or "").splitlines() if line.strip()]
    return ((errors or lines or ["git neodpovedal nič"])[-1])[:300]


def convert_project(
    target: Path,
    choice: TemplateChoice,
    *,
    name: str,
    slug: str,
    auth_mode: str,
    ports: tuple[int, int, int],
    run: Runner = _run,
    fetch_kit: Callable[[str, Path, Runner], None] = _fetch_kit,
) -> str:
    """Put an existing project onto the app template — its manifest, nex-app-kit in the frontend (pin and lockfile)
    and the server, nex-shared raised to the release's pin when older, a package the kit cannot take raised
    (DEV-504) — and commit it. Returns the kit's version and the raised packages.
    Every file it touched is put back when any step fails; the project's own code is never touched."""
    if choice.template not in TEMPLATES:
        raise AppTemplateError(f"Šablóna „{choice.template}“ neexistuje.")
    if not (target / ".git").is_dir():
        raise AppTemplateError("Projekt nemá na disku git — prevod na šablónu nemá kam zapísať.")
    if (target / MANIFEST).exists():
        raise AppTemplateError(f"Projekt už má manifest šablóny ({MANIFEST}) — prevod sa druhýkrát nespúšťa.")
    files = {rel: target / rel for rel in _CONVERTED_PATHS}
    for rel in ("frontend/package.json", "backend/pyproject.toml"):
        if not files[rel].is_file():
            raise AppTemplateError(f"Projektu chýba {rel} — prevod na šablónu ho potrebuje.")
    # DEV-325: an earlier attempt that failed after `git add` left these staged — start from the index of HEAD.
    run(["git", "reset", "-q", "--", *_CONVERTED_PATHS], cwd=str(target))
    pyproject_text = files["backend/pyproject.toml"].read_text(encoding="utf-8")
    version = latest_kit_version(run)
    values = scaffold_values(
        name=name,
        slug=slug,
        auth_mode=auth_mode,
        ai=choice.ai,
        ports=ports,
        version=version,
        languages=choice.languages,
    )
    # DEV-289 — a server whose packages another tool keeps (NEX Manager: Poetry with poetry.lock, built by „poetry
    # export“) is left as it is: a line written without its lock would break the build. The version's Príprava asks the
    # agent to add nex-app-kit with that tool (ICC_STANDARDS „ram_sablony“), and the frame check before Overenie sees
    # the server on AppKit.
    pyproject = with_server_dependency(pyproject_text, values["kit_server"]) or pyproject_text
    originals = {path: path.read_text(encoding="utf-8") if path.is_file() else None for path in files.values()}
    try:
        with tempfile.TemporaryDirectory(prefix="nex-app-kit-") as tmp:
            filled = Path(tmp) / "filled"
            _render(choice.template, values, "--out", filled, Path(tmp), run, fetch_kit)
            files[MANIFEST].write_text((filled / MANIFEST).read_text(encoding="utf-8"), encoding="utf-8")
            scaffold_package = json.loads((filled / "frontend" / "package.json").read_text(encoding="utf-8"))
            package, specs = with_template_packages(
                json.loads(originals[files["frontend/package.json"]]), scaffold_package
            )
            # DEV-504 — a package the kit cannot take is raised, or npm refuses the whole tree.
            package, raised = raise_for_kit_peers(package, kit_peers(Path(tmp) / "kit"), scaffold_package)
        files["frontend/package.json"].write_text(json.dumps(package, indent=2, ensure_ascii=False) + "\n", "utf-8")
        files["backend/pyproject.toml"].write_text(pyproject, encoding="utf-8")
        lock = run(
            ["npm", "install", "--package-lock-only", "--no-audit", "--no-fund", *specs], cwd=str(target / "frontend")
        )
        if lock.returncode != 0:
            raise AppTemplateError(
                f"Frontendu sa nepodarilo pripraviť zoznam balíkov so šablónou (npm install): {_npm_reason(lock)}"
            )
        if nexshared.effective_version(str(target), "frontend", KIT_PACKAGE) != version:
            raise AppTemplateError("Frontendu sa nepodarilo pripraviť zoznam balíkov so šablónou (npm install).")
        if postscaffold.PRECOMMIT_HOOK_TEMPLATE.is_file():
            files[_HOOK].parent.mkdir(parents=True, exist_ok=True)
            files[_HOOK].write_text(postscaffold.PRECOMMIT_HOOK_TEMPLATE.read_text(encoding="utf-8"), encoding="utf-8")
            files[_HOOK].chmod(0o755)
        added = run(["git", "add", "--", *[rel for rel in _CONVERTED_PATHS if files[rel].exists()]], cwd=str(target))
        committed = run(
            [
                "git",
                "commit",
                "-m",
                f"feat(template): onto the app template {choice.template} — its manifest and nex-app-kit v{version}"
                + (
                    "\n\nRaised for the kit's peers (the version adapts the code): " + ", ".join(map(str, raised))
                    if raised
                    else ""
                ),
            ],
            cwd=str(target),
        )
        if added.returncode != 0 or committed.returncode != 0:
            # DEV-325: say what git answered (a refusing hook prints its reason) — in the log and to the person.
            failed = added if added.returncode != 0 else committed
            answer = _last_words(failed)
            logger.warning("App template conversion of %s: git %s failed: %s", slug, failed.args[1], answer)
            raise AppTemplateError(f"Prevod na šablónu sa nepodarilo zapísať do gitu projektu: {answer}")
    except (AppTemplateError, OSError, ValueError) as exc:
        for path, original in originals.items():
            if original is None:
                path.unlink(missing_ok=True)
            else:
                path.write_text(original, encoding="utf-8")
        # DEV-325: what `git add` staged goes back too — the files alone were put back, the index kept the conversion.
        run(["git", "reset", "-q", "--", *_CONVERTED_PATHS], cwd=str(target))
        if isinstance(exc, AppTemplateError):
            raise
        raise AppTemplateError(f"Prevod na šablónu sa nepodaril: {exc}") from exc
    logger.info("Project %s put onto the app template %s (nex-app-kit v%s)", slug, choice.template, version)
    return Conversion(kit_version=version, raised=tuple(raised))


# ── DEV-523: the web frontend of a project already on the template ──────────────────────────────
#: What adding the web writes into a project on the template besides ``web/`` — the manifest says the app has a web,
#: the frontend and the server move to the kit release that brings the web, compose gets the web's service.
WEB_TEMPLATE_FILES = (
    MANIFEST,
    "frontend/package.json",
    "frontend/package-lock.json",
    "backend/pyproject.toml",
    "docker-compose.yml",
)


def add_web_files(
    target: Path,
    *,
    template: str,
    name: str,
    slug: str,
    auth_mode: str,
    ports: tuple[int, int, int],
    web_port: int,
    run: Runner = _run,
    fetch_kit: Callable[[str, Path, Runner], None] = _fetch_kit,
) -> str:
    """Give a project on the template its web (``web/``) — the kit release's own ``render.py --add-web`` — and move its
    frontend (nex-app-kit, nex-shared at least the release's) and its server to that release: the web signs in on the
    server's web accounts, which the release brings. Nothing is committed here (the caller commits ``web/`` and
    :data:`WEB_TEMPLATE_FILES`); when a step fails, ``web/`` goes and every file is put back. Returns the release."""
    if template not in TEMPLATES:
        raise AppTemplateError(f"Šablóna „{template}“ neexistuje.")
    if not (target / MANIFEST).is_file():
        raise AppTemplateError(f"Projekt nemá manifest šablóny ({MANIFEST}) — webový frontend šablóny nemá kam pridať.")
    if (target / "web").exists():
        raise AppTemplateError("Projekt už má priečinok web/ — webový frontend sa nepridá druhý raz.")
    # The project's manifest is the app as it is now — its AI, languages, name and initials, whatever changed since.
    own = json.loads((target / MANIFEST).read_text(encoding="utf-8"))
    ai = bool(own.get("ai"))
    languages = tuple(own.get("languages") or ("sk",))
    version = latest_kit_version(run)
    values = scaffold_values(
        name=name,
        slug=slug,
        auth_mode=auth_mode,
        ai=ai,
        ports=ports,
        version=version,
        languages=languages,
        web_port=web_port,
    )
    files = {rel: target / rel for rel in WEB_TEMPLATE_FILES}
    originals = {path: path.read_text(encoding="utf-8") if path.is_file() else None for path in files.values()}
    try:
        with tempfile.TemporaryDirectory(prefix="nex-app-kit-") as tmp:
            _render(template, values, "--into", target, Path(tmp), run, fetch_kit, extra=("--add-web",))
            # The web's manifest names the app exactly as the administration's does (its test compares them).
            same_app = {k: own[k] for k in ("template", "name", "initials", "auth", "languages") if k in own}
            (target / "web" / "app.manifest.json").write_text(
                json.dumps({**same_app, "web": True}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            scaffold_package = json.loads((target / "web" / "package.json").read_text(encoding="utf-8"))
            package, specs = with_template_packages(
                json.loads(originals[files["frontend/package.json"]] or "{}"), scaffold_package
            )
            package, _raised = raise_for_kit_peers(package, kit_peers(Path(tmp) / "kit"), scaffold_package)
        files["frontend/package.json"].write_text(json.dumps(package, indent=2, ensure_ascii=False) + "\n", "utf-8")
        pyproject = originals[files["backend/pyproject.toml"]]
        if pyproject is not None:
            files["backend/pyproject.toml"].write_text(
                with_kit_server(pyproject, values["kit_server"]) or pyproject, encoding="utf-8"
            )
        for frontend, extra_specs in (("frontend", specs), ("web", [])):
            lock = run(
                ["npm", "install", "--package-lock-only", "--no-audit", "--no-fund", *extra_specs],
                cwd=str(target / frontend),
            )
            if lock.returncode != 0:
                raise AppTemplateError(
                    f"Webový frontend: zoznam balíkov sa nepodarilo pripraviť (npm install): {_npm_reason(lock)}"
                )
    except (AppTemplateError, OSError, ValueError) as exc:
        shutil.rmtree(target / "web", ignore_errors=True)
        for path, original in originals.items():
            if original is None:
                path.unlink(missing_ok=True)
            else:
                path.write_text(original, encoding="utf-8")
        if isinstance(exc, AppTemplateError):
            raise
        raise AppTemplateError(f"Webový frontend šablóny sa nepodarilo pridať: {exc}") from exc
    logger.info("Web frontend of the template %s (nex-app-kit v%s) added to %s", template, version, slug)
    return version
