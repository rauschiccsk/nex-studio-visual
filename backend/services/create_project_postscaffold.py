"""F-004 Stage 5+6: K-004 smoke test + K-005 CI/CD wire-up + branch protection.

Both stages sú best-effort — partial success acceptable. Failure logged ako
warning, NIE 500. Manažér môže re-run / wire manually ak treba.

Per F-004 spec §3.4 + §3.5 + spec O-3 (branch protection opt-in).
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import time
from collections.abc import Callable, Sequence
from datetime import datetime, timezone
from pathlib import Path

import yaml

from backend.core.agent_env import project_env
from backend.core.local_time import local_time
from backend.services import app_languages, build_provenance, ci_runner, git_push, project_files, project_surfaces

logger = logging.getLogger(__name__)

# Container-correct templates dir: parents[2] of this file is the repo root — ``/app`` inside the backend
# image (Dockerfile ``COPY templates/ ./templates/``), ``/opt/projects/nex-studio`` in dev. The previous
# hardcoded host path ``/opt/projects/nex-studio/templates`` does NOT exist inside the container (where
# ``/opt/projects`` is the bind-mounted PROJECT workspace), so every template seed below silently logged
# "template missing" and skipped. Mirrors ``uat_provisioner.NEX_STUDIO_ROOT``.
NEX_STUDIO_ROOT = Path(__file__).resolve().parents[2]
NEX_STUDIO_TEMPLATES = NEX_STUDIO_ROOT / "templates"
CICD_TEMPLATE = NEX_STUDIO_TEMPLATES / "github-actions-workflow.yml"
#: DEV-161: the public web's own CI (``.github/workflows/web.yml``) — a Web project's web/ checked like frontend/.
WEB_WORKFLOW_TEMPLATE = NEX_STUDIO_TEMPLATES / "github-actions-web-workflow.yml"
#: DEV-711 — the secret check of every new commit. NEX Studio Visual's own file in the project: written at the
#: founding and at every template upgrade with the current rule (overwritten, never merged) — never an old one.
SECRETS_WORKFLOW_TEMPLATE = NEX_STUDIO_TEMPLATES / "github-actions-secrets-workflow.yml"
SECRETS_WORKFLOW = Path(".github") / "workflows" / "secrets.yml"
WEB_WORKFLOW = Path(".github") / "workflows" / "web.yml"
#: The ruff / type-check pre-commit hook (blocks a commit that CI Lint would reject) — copied into
#: each new project's ``.githooks/`` and activated via ``core.hooksPath`` at scaffold time (v4.0.29).
PRECOMMIT_HOOK_TEMPLATE = NEX_STUDIO_TEMPLATES / "pre-commit-hook.sh"
#: Where the pre-commit check lives in a project — tracked, so it travels with every clone.
PRECOMMIT_HOOK = Path(".githooks") / "pre-commit"
#: DEV-771 — the secret check the hook runs first: the cockpit's own script (its hook runs it from templates/ too),
#: next to the hook in the project. It reads the gitleaks to run from SECRETS_WORKFLOW, so the three travel together.
SECRET_CHECK_TEMPLATE = NEX_STUDIO_TEMPLATES / "secret-check.sh"
SECRET_CHECK = PRECOMMIT_HOOK.parent / "secret-check.sh"
# gate-g-hardening GAP 1 (CR-B): the behavioural release-acceptance script the engine runs at gate_g.
RELEASE_SMOKE_TEMPLATE = NEX_STUDIO_TEMPLATES / "release_smoke_test.sh"
# CR-R2-3 (#3): the CI `migrate` job's dotenv renderer — shipped alongside ci.yml so the gate can run.
CI_RENDER_HELPER_TEMPLATE = NEX_STUDIO_TEMPLATES / "ci_render_dotenv.py"
SMOKE_BUILD_TIMEOUT = 300  # 5 min — minimal smoke is docker compose build only
SMOKE_FULL_TIMEOUT = 600  # 10 min — full smoke incl up + health
CICD_TIMEOUT = 60
BRANCH_PROTECTION_TIMEOUT = 30

# The project's CI runner is a pair — a runner with a Docker daemon of its own — described by
# templates/ci-runner/docker-compose.yml and started by :mod:`backend.services.ci_runner` (DEV-145).
#: DEV-38: how long founding waits for the new runner to be online on GitHub before pushing ``ci.yml`` (a cold
#: start pulls the image, then registers — Career Asistent took ~6 s), how often it asks, and the per-ask cap.
CI_RUNNER_ONLINE_WAIT = 120
CI_RUNNER_ONLINE_POLL = 3
CI_RUNNER_STATUS_TIMEOUT = 20
CI_RUNNER_NEVER_ONLINE = (
    "Vykonávač kontrol sa do {wait} s neprihlásil na GitHube — prvá kontrola počká, kým sa prihlási."
)
CI_RUNNER_CANNOT_ASK = "Nepodarilo sa overiť, či je vykonávač kontrol prihlásený na GitHube — prvá kontrola môže čakať."
CI_RUNNER_NOT_STARTED = "Vykonávač kontrol sa nepodarilo spustiť — kontroly počkajú, kým ho niekto spustí."


# --- CR-V2-018 v2 two-agent charter provisioning ----------------------------
class ProvisioningError(RuntimeError):
    """v2 agent-charter provisioning failed. Unlike the best-effort post-scaffold seeds this is a HARD
    failure the caller surfaces (500 + rollback): the engine fail-closes on a missing ai-agent/auditor
    charter (``claude_agent._load_charter``), so a silent skip would re-introduce the "Agent dispatch
    failed — pipeline blocked" bug at first dispatch."""


#: charter-path slug → (role charter template, role settings template) under ``templates/``.
_V2_AGENTS: dict[str, tuple[str, str]] = {
    "ai-agent": ("ai-agent-charter.md", "ai-agent-settings.json"),
    "auditor": ("auditor-charter.md", "auditor-settings.json"),
}
_AGENT_SHARED_BASE = "agent-shared-base.md"
_UNIVERSAL_CLAUDE_MD = "project-claude-md.md"
_CHARTER_SEP = "\n\n---\n\n"
#: DEV-165: what a Web project's agents read on top — both role charters get the first, the project's root CLAUDE.md
#: the second (its table of frontends). A Štandardný project's files stay byte-for-byte as they were.
_WEB_CHARTER_ADDENDUM = "web-project-charter.md"
_WEB_CLAUDE_MD_ADDENDUM = "web-project-claude-md.md"
#: DEV-253: what the agents of a project on an app template read on top — the frame is the template's, the app adds
#: only its own screens, settings and tables. A project without a template keeps its files byte-for-byte.
_APP_TEMPLATE_CHARTER_ADDENDUM = "app-template-charter.md"
#: DEV-395: what the agents of a project whose app speaks anything but Slovak alone read on top — its languages filled
#: in. A Slovak project's files stay byte-for-byte as they were.
_APP_LANGUAGES_CHARTER_ADDENDUM = "app-languages-charter.md"


def _is_web(project_type: str) -> bool:
    return project_surfaces.WEB_DIRECTORY in project_surfaces.frontend_directories(project_type)


def project_type_rules(
    project_type: str, template: str | None = None, languages: Sequence[str] = app_languages.DEFAULT_LANGUAGES
) -> str:
    """The rules a project adds to the charters — the Web addendum in a Web project (DEV-165), the app template's in a
    project founded on one (DEV-253) and its languages' in one whose app speaks anything but Slovak alone (DEV-395),
    else nothing. The build agents and Poradca (DEV-171) read them from here, so they never judge by different rules."""
    addenda = ([_WEB_CHARTER_ADDENDUM] if _is_web(project_type) else []) + (
        [_APP_TEMPLATE_CHARTER_ADDENDUM] if template else []
    )
    texts = [(NEX_STUDIO_TEMPLATES / name).read_text(encoding="utf-8").rstrip() + "\n" for name in addenda]
    if template and app_languages.is_multilingual(languages):
        texts.append(languages_rules(languages))
    return _CHARTER_SEP.join(texts)


def languages_rules(languages: Sequence[str]) -> str:
    """DEV-395 — the languages addendum with the project's languages filled in."""
    text = (NEX_STUDIO_TEMPLATES / _APP_LANGUAGES_CHARTER_ADDENDUM).read_text(encoding="utf-8").rstrip() + "\n"
    filled = {
        "{{LANGUAGES}}": app_languages.describe(languages),
        "{{MAIN}}": languages[0],
        "{{CODES}}": json.dumps(list(languages)),
        "{{MIN_KIT}}": app_languages.kit_needed(languages),
    }
    for token, value in filled.items():
        text = text.replace(token, value)
    return text


def role_charter_text(
    base_text: str,
    role_template: Path,
    project_type: str,
    template: str | None = None,
    languages: Sequence[str] = app_languages.DEFAULT_LANGUAGES,
) -> str:
    """A role's charter as the project gets it: the shared base, the role's template and the project's addenda —
    Web (DEV-165), app template (DEV-253), languages (DEV-395)."""
    text = base_text + _CHARTER_SEP + role_template.read_text(encoding="utf-8")
    rules = project_type_rules(project_type, template, languages)
    if rules:
        text = text.rstrip() + _CHARTER_SEP + rules
    return text


def web_claude_md_section() -> str:
    """The table of a Web project's frontends, appended to its root CLAUDE.md (DEV-165)."""
    return (NEX_STUDIO_TEMPLATES / _WEB_CLAUDE_MD_ADDENDUM).read_text(encoding="utf-8")


#: v1-era charter dirs the v1 ``init.sh`` still emits but the v2 two-agent engine never reads (it reads
#: ONLY ``.claude/agents/{ai-agent,auditor}/CLAUDE.md``) — removed so a v2 project is clean v2 shape.
_V1_AGENT_DIRS = ("designer", "implementer", "customer")

#: DEV-217: where the role dirs the cockpit no longer has go — out of ``.claude/agents/``, never deleted. 24.10.2026
#: NEX Manager and NEX Inbox still carried the first version's designer/implementer/coordinator/customer rules,
#: 483–712 lines written for each project and kept only on disk; the audit of 28.07.2026 had forbidden deleting them.
#: Director: „Áno, súhlasím, presuň ich do archívu a implementuj“.
RETIRED_ROLES_DIR = ".claude/agents-v1-archiv"
RETIRED_ROLES_NOTE = "README.md"
_RETIRED_ROLES_HEADER = (
    "# Pravidlá rolí z prvej verzie NEX Studio Visual\n\n"
    "NEX Studio Visual spočiatku pracovalo s viacerými agentmi (designer, implementer, coordinator, customer). "
    "Dnes pracuje len s rolami ai-agent a auditor v `.claude/agents/`. Pravidlá rolí, ktoré NEX Studio Visual už nemá, "
    "sa sem presunuli pri obnove pravidiel agenta (DEV-217), aby ich nikto nepovažoval za platné pokyny. Nič sa "
    "nezmazalo.\n\n"
)

#: DEV-46: the skills the cockpit ships to every build agent — ``templates/skills/<name>/SKILL.md``, written into the
#: project as ``.claude/skills/<name>/SKILL.md`` next to the charters and refreshed with them. A directory with
#: ``SKILL.md`` is the only shape Claude Code loads: the two skills the project template used to copy as loose
#: ``.claude/skills/<name>.md`` files were never seen by any agent (measured 09.10.2026 on 2.1.294 with the
#: cockpit's own ``--setting-sources user,project``). At start an agent reads only each skill's ``description``;
#: the body is loaded when it uses the skill — so a procedure needed only sometimes costs the charter one sentence.
SKILLS_TEMPLATE_DIR = NEX_STUDIO_TEMPLATES / "skills"
SKILL_FILE = "SKILL.md"
#: Written into every skill the cockpit puts into a project, right after its front matter. It tells a human not to
#: edit the copy, and it is how a refresh knows which skills are the cockpit's: a retired one carrying it is
#: removed, a skill without it is left alone — it is not ours to delete.
COCKPIT_SKILL_MARKER = (
    "<!-- NEX Studio Visual zapisuje a obnovuje túto zručnosť zo šablóny; v projekte ju neupravuj. -->"
)
#: DEV-576: the marker older versions wrote — skills on the projects' disks still carry it until their next refresh.
PREVIOUS_SKILL_MARKERS = (
    "<!-- NEX Studio: túto zručnosť zapisuje a obnovuje kokpit zo šablóny; v projekte ju neupravuj. -->",
)


def is_cockpit_skill(text: str) -> bool:
    """Whether a skill's text carries the marker of the cockpit — the one it writes now or one it wrote before."""
    return any(marker in text for marker in (COCKPIT_SKILL_MARKER, *PREVIOUS_SKILL_MARKERS))


#: What the old project template (Knowledge Base ``templates/claude-project/init.sh``) copied as loose files. Claude
#: Code never loaded them; the same skills now come from ``templates/skills/``, so the loose copies are removed.
_LOOSE_TEMPLATE_SKILLS = ("tdd.md", "systematic-debugging.md")
#: DEV-253: skills only a project on an app template gets — and the ones the template makes wrong there (its sign-in
#: and the launch from NEX Manager are the template's, so a procedure for building them would mislead the agent).
TEMPLATE_ONLY_SKILLS = frozenset({"sablona-aplikacie"})
SKILLS_THE_TEMPLATE_REPLACES = frozenset({"nex-manager-launch"})
_FRONT_MATTER_END = "\n---\n"


def cockpit_skills(app_template: str | None = None) -> dict[str, str]:
    """The skills the cockpit ships to a project, name → the ``SKILL.md`` text it gets (marker included) — a project on
    an app template gets the template's skills instead of those the template replaces (DEV-253)."""
    if not SKILLS_TEMPLATE_DIR.is_dir():
        return {}
    left_out = SKILLS_THE_TEMPLATE_REPLACES if app_template else TEMPLATE_ONLY_SKILLS
    skills = {}
    for skill_dir in sorted(SKILLS_TEMPLATE_DIR.iterdir()):
        template = skill_dir / SKILL_FILE
        if template.is_file() and skill_dir.name not in left_out:
            front, end, body = template.read_text(encoding="utf-8").partition(_FRONT_MATTER_END)
            skills[skill_dir.name] = f"{front}{end}\n{COCKPIT_SKILL_MARKER}\n{body}"
    return skills


def _sync_skills(claude_dir: Path, app_template: str | None = None) -> int:
    """Make the project's cockpit skills equal to the templates. Returns how many files were written or removed.

    Writes only what differs (so an unchanged project keeps its modification times), removes a retired cockpit
    skill (one carrying :data:`COCKPIT_SKILL_MARKER` whose template is gone) and the old template's loose files.
    A skill the cockpit did not write stays. Raises :class:`OSError`; the callers decide whether that is fatal."""
    skills_dir = claude_dir / "skills"
    wanted = cockpit_skills(app_template)
    changed = 0
    for name, text in wanted.items():
        target = skills_dir / name / SKILL_FILE
        if target.is_file() and target.read_text(encoding="utf-8") == text:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        changed += 1
    if not skills_dir.is_dir():
        return changed
    for entry in sorted(skills_dir.iterdir()):
        skill = entry / SKILL_FILE
        if (
            entry.is_dir()
            and entry.name not in wanted
            and skill.is_file()
            and is_cockpit_skill(skill.read_text(encoding="utf-8"))
        ):
            shutil.rmtree(entry)
            changed += 1
    for loose in _LOOSE_TEMPLATE_SKILLS:
        if (skills_dir / loose).is_file():
            (skills_dir / loose).unlink()
            changed += 1
    return changed


def role_settings_text(settings_tpl: Path, project_root: Path) -> str:
    """A role's ``settings.json`` (its deny profile) for the project at *project_root*.

    ``<PROJECT_ROOT>`` = the project root = the agent's cwd at dispatch (claude_agent runs with
    cwd=PROJECTS_ROOT/slug), so the absolute deny/allow globs match the files the agent touches.

    The LEADING EXTRA SLASH is not a typo and is load-bearing. Claude Code's path rules spell an ABSOLUTE path with
    a double slash — ``Edit(//opt/projects/demo/CLAUDE.md)``; a single slash is read as relative to the settings
    file's own directory, so it silently matches nothing. Verified against the real CLI: a deny on
    ``Read(/tmp/x/target.txt)`` let the read through, the same rule written ``Read(//tmp/x/target.txt)`` blocked it.
    Every path deny in these profiles was written the single-slash way, so even once the profile is actually loaded
    (it now is — see ``build_claude_argv``), the file rules would have gone on matching nothing while the
    ``Bash(...)`` rules beside them worked. Two bugs, one appearance."""
    return settings_tpl.read_text(encoding="utf-8").replace("<PROJECT_ROOT>", "//" + str(project_root).lstrip("/"))


def refresh_v2_agent_charters(
    project_root: Path,
    slug: str,
    *,
    project_type: str = project_surfaces.STANDARD,
    template: str | None = None,
    languages: Sequence[str] = app_languages.DEFAULT_LANGUAGES,
) -> int:
    """Prepíš rolové charty zo šablóny NEX Studia. Vracia počet obnovených rolí (ICCINT-51).

    Chartu píše :func:`provision_v2_agent_charters` RAZ, pri založení projektu, a engine ju pri každom
    spustení agenta číta z tej kópie (``claude_agent._load_charter``). Šablóna má od 23.08.2026 jediného
    vlastníka, ale kópie sa už neobnovujú — takže každé zlepšenie pravidiel sa mlčky zastaví pred
    existujúcimi projektmi. 02.09.2026 sa to prejavilo naplno: nové pravidlo pre rýchlu dráhu sa
    nedostalo ani do jedného.

    ÚZKY zásah, zámerne. Nevolá sa celé zakladanie — to prepisuje aj koreňové ``CLAUDE.md``, nastavenia,
    značku dôvery a upratuje adresáre v1. Zastarávajú len rolové charty a zručnosti kokpitu (DEV-46), tak sa
    obnovujú len tie. Vracia počet obnovených rolí; zručnosti len zapíše do logu.

    Volá sa pred každým novým sedením agenta (``claude_agent._refresh_rules``, DEV-47), aj v prevzatých
    projektoch: pri prevzatí sa ich pôvodné súbory odložili ako ``.pre-nex-studio`` a rolové charty sú odvtedy
    kokpitove. Do DEV-47 sa volala len pri štarte stavby a prevzaté projekty vynechávala — zmena pravidiel sa
    do bežiacej stavby nedostala vôbec a do NEX Inboxu a NEX Managera nikdy.

    Best-effort: chýbajúci projekt, chýbajúca šablóna ani zlyhaný zápis nesmú zhodiť stavbu. Agent by
    v najhoršom prípade bežal podľa starších pravidiel, čo je presne dnešný stav — nie zhoršenie.

    DEV-165: ``project_type`` rozhoduje o dodatku Web projektu — volajúci ho berie z kokpitu (``Project.type``).
    DEV-253: ``template`` (``Project.template``) o doplnku a zručnostiach šablóny aplikácie.
    DEV-395: ``languages`` (``Project.languages``) o doplnku jazykov aplikácie.

    DEV-196: pravidlá agenta nie sú v gite projektu, takže projekt znovu naklonovaný z GitHubu ich nemá — obnova
    preto založí aj chýbajúci priečinok roly a zapíše aj nastavenia roly (``settings.json``), ako pri založení.
    """
    claude_dir = project_root / ".claude"
    if not project_root.is_dir() or not claude_dir.is_dir():
        return 0
    base_tpl = NEX_STUDIO_TEMPLATES / _AGENT_SHARED_BASE
    if not base_tpl.is_file():
        logger.warning("charter refresh SKIPPED for slug=%s — shared base template missing", slug)
        return 0
    base_text = base_tpl.read_text(encoding="utf-8").rstrip()

    refreshed = 0
    for role_slug, (charter_tpl_name, settings_tpl_name) in _V2_AGENTS.items():
        charter_tpl = NEX_STUDIO_TEMPLATES / charter_tpl_name
        settings_tpl = NEX_STUDIO_TEMPLATES / settings_tpl_name
        role_dir = claude_dir / "agents" / role_slug
        if not charter_tpl.is_file() or not settings_tpl.is_file():
            continue
        wanted = {
            role_dir / "CLAUDE.md": role_charter_text(base_text, charter_tpl, project_type, template, languages),
            role_dir / "settings.json": role_settings_text(settings_tpl, project_root),
        }
        try:
            role_dir.mkdir(parents=True, exist_ok=True)
            written = 0
            for path, text in wanted.items():
                if path.is_file() and path.read_text(encoding="utf-8") == text:
                    continue  # už sedí — nezapisujeme, nech sa nemení čas úpravy zbytočne
                path.write_text(text, encoding="utf-8")
                written += 1
            refreshed += 1 if written else 0
        except OSError as exc:
            logger.warning("charter refresh failed for slug=%s role=%s: %s", slug, role_slug, exc)
    # DEV-217: the roles the cockpit no longer has leave .claude/agents/ for the archive — the same moment, the same
    # leniency: a failure is logged and the agent runs, as it did with them beside it.
    try:
        archive_retired_roles(project_root, slug)
    except (OSError, project_files.PrivateFileRefused) as exc:
        logger.warning("retired roles not archived for slug=%s: %s", slug, exc)
    # DEV-46: the skills travel with the charters — the same template owner, the same moment, the same leniency.
    try:
        skills_changed = _sync_skills(claude_dir, template)
    except OSError as exc:
        skills_changed = 0
        logger.warning("skill refresh failed for slug=%s: %s", slug, exc)
    if refreshed or skills_changed:
        logger.info("charter refresh: slug=%s roles=%d skills=%d obnovené zo šablóny", slug, refreshed, skills_changed)
    return refreshed


def archive_retired_roles(project_root: Path, slug: str) -> list[str]:
    """Move every role dir of ``.claude/agents/`` the cockpit no longer has to :data:`RETIRED_ROLES_DIR` — whole, byte
    for byte, never over an archived one — and say so in its note. Returns the roles moved (DEV-217).

    Git must never see the archive: it is excluded in the repository's own ``.git/info/exclude`` (no tracked file of
    the project changes) and nothing moves unless ``git check-ignore`` then confirms it — a project whose own rules
    would put the archive into git keeps its dirs where they are."""
    agents = project_root / ".claude" / "agents"
    if not agents.is_dir():
        return []
    retired = sorted(d.name for d in agents.iterdir() if d.is_dir() and not d.is_symlink() and d.name not in _V2_AGENTS)
    if not retired:
        return []
    archive = project_root / RETIRED_ROLES_DIR
    if (project_root / ".git").exists():
        project_files.exclude_locally(
            project_root,
            f"/{RETIRED_ROLES_DIR}/",
            "NEX Studio Visual (DEV-217): rules of roles the cockpit no longer has.",
        )
        if not project_files.git_ignores(project_root, f"{RETIRED_ROLES_DIR}/{RETIRED_ROLES_NOTE}"):
            logger.warning("retired roles of slug=%s left in place — git would see %s", slug, RETIRED_ROLES_DIR)
            return []
    if not archive.exists():
        archive.mkdir(parents=True)
        project_files.own_like(project_root, archive)
    moved = []
    for role in retired:
        target, n = archive / role, 2
        while target.exists() or target.is_symlink():
            target, n = archive / f"{role}-{n}", n + 1
        shutil.move(str(agents / role), str(target))
        moved.append(target.name)
    note = archive / RETIRED_ROLES_NOTE
    text = note.read_text(encoding="utf-8") if note.is_file() else _RETIRED_ROLES_HEADER
    when = local_time(datetime.now(timezone.utc)).strftime("%d.%m.%Y")
    note.write_text(f"{text}- {when} presunuté: {', '.join(moved)}\n", encoding="utf-8")
    project_files.own_like(project_root, note)
    logger.info("retired roles of slug=%s moved to %s: %s", slug, RETIRED_ROLES_DIR, ", ".join(moved))
    return moved


def provision_v2_agent_charters(
    project_root: Path,
    slug: str,
    project_name: str,
    *,
    adopted: bool,
    project_type: str = project_surfaces.STANDARD,
    template: str | None = None,
    languages: Sequence[str] = app_languages.DEFAULT_LANGUAGES,
) -> None:
    """Write the v2 two-agent ``Pravidlá agenta`` charters into the freshly-scaffolded project and
    normalise it to v2 shape. HARD requirement (raises :class:`ProvisioningError` on failure).

    ``project_root`` MUST be the path the engine treats as the project root — ``PROJECTS_ROOT / slug``
    (= the agent's cwd + the charter-read root at dispatch, ``claude_agent``). Callers pass that, NOT
    ``project.source_path``: the two are equal under the system invariant, but the engine hardcodes
    ``PROJECTS_ROOT / slug``, so binding here guarantees the charter files land where the engine reads
    them AND the absolute deny/allow globs in ``settings.json`` match the agent's actual cwd.

    For each v2 role (``ai-agent``, ``auditor``): write ``.claude/agents/<role>/CLAUDE.md`` =
    shared base + role charter (concatenated — the engine reads the single file via
    ``--append-system-prompt``, so the join MUST happen here at scaffold time), and ``settings.json``
    with the ``<PROJECT_ROOT>`` placeholder substituted to ``project_root``. Then replace the v1
    universal ``CLAUDE.md`` (which the ``claude`` CLI auto-loads from cwd) with the v2-native one and
    remove the v1-only charter dirs (designer/implementer/customer) the engine never reads.

    No-op (info log, no raise) when there is no checkout on disk (dry-run / disabled bootstrap),
    mirroring ``project_memory.seed_memory`` and Stage 4."""
    claude_dir = project_root / ".claude"
    if not project_root.is_dir() or not claude_dir.is_dir():
        logger.info(
            "v2 charter provisioning SKIPPED — no scaffold on disk for slug=%s (dry-run / disabled bootstrap)",
            slug,
        )
        return

    base_tpl = NEX_STUDIO_TEMPLATES / _AGENT_SHARED_BASE
    if not base_tpl.is_file():
        raise ProvisioningError(
            f"v2 charter provisioning failed (slug={slug}): shared base template missing at {base_tpl}"
        )
    base_text = base_tpl.read_text(encoding="utf-8").rstrip()

    for role_slug, (charter_tpl_name, settings_tpl_name) in _V2_AGENTS.items():
        charter_tpl = NEX_STUDIO_TEMPLATES / charter_tpl_name
        settings_tpl = NEX_STUDIO_TEMPLATES / settings_tpl_name
        if not charter_tpl.is_file() or not settings_tpl.is_file():
            raise ProvisioningError(
                f"v2 charter provisioning failed (slug={slug}): missing template(s) for role "
                f"{role_slug} (expected {charter_tpl} + {settings_tpl})"
            )
        role_dir = claude_dir / "agents" / role_slug
        try:
            role_dir.mkdir(parents=True, exist_ok=True)
            # ICCINT-87: v prevzatom projekte sú tieto súbory Manažérove — písané skôr, než kokpit ten
            # priečinok prvý raz uvidel. Prepísať ich je správne (staré pravidlá popisujú zrušený
            # trojagentný svet a agent by podľa nich pracoval inak, než kokpit riadi), ale zahodiť ich
            # bez stopy nie. Koreňová charta zálohu dostávala, rolové pravidlá nie — a to bola jediná
            # nekonzistentnosť. Zmerané 09.09.2026 pri prevzatí NEX Managera: auditorova charta sa
            # zmenšila zo 707 na 211 riadkov. Vtedy sa nič nestratilo len preto, že súbor bol v gite.
            if adopted:
                _preserve_before_overwrite(role_dir / "CLAUDE.md", slug=slug)
                _preserve_before_overwrite(role_dir / "settings.json", slug=slug)
            (role_dir / "CLAUDE.md").write_text(
                role_charter_text(base_text, charter_tpl, project_type, template, languages),
                encoding="utf-8",
            )
            (role_dir / "settings.json").write_text(role_settings_text(settings_tpl, project_root), encoding="utf-8")
        except OSError as exc:
            raise ProvisioningError(
                f"v2 charter provisioning failed (slug={slug}): writing {role_slug} charter: {exc}"
            ) from exc
    # DEV-46: the charters name the skills, so a project gets both or neither.
    try:
        _sync_skills(claude_dir, template)
    except OSError as exc:
        raise ProvisioningError(f"v2 charter provisioning failed (slug={slug}): writing skills: {exc}") from exc

    universal_tpl = NEX_STUDIO_TEMPLATES / _UNIVERSAL_CLAUDE_MD
    if not universal_tpl.is_file():
        raise ProvisioningError(
            f"v2 charter provisioning failed (slug={slug}): universal CLAUDE.md template missing at {universal_tpl}"
        )
    # An ADOPTED project's CLAUDE.md is the Manager's own, written before the cockpit ever saw this
    # directory — so it is kept, not clobbered. This whole block only ever checked that the directory
    # exists, which is equally true of every project on this host, and then overwrote the root charter
    # unconditionally. On a NEW project that is right (the file is init.sh's own template output); on an
    # adopted one it silently destroyed hand-written rules. The v2 charter still lands, so the project
    # is normalised either way — the previous file simply survives beside it.
    universal_text = universal_tpl.read_text(encoding="utf-8").replace("{{PROJECT_NAME}}", project_name)
    if _is_web(project_type):
        universal_text = universal_text.rstrip("\n") + "\n" + web_claude_md_section()
    existing_charter = project_root / "CLAUDE.md"
    try:
        if adopted:
            _preserve_before_overwrite(existing_charter, slug=slug)
        existing_charter.write_text(universal_text, encoding="utf-8")
    except OSError as exc:
        raise ProvisioningError(
            f"v2 charter provisioning failed (slug={slug}): writing universal CLAUDE.md: {exc}"
        ) from exc

    if adopted:
        # The v1 role names are NOT ours to reclaim in a directory we did not create. An adopted ICC
        # project carries real ``.claude/agents/{designer,implementer}`` charters the Director wrote;
        # deleting them as "v1 clutter" would destroy live configuration on the strength of a name.
        logger.info(
            "Adopted project slug=%s — left the pre-existing agent charters and state files untouched",
            slug,
        )
    else:
        # Remove the v1-only charter dirs (cosmetic clutter the engine never reads) — best-effort within
        # this hard step: a leftover dir does not block the build, so cleanup failure is swallowed.
        for v1_dir in _V1_AGENT_DIRS:
            shutil.rmtree(claude_dir / "agents" / v1_dir, ignore_errors=True)
        # Also drop the stale v1-role session-state files at the project root (.nex-{designer,implementer,
        # customer}-state.md) — a v2 project only has the ai-agent + auditor roles. Gitignored, disk-only
        # clutter; best-effort (a leftover file does not block the build).
        for v1_role in _V1_AGENT_DIRS:
            (project_root / f".nex-{v1_role}-state.md").unlink(missing_ok=True)

    # CR-V2-030: mark the project trusted so claude — the interactive "Surový terminál" OR the headless
    # dispatch — never hits its first-run "Do you trust this folder?" dialog. A NEX-Studio-created project
    # is trusted by construction. Best-effort (never raises); only sets the trust flag, never disables the
    # permission system.
    _mark_project_trusted(project_root)

    logger.info("v2 agent charters provisioned + project normalised to v2 shape (slug=%s)", slug)


def _preserve_before_overwrite(path: Path, *, slug: str) -> None:
    """Odlož Manažérov súbor bokom, kým ho prepíšeme charterom kokpitu (ICCINT-87).

    Platí LEN pre prevzatý projekt: v ňom sú ``CLAUDE.md`` aj pravidlá v ``.claude/agents/`` písané
    predtým, než kokpit ten priečinok prvý raz uvidel. Prepísať ich je správne — staré pravidlá
    popisujú zrušený trojagentný svet a agent by podľa nich pracoval inak, než kokpit riadi — ale
    zahodiť ich bez stopy nie.

    ⚠️ **Jedna funkcia pre všetky tri súbory zámerne.** Koreňová charta zálohu dostávala a rolové
    pravidlá nie; nebolo to rozhodnutie, len to, že poistka bola napísaná pri jednom zápise z troch.
    Kým je na jednom mieste, štvrtý zápis ju buď použije, alebo ju stráž nájde chýbať.

    Zmerané 09.09.2026 pri prevzatí NEX Managera: ``.claude/agents/auditor/CLAUDE.md`` sa zmenšil zo
    707 na 211 riadkov a začínal slovami „Auditor Agent — NEX Manager", takže bol projektu vlastný.
    Nič sa nestratilo iba preto, že súbor bol v gite. Pri neverzovanom projekte by zmizol bez stopy.

    Opakované prevzatie zálohu NEPREPÍŠE — inak by druhý beh uložil vedľa seba našu vlastnú kópiu
    a originál by zmizol. Neexistujúci súbor je bežný prípad, nie chyba.
    """
    if not path.is_file():
        return
    preserved = path.with_name(path.name + ".pre-nex-studio")
    if preserved.exists():
        return
    shutil.copy2(path, preserved)
    logger.warning(
        "Adopted project slug=%s already had %s — kept it as %s before writing the v2 charter",
        slug,
        path.name,
        preserved.name,
    )


def _mark_project_trusted(project_root: Path) -> None:
    """CR-V2-030: set ``hasTrustDialogAccepted=True`` for ``project_root`` in the claude CLI config
    (``$CLAUDE_CONFIG_DIR/.claude.json``), so neither a headless ``claude -p`` dispatch nor the interactive
    raw terminal blocks on claude's first-run "Do you trust this folder?" dialog.

    This is EXACTLY what clicking "Yes, I trust this folder" writes — it does NOT disable the permission
    system (the agent's ``settings.json`` allow/deny still apply; we never pass ``--dangerously-skip-
    permissions``). Best-effort: a missing / unreadable / unwritable config is logged, never raised (the
    headless build works regardless — only the interactive terminal would re-show the dialog). Idempotent:
    skips the write when already trusted. Atomic write (temp + ``os.replace``) so a crash can never
    truncate the shared config; the read-modify-write window is tiny but not locked (acceptable for a
    boolean flag — re-applied on the next provision if a concurrent claude write ever loses it)."""
    config_dir = os.environ.get("CLAUDE_CONFIG_DIR") or str(Path.home() / ".claude")
    config_path = Path(config_dir) / ".claude.json"
    if not config_path.is_file():
        logger.warning("trust mark SKIPPED — claude config not found at %s", config_path)
        return
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("trust mark SKIPPED — claude config unreadable (%s): %s", config_path, exc)
        return
    if not isinstance(data, dict):
        logger.warning("trust mark SKIPPED — claude config is not a JSON object (%s)", config_path)
        return
    projects = data.setdefault("projects", {})
    key = str(project_root)
    entry = projects.get(key)
    if not isinstance(entry, dict):
        entry = {}
        projects[key] = entry
    if entry.get("hasTrustDialogAccepted") is True:
        return  # already trusted — never rewrite the shared config needlessly
    entry["hasTrustDialogAccepted"] = True
    try:
        tmp = config_path.with_name(config_path.name + ".nexstudio-tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        os.replace(tmp, config_path)
    except OSError as exc:
        logger.warning("trust mark write failed for %s: %s", project_root, exc)
        return
    logger.info("project marked trusted in claude config (%s)", project_root)


def run_post_scaffold_steps(
    *,
    target: str,
    slug: str,
    repo_url: str | None,
    project_type: str,
    auth_mode: str,
    enable_cicd: bool,
    full_smoke: bool,
    enable_branch_protection: bool,
    github_org: str | None = None,
) -> list[str]:
    """Orchestrate K-004 (smoke) + K-005 (CI/CD) + branch protection.

    Best-effort — every step caught + logged as warning. Žiadny step nezdvíha
    HTTPException; partial success je acceptable (Manažér can finish manually).

    RETURNS the Slovak warnings describing what did NOT finish, so "the Manager can finish manually"
    stops being a promise nobody keeps. This was declared ``-> None`` and every failure ended in
    ``logger.warning(); return``; the route ignored it, committed, and answered 201. The cockpit then
    drew a fully-created project whose CI was never wired, whose runner was never provisioned and whose
    smoke test never ran — the failure existing only in a backend log nobody reads. The steps are still
    best-effort and still never abort the create; the difference is that the Manager is told.

    ``github_org`` is the configured organisation (``template_bootstrap.resolve_github_org``),
    threaded through so the steps that derive an ``owner/repo`` from a MISSING ``repo_url`` use the
    operator's setting instead of a hardcoded owner. The route always passes it; it stays optional
    for the module's direct callers (tests/manual re-runs) with the registry default as fallback.
    """
    target_path = Path(target) if target else None
    warnings: list[str] = []

    # Named so a failure can be REPORTED as the thing it was, not as "a post-scaffold step". Each label
    # is the Slovak the Manager reads in the cockpit; the English detail goes to the log.
    # A step may RETURN a Slovak sentence: it finished, but with something the Manager must know
    # (the app was built but never answered its health probe, say). That is not a failure — it does not
    # stop the chain — but it is not silence either, which is what it used to be.
    steps: list[tuple[str, Callable[[], str | None]]] = []
    if target_path and target_path.is_dir():
        steps += [
            ("overovací (smoke) test", lambda: _run_smoke_test(target_path, slug, full=full_smoke)),
            ("príprava testu pre vydanie", lambda: _seed_release_smoke_test(target_path, slug)),
            # Commit + push the v2-shape normalisation (and archetype/smoke seeds) BEFORE the CI commit so
            # the fresh project has a clean working tree and the remote reflects the real v2 shape (not the
            # v1 template it was bootstrapped from). Commit order: bootstrap → normalise → CI.
            (
                "uloženie a odoslanie štruktúry na GitHub",
                lambda: _commit_and_push_scaffold_finalisation(target_path, slug),
            ),
        ]
        if enable_cicd:
            steps += [
                # The ci.yml runs on ``andros-ubuntu-<slug>`` (self-hosted) — without that runner every job queues
                # forever (the nex-shopify gap, Director 2026-07-16). DEV-38: the runner FIRST, online on GitHub,
                # and only then ci.yml — a first run queued before its runner existed waited minutes, or a day.
                ("spustenie vykonávača kontrol", lambda: start_ci_runner(slug, repo_url, github_org=github_org)),
                ("nastavenie automatickej kontroly (CI)", lambda: _wire_cicd_workflow(target_path, slug)),
            ]
            if project_surfaces.WEB_DIRECTORY in project_surfaces.frontend_directories(project_type):
                steps.append(
                    ("nastavenie automatickej kontroly webu (CI)", lambda: _wire_web_workflow(target_path, slug))
                )
            steps.append(("nastavenie kontroly pred uložením", lambda: _wire_precommit_hook(target_path, slug)))
    else:
        logger.warning("Skipping K-004 smoke test — target %r not a directory", target)
        warnings.append("Projekt nemá na disku priečinok, takže sa nepripravila jeho štruktúra ani overovacie testy.")
    if enable_branch_protection and repo_url:
        steps.append(
            (
                "ochrana hlavnej vetvy na GitHube",
                lambda: _enable_branch_protection(repo_url, slug, github_org=github_org),
            )
        )

    # v4.0.40 (fix B): a HARD guard so NO best-effort step can 500 the create. The individual steps handle
    # their own non-zero subprocess exits, but a MISSING binary (docker/gh not on PATH → FileNotFoundError,
    # an OSError) or a TimeoutExpired would otherwise propagate to create_project's `except OSError` and
    # abort the whole create. Partial success is acceptable here (the Manažér can finish CI/smoke manually),
    # so swallow + log and let the project be created — but SAY which step it was.
    for index, (label, step) in enumerate(steps):
        try:
            note = step()
            if note:
                warnings.append(note)
        except Exception as exc:  # noqa: BLE001 — best-effort by contract: never abort the create
            logger.warning(
                "Post-scaffold step %r failed (slug=%s) — project still created, finish manually: %s",
                label,
                slug,
                exc,
            )
            warnings.append(f"Nedokončil sa krok „{label}“ — projekt je založený, tento krok treba dorobiť ručne.")
            remaining = [lbl for lbl, _ in steps[index + 1 :]]
            if remaining:
                warnings.append("Preskočili sa preto aj ďalšie kroky: " + ", ".join(remaining) + ".")
            break

    return warnings


def _run_smoke_test(target: Path, slug: str, *, full: bool) -> str | None:
    """K-004: docker compose build (minimal) alebo build + up + health (full)."""
    compose_file = target / "docker-compose.yml"
    if not compose_file.is_file():
        logger.info(
            "K-004 smoke test SKIPPED — no docker-compose.yml in %s (slug=%s)",
            target,
            slug,
        )
        return

    logger.info("K-004 smoke test starting (slug=%s, full=%s)", slug, full)

    # The health verdict, carried out of the try/finally below. None = nothing to report.
    unhealthy: str | None = None

    # ICCINT-166: z ktorej zmeny sa obraz stavia — ako pri každej stavbe, ktorú kokpit spúšťa. To isté prostredie
    # dostane aj ``up`` a ``down``: projekt, ktorý by premennú v compose vyžadoval, by inak ostal bežať.
    compose_env = project_env(build_provenance.build_env(compose_file))  # DEV-227

    # Minimal smoke: docker compose build (always run)
    build_result = subprocess.run(
        ["docker", "compose", "build"],
        cwd=str(target),
        env=compose_env,
        capture_output=True,
        text=True,
        timeout=SMOKE_FULL_TIMEOUT if full else SMOKE_BUILD_TIMEOUT,
        check=False,
    )
    if build_result.returncode != 0:
        # Log stderr tail; don't raise — best-effort
        stderr_tail = "\n".join(build_result.stderr.strip().splitlines()[-10:])
        logger.warning(
            "K-004 smoke test FAIL (slug=%s, exit=%d): %s",
            slug,
            build_result.returncode,
            stderr_tail,
        )
        return

    if not full:
        logger.info("K-004 minimal smoke test PASS (slug=%s)", slug)
        return

    # Full smoke: up -d, wait healthy, health endpoint, then down -v
    try:
        up_result = subprocess.run(
            ["docker", "compose", "up", "-d"],
            cwd=str(target),
            env=compose_env,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        if up_result.returncode != 0:
            stderr_tail = "\n".join(up_result.stderr.strip().splitlines()[-5:])
            logger.warning("K-004 full smoke 'up' FAIL (slug=%s): %s", slug, stderr_tail)
            return

        # DEV-349: the health is asked INSIDE the app's own stack, with the Verifikácia's probe, on the backend's own
        # port and health path. Until 10.11.2026 it was ``curl http://127.0.0.1:<published port>/health`` from inside
        # the cockpit's container — its own network, its own loopback: no app could ever answer, every project founded
        # on the template was told it "probably did not start" (Orthodox Register, NEX Legal Watch).
        unhealthy = _ask_backend_health(target, compose_file, slug, compose_env)
    finally:
        # Cleanup — always run docker compose down -v even if up failed
        subprocess.run(
            ["docker", "compose", "down", "-v"],
            cwd=str(target),
            env=compose_env,
            capture_output=True,
            timeout=60,
            check=False,
        )

    # Not "PASS" unconditionally. This line ran whatever happened above — after a health probe that timed
    # out, and after one that was skipped entirely for want of a derivable port — so the one record of the
    # check said the opposite of what the check found.
    if unhealthy:
        logger.warning("K-004 full smoke test FINISHED WITH A FAILED HEALTH PROBE (slug=%s)", slug)
        return unhealthy
    logger.info("K-004 full smoke test PASS (slug=%s)", slug)
    return None


def _ask_backend_health(target: Path, compose_file: Path, slug: str, env: dict[str, str]) -> str | None:
    """DEV-349 — ask the running stack's backend for its health from inside the stack, the way the Verifikácia does
    (``orchestrator._await_http_ready``: ``docker compose exec`` into the backend, its own port and health path). A
    Slovak sentence with what was seen when it did not answer, ``None`` when it did or there is no backend to ask."""
    import asyncio

    from backend.services import orchestrator
    from backend.services import uat_provisioner as provisioner

    services = (yaml.safe_load(compose_file.read_text(encoding="utf-8")) or {}).get("services") or {}
    backend = provisioner.identify_service_roles(services).get("backend")
    if not backend:
        logger.info("K-004 full smoke health probe SKIPPED — no backend service to ask (slug=%s)", slug)
        return None
    port = provisioner.detect_internal_port(services[backend], 8000)
    path = provisioner.resolve_be_health_path(services[backend], target)
    base = ["docker", "compose", "--project-directory", str(target), "-f", str(compose_file)]
    ready, last = asyncio.run(orchestrator._await_http_ready(base, backend, port, path=path, env=env))
    if ready:
        logger.info("K-004 full smoke health OK (slug=%s, %s:%s%s)", slug, backend, port, path)
        return None
    logger.warning("K-004 full smoke health FAILED (slug=%s, %s:%s%s): %s", slug, backend, port, path, last)
    return (
        f"Projekt sa postavil a spustil, ale backend neodpovedal na kontrolu zdravia ({path}): {last}. "
        "Treba sa na to pozrieť pred prvým nasadením."
    )


def _seed_release_smoke_test(target: Path, slug: str) -> None:
    """gate-g-hardening GAP 1 (CR-B): seed ``release_smoke_test.sh`` into the new project (mirrors the
    K-005 CI copy-pattern). The engine runs it at full-flow gate_g as the behavioural release-acceptance
    gate; a web app without it FAILs the gate ("required but missing"). Best-effort — a missing template or
    a copy error is logged as a warning, never raised (the Manažér can add the script manually). Idempotent:
    an existing project script is preserved (never clobber a hand-tuned acceptance suite)."""
    if not RELEASE_SMOKE_TEMPLATE.is_file():
        logger.warning("release_smoke_test.sh seed SKIPPED — template missing at %s", RELEASE_SMOKE_TEMPLATE)
        return

    dest = target / "release_smoke_test.sh"
    if dest.is_file():
        logger.info("release_smoke_test.sh seed SKIPPED — already exists (slug=%s)", slug)
        return

    try:
        shutil.copy2(RELEASE_SMOKE_TEMPLATE, dest)
        dest.chmod(dest.stat().st_mode | 0o111)  # ensure +x (the engine runs it via ``bash``, but keep it executable)
    except OSError as exc:
        logger.warning("release_smoke_test.sh seed failed (slug=%s): %s", slug, exc)
        return

    logger.info("release_smoke_test.sh seeded (slug=%s)", slug)


def _seed_ci_render_helper(target: Path, slug: str) -> None:
    """CR-R2-3 (#3): seed ``scripts/ci_render_dotenv.py`` into the new project (mirrors the
    ``_seed_release_smoke_test`` copy-pattern). The CI ``migrate`` job runs it to render a CI ``.env`` from
    ``.env.example`` with the ``DATABASE_URL`` scheme preserved verbatim (the ``+pg8000`` driver is what the
    online alembic migrate exercises). Best-effort — a missing template or a copy error is logged as a
    warning, never raised. Idempotent: an existing project helper is preserved (never clobber a hand-tuned
    one)."""
    if not CI_RENDER_HELPER_TEMPLATE.is_file():
        logger.warning("ci_render_dotenv.py seed SKIPPED — template missing at %s", CI_RENDER_HELPER_TEMPLATE)
        return

    scripts_dir = target / "scripts"
    scripts_dir.mkdir(parents=True, exist_ok=True)
    dest = scripts_dir / "ci_render_dotenv.py"
    if dest.is_file():
        logger.info("ci_render_dotenv.py seed SKIPPED — already exists (slug=%s)", slug)
        return

    try:
        shutil.copy2(CI_RENDER_HELPER_TEMPLATE, dest)
        dest.chmod(dest.stat().st_mode | 0o111)  # +x (CI invokes it via `python3`, but keep it executable)
    except OSError as exc:
        logger.warning("ci_render_dotenv.py seed failed (slug=%s): %s", slug, exc)
        return

    logger.info("ci_render_dotenv.py seeded (slug=%s)", slug)


def precommit_hook_text() -> str:
    """The pre-commit hook a project gets — the template with the paths of its secret check filled in (DEV-771)."""
    return (
        PRECOMMIT_HOOK_TEMPLATE.read_text(encoding="utf-8")
        .replace("{{SECRET_CHECK}}", str(SECRET_CHECK))
        .replace("{{SECRETS_WORKFLOW}}", str(SECRETS_WORKFLOW))
    )


def write_precommit_hook(target: Path, slug: str) -> tuple[str, ...]:
    """Write the pre-commit hook into ``.githooks/pre-commit`` and activate it for the workdir clone — nothing is
    committed. The hook checks every frontend of the project (DEV-161), so the same file serves a Web project and,
    after the switch to Web, refreshes the one an older project has.

    DEV-771: the hook runs the secret check first, so the check's script and the CI secret check it reads its gitleaks
    from are written with it — all three or none: a hook without them would stop every commit. Returns the paths
    written, relative to *target*; empty when a template is missing."""
    missing = [
        str(template)
        for template in (PRECOMMIT_HOOK_TEMPLATE, SECRET_CHECK_TEMPLATE, SECRETS_WORKFLOW_TEMPLATE)
        if not template.is_file()
    ]
    if missing:
        logger.warning("pre-commit hook wire-up SKIPPED — template missing: %s", ", ".join(missing))
        return ()

    hook = target / PRECOMMIT_HOOK
    hook.parent.mkdir(parents=True, exist_ok=True)
    hook.write_text(precommit_hook_text(), encoding="utf-8")
    hook.chmod(0o755)
    check = target / SECRET_CHECK
    check.write_text(SECRET_CHECK_TEMPLATE.read_text(encoding="utf-8"), encoding="utf-8")
    check.chmod(0o755)
    write_secrets_workflow(target, slug)

    # Activate for the workdir clone (core.hooksPath is per-clone; the file is committed so it travels).
    subprocess.run(
        ["git", "-C", str(target), "config", "core.hooksPath", str(PRECOMMIT_HOOK.parent)],
        capture_output=True,
        text=True,
        timeout=CICD_TIMEOUT,
        check=False,
    )
    return (str(PRECOMMIT_HOOK), str(SECRET_CHECK), str(SECRETS_WORKFLOW))


def write_secrets_workflow(target: Path, slug: str) -> bool:
    """DEV-711: render the secret check into ``.github/workflows/secrets.yml`` (``runs-on: andros-ubuntu-<slug>``) —
    nothing is committed. The file is the cockpit's, so it is written over. False when the template is missing."""
    if not SECRETS_WORKFLOW_TEMPLATE.is_file():
        logger.warning("secret check wire-up SKIPPED — template missing at %s", SECRETS_WORKFLOW_TEMPLATE)
        return False
    workflow = target / SECRETS_WORKFLOW
    workflow.parent.mkdir(parents=True, exist_ok=True)
    workflow.write_text(
        SECRETS_WORKFLOW_TEMPLATE.read_text(encoding="utf-8").replace("{{PROJECT_SLUG}}", slug), "utf-8"
    )
    return True


def write_web_workflow(target: Path, slug: str) -> bool:
    """DEV-161: render the public web's CI into ``.github/workflows/web.yml`` (``runs-on: andros-ubuntu-<slug>``) —
    nothing is committed. Never overwrites a workflow the project already has. False when nothing was written."""
    if not WEB_WORKFLOW_TEMPLATE.is_file():
        logger.warning("web CI wire-up SKIPPED — template missing at %s", WEB_WORKFLOW_TEMPLATE)
        return False
    workflow = target / WEB_WORKFLOW
    if workflow.is_file():
        logger.info("web CI SKIPPED — %s already exists (slug=%s)", WEB_WORKFLOW, slug)
        return False
    workflow.parent.mkdir(parents=True, exist_ok=True)
    workflow.write_text(WEB_WORKFLOW_TEMPLATE.read_text(encoding="utf-8").replace("{{PROJECT_SLUG}}", slug), "utf-8")
    return True


def commit_and_push(target: Path, paths: list[str], message: str, slug: str, *, scaffold: bool = False) -> str | None:
    """Commit exactly *paths* and push the checked-out branch. Returns None when both went through, else the Slovak
    sentence the Manažér reads (what is done and what is left) — a failure is reported, never raised.

    Only *paths* go into the commit (``--only``): anything else that happens to be staged stays out of it. The branch
    is read, never assumed to be ``main`` (DEV-96).

    ``scaffold=True`` commits template output the way init.sh's own first commit does — before any pre-commit check
    (``--no-verify``; the post-commit version stamp still runs): the check type-checks a frontend with its installed
    packages, and a frontend that has just been copied from the template has none yet, so it would refuse code the
    template's own tests already verified."""
    commit = ["commit", "-m", message, "--only"]
    if scaffold:
        commit.append("--no-verify")
    for args in (["add", "--", *paths], [*commit, "--", *paths]):
        result = subprocess.run(
            ["git", "-C", str(target), *args], capture_output=True, text=True, timeout=CICD_TIMEOUT, check=False
        )
        if result.returncode != 0:
            logger.warning("git %s failed (slug=%s): %s", args[0], slug, result.stderr.strip()[:300])
            return "Zmena sa v priečinku projektu nepodarila uložiť do gitu — treba ju uložiť ručne."
    branch = subprocess.run(
        ["git", "-C", str(target), "rev-parse", "--abbrev-ref", "HEAD"],
        capture_output=True,
        text=True,
        timeout=CICD_TIMEOUT,
        check=False,
    ).stdout.strip()
    if not branch or branch == "HEAD":
        return "Zmena je uložená v gite projektu, ale projekt nestojí na žiadnej vetve — na GitHub sa neodoslala."
    push = git_push.push(target, "origin", f"HEAD:refs/heads/{branch}", timeout=CICD_TIMEOUT)
    if push.returncode != 0:
        logger.warning("git push failed (slug=%s): %s", slug, push.stderr.strip()[:300])
        return "Zmena je uložená v gite projektu, ale na GitHub sa neodoslala — odošle sa s ďalším odoslaním."
    return None


def _wire_web_workflow(target: Path, slug: str) -> str | None:
    """DEV-161: the founding step of a Web project's web CI — render ``web.yml``, commit + push."""
    if not write_web_workflow(target, slug):
        return None
    return commit_and_push(
        target, [str(WEB_WORKFLOW)], "feat(ci): CI of the public web (web/) from NEX Studio Visual", slug
    )


def _wire_precommit_hook(target: Path, slug: str) -> None:
    """Install + activate the pre-commit hook in a new project (v4.0.29; the secret check DEV-771).

    Blocks locally any commit that the CI Lint stage would reject, so the AI Agent can never push
    known-red code (the root of the recurring 'CI / lint Failed' on generated projects), and — first —
    any commit that carries a secret. Writes the hook template to ``.githooks/pre-commit`` (executable)
    with the secret check's script and the CI secret check it reads from, tracks them in the repo, and
    points the workdir clone at the hook via ``git config core.hooksPath .githooks``. Best-effort: a
    missing template or a git failure is logged, never raised (mirrors :func:`_wire_cicd_workflow`).

    The commit is template output and goes in without the check it installs (``--no-verify``), as the
    scaffold's own commits do (:func:`commit_and_push`): the check runs from the agent's first commit."""
    paths = write_precommit_hook(target, slug)
    if not paths:
        return
    subprocess.run(
        ["git", "-C", str(target), "add", *paths],
        capture_output=True,
        text=True,
        timeout=CICD_TIMEOUT,
        check=False,
    )
    commit = subprocess.run(
        [
            "git",
            "-C",
            str(target),
            "commit",
            "--no-verify",
            "-m",
            "chore: pre-commit check — secrets, ruff, type-check (block known-red commits)",
        ],
        capture_output=True,
        text=True,
        timeout=CICD_TIMEOUT,
        check=False,
    )
    if commit.returncode != 0:
        logger.info("pre-commit hook commit skipped/failed (slug workdir): %s", commit.stderr.strip()[:200])


def _wire_cicd_workflow(target: Path, slug: str) -> None:
    """K-005: render the CI template (substitute ``{{PROJECT_SLUG}}`` → self-hosted ``runs-on``), seed the
    ``migrate`` job's dotenv helper, commit + push.

    CR-R2-3 (#3): the template is RENDERED, not flat-copied — its ``runs-on`` carries a ``{{PROJECT_SLUG}}``
    token that becomes ``andros-ubuntu-<slug>`` (ICC D-009: all CI on self-hosted runners). The ``migrate``
    job runs ``scripts/ci_render_dotenv.py``, so that helper is seeded + committed alongside ``ci.yml``."""
    if not CICD_TEMPLATE.is_file():
        logger.warning(
            "K-005 CI/CD wire-up SKIPPED — template missing at %s",
            CICD_TEMPLATE,
        )
        return

    workflows_dir = target / ".github" / "workflows"
    workflows_dir.mkdir(parents=True, exist_ok=True)
    ci_yml = workflows_dir / "ci.yml"

    if ci_yml.is_file():
        logger.info("K-005 CI/CD SKIPPED — ci.yml already exists (slug=%s)", slug)
        return

    # Render (not flat-copy): substitute the {{PROJECT_SLUG}} token so runs-on targets the project's
    # registered self-hosted label (andros-ubuntu-<slug>). A naive literal replace leaves GitHub's own
    # `${{ … }}` / Go-template `{{.State.…}}` expressions untouched (the token is the exact {{PROJECT_SLUG}}).
    rendered = CICD_TEMPLATE.read_text(encoding="utf-8").replace("{{PROJECT_SLUG}}", slug)
    ci_yml.write_text(rendered, encoding="utf-8")

    # Seed the migrate job's dotenv helper so the CI `migrate` step (`python3 scripts/ci_render_dotenv.py`)
    # has it in the repo. Committed below alongside ci.yml only if it actually landed (best-effort seed).
    _seed_ci_render_helper(target, slug)
    paths_to_add = [".github/workflows/ci.yml"]
    if (target / "scripts" / "ci_render_dotenv.py").is_file():
        paths_to_add.append("scripts/ci_render_dotenv.py")
    if write_secrets_workflow(target, slug):
        paths_to_add.append(str(SECRETS_WORKFLOW))

    # Commit + push
    add_result = subprocess.run(
        ["git", "-C", str(target), "add", *paths_to_add],
        capture_output=True,
        text=True,
        timeout=CICD_TIMEOUT,
        check=False,
    )
    if add_result.returncode != 0:
        logger.warning(
            "K-005 git add failed (slug=%s): %s",
            slug,
            add_result.stderr.strip(),
        )
        return

    commit_result = subprocess.run(
        ["git", "-C", str(target), "commit", "-m", "feat(ci): initial CI workflow from NEX Studio Visual template"],
        capture_output=True,
        text=True,
        timeout=CICD_TIMEOUT,
        check=False,
    )
    if commit_result.returncode != 0:
        logger.warning(
            "K-005 git commit failed (slug=%s): %s",
            slug,
            commit_result.stderr.strip(),
        )
        return

    push_result = git_push.push(target, "origin", "main", timeout=CICD_TIMEOUT)
    if push_result.returncode != 0:
        logger.warning(
            "K-005 git push failed (slug=%s): %s — CI committed locally, push deferred",
            slug,
            push_result.stderr.strip(),
        )
        return

    logger.info("K-005 CI/CD workflow committed + pushed (slug=%s)", slug)


def _provision_ci_runner(slug: str, repo_url: str | None, *, github_org: str | None = None) -> None:
    """Start the project's CI runner — paired with a Docker daemon of its own, never the server's live one (DEV-145).

    Closes the "CI pushed but no runner → every job queues forever" gap (Director 2026-07-16):
    :func:`_wire_cicd_workflow` pushes a ci.yml whose jobs ``runs-on: andros-ubuntu-<slug>``. Raises when the runner
    cannot be started; :func:`start_ci_runner` says so in the founding warnings."""
    from backend.services.template_bootstrap import _repo_from_url

    ci_runner.provision(slug, _repo_from_url(repo_url, slug, default_owner=github_org))


def start_ci_runner(slug: str, repo_url: str | None, *, github_org: str | None = None) -> str | None:
    """Start the project's runner and wait until GitHub reports it online — BEFORE ``ci.yml`` is pushed (DEV-38).

    DEV-158: the Manažér starts the runner of a project that has none the same way, from the repository tab.

    Career Asistent (09.10.2026): ``ci.yml`` went up first, GitHub queued the first run at 10:04:42Z, the runner
    listened from 10:04:47Z and the job started only at 10:09:26Z; dedo-home's first run never started and was
    cancelled after exactly 24 h. A run created while its runner is online is handed over at once.

    Never raises: the CI push after this step must happen even without a runner — a project must not be left
    without CI. What went wrong comes back as the founding warning instead."""
    try:
        _provision_ci_runner(slug, repo_url, github_org=github_org)
    except Exception as exc:  # noqa: BLE001 — the CI push after this step must still happen
        logger.warning("CI runner could not be started (slug=%s): %s", slug, exc)
        return CI_RUNNER_NOT_STARTED
    return _wait_for_ci_runner(slug, repo_url, github_org=github_org)


def _wait_for_ci_runner(
    slug: str,
    repo_url: str | None,
    *,
    github_org: str | None = None,
    wait: int = CI_RUNNER_ONLINE_WAIT,
    poll: int = CI_RUNNER_ONLINE_POLL,
) -> str | None:
    """Poll GitHub until the runner ``andros-ubuntu-<slug>`` is online — ``None`` when it is, else why not (DEV-38).

    A GitHub that cannot be asked is said at once, not polled until the deadline: retrying a refused token for two
    minutes would only delay the founding and end in the same sentence."""
    from backend.services.template_bootstrap import _repo_from_url

    repo_full = _repo_from_url(repo_url, slug, default_owner=github_org)
    deadline = time.monotonic() + wait
    while True:
        try:
            # DEV-215: every runner of the project — a job is handed to whichever is free, so each must listen.
            status = ci_runner.github_status(repo_full, slug, timeout=CI_RUNNER_STATUS_TIMEOUT)
        except Exception as exc:  # noqa: BLE001 — an unreadable status is reported, never waited on
            logger.warning("CI runner status unreadable (slug=%s): %s", slug, exc)
            return CI_RUNNER_CANNOT_ASK
        if status == "online":
            return None
        if time.monotonic() >= deadline:
            return CI_RUNNER_NEVER_ONLINE.format(wait=wait)
        time.sleep(poll)


def _commit_and_push_scaffold_finalisation(target: Path, slug: str) -> None:
    """Commit + push any residual scaffold changes the earlier steps wrote but never committed — chiefly the
    v2-shape normalisation from :func:`provision_v2_agent_charters` (rewritten root ``CLAUDE.md`` + ai-agent/
    auditor charters + removed v1 agent dirs) and the archetype-surface metadata. Without this the freshly
    created project keeps a DIRTY working tree and the remote repo still shows the v1 template shape.

    Best-effort (never raises; a git failure is logged and the project stays usable). ``git add -A`` respects
    the project ``.gitignore`` so gitignored artifacts (``.env``, ``.nex-*-state.md``, ``MEMORY.md``) are never
    staged. No-op when nothing is staged (tree already clean)."""
    add_result = subprocess.run(
        ["git", "-C", str(target), "add", "-A"],
        capture_output=True,
        text=True,
        timeout=CICD_TIMEOUT,
        check=False,
    )
    if add_result.returncode != 0:
        logger.warning("scaffold finalise git add failed (slug=%s): %s", slug, add_result.stderr.strip())
        return

    # Nothing staged → the working tree is already clean, no residual commit needed.
    diff_result = subprocess.run(
        ["git", "-C", str(target), "diff", "--cached", "--quiet"],
        capture_output=True,
        text=True,
        timeout=CICD_TIMEOUT,
        check=False,
    )
    if diff_result.returncode == 0:
        logger.info("scaffold finalise — working tree already clean, nothing to commit (slug=%s)", slug)
        return

    commit_result = subprocess.run(
        ["git", "-C", str(target), "commit", "-m", "chore(scaffold): normalise project to v2 agent shape"],
        capture_output=True,
        text=True,
        timeout=CICD_TIMEOUT,
        check=False,
    )
    if commit_result.returncode != 0:
        logger.warning("scaffold finalise git commit failed (slug=%s): %s", slug, commit_result.stderr.strip())
        return

    push_result = git_push.push(target, "origin", "main", timeout=CICD_TIMEOUT)
    if push_result.returncode != 0:
        logger.warning(
            "scaffold finalise git push failed (slug=%s): %s — committed locally, push deferred",
            slug,
            push_result.stderr.strip(),
        )
        return

    logger.info("scaffold finalise — v2-shape normalisation committed + pushed (slug=%s)", slug)


def _enable_branch_protection(repo_url: str, slug: str, *, github_org: str | None = None) -> str | None:
    """O-3: configure GitHub branch protection (require PR, no force push).

    Returns a Slovak warning when the branch was NOT protected, ``None`` when it was.
    The caller puts it in ``setup_warnings``, which the create response shows the Manažér.
    """
    from backend.services.template_bootstrap import _repo_from_url

    repo_full_name = _repo_from_url(repo_url, slug, default_owner=github_org)

    # gh CLI: PUT /repos/{owner}/{repo}/branches/main/protection
    # Minimal protection: require PR review + no force push.
    api_path = f"repos/{repo_full_name}/branches/main/protection"
    # See https://docs.github.com/en/rest/branches/branch-protection#update-branch-protection
    #
    # EVERY field here is -F, not -f, and the difference decided whether this call worked at all.
    # `gh api -f` sends a raw STRING; `-F` applies type conversion, so true/false/null and integers
    # arrive as JSON types. GitHub requires `required_status_checks` and `restrictions` to be an
    # object-or-null and the review count to be an integer — they were sent as the strings "null",
    # "null" and "1", so the PUT was rejected 422 EVERY time. The caller is best-effort and only
    # logged a warning, so the create still answered 201 while the box the Manager ticked did nothing
    # and `main` stayed open to force-push on every new repository. Reproduced against the real gh
    # binary (2.87.2 on the host, 2.96.0 in this image): both emitted the malformed body verbatim.
    args = [
        "gh",
        "api",
        "--method",
        "PUT",
        api_path,
        "-F",
        "required_status_checks=null",
        "-F",
        "enforce_admins=false",
        "-F",
        "required_pull_request_reviews[required_approving_review_count]=1",
        "-F",
        "restrictions=null",
        "-F",
        "allow_force_pushes=false",
        "-F",
        "allow_deletions=false",
    ]
    result = subprocess.run(
        args,
        capture_output=True,
        text=True,
        timeout=BRANCH_PROTECTION_TIMEOUT,
        check=False,
    )
    if result.returncode != 0:
        stderr = result.stderr.strip()
        logger.warning(
            "Branch protection setup failed (repo=%s): %s — Manažér can configure manually",
            repo_full_name,
            stderr,
        )
        # The Manažér ticked a box that promised a result. Returning None here logged the
        # failure and answered 201, so `main` stayed open to force-push and nobody knew —
        # for nex-productcatalogs on 21.08.2026 it went unnoticed until someone read the log.
        # A best-effort step is allowed to fail; it is not allowed to fail in silence.
        if "Upgrade to GitHub Pro" in stderr or "make this repository public" in stderr:
            # Not transient and not worth retrying: GitHub refuses branch protection on a
            # PRIVATE repository under the free plan. Say what the choice actually is.
            return (
                f"Ochrana hlavnej vetvy sa NEZAPLA — GitHub ju na súkromnom repozitári "
                f"v bezplatnom pláne nepovoľuje. Vetva „main“ v {repo_full_name} zostáva "
                f"otvorená prepísaniu. Buď repozitár zverejni, alebo prejdi na GitHub Pro, "
                f"alebo tú voľbu pri zakladaní nezaškrtávaj — inak sľubuje niečo, čo nenastane."
            )
        return (
            f"Ochrana hlavnej vetvy sa NEZAPLA pre {repo_full_name} — vetva „main“ zostáva "
            f"otvorená prepísaniu. Dôvod od GitHubu: {stderr or 'bez správy'}. "
            f"Nastav ju ručne v Settings → Branches."
        )
    logger.info("Branch protection enabled (repo=%s)", repo_full_name)
    return None
