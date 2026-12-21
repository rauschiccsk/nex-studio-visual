"""Jeden ťah agenta nesmie zadusiť celý kokpit (ICCINT-74).

**Čo sa stalo.** 07.09.2026 o 19:33 prestal backend odpovedať na čokoľvek — Manažér nenačítal v NEX
Studiu vôbec nič. Žiadna chyba, žiadna výnimka, posledný zápis v protokole z času tesne pred
zaseknutím. Jedinou stopou bola hromada zaseknutých kontrol zdravia vnútri kontajnera: 16 po dvadsiatich
minútach, 65 po štyridsiatich. Docker kontajner označil ako nezdravý, ale nikomu to nič nepovedalo.
Obnovilo to až reštartovanie backendu.

**Príčina.** ``_run_vizual_round`` je ``async``, ale ``vizual_sandbox.spin_up`` je obyčajná funkcia,
ktorá spúšťa ``npm install`` (strop 600 s) a dva dockerové príkazy (po 60 s). Zavolaná priamo z ``async``
funkcie beží na **hlavnej slučke**, takže celý ten čas server nestíha odbaviť ani ``/health``. Nie je to
chyba v zmysle pádu — je to normálna práca na nesprávnom vlákne.

**Prečo tu stojí strojová stráž a nie odporúčanie.** Toto sa nedá ustrážiť disciplínou: ten istý omyl
sa pri ďalšej funkcii spraví znova a prejaví sa až o mesiac ako „NEX Studio nejde“. Nižšia stráž preto
prehľadá celý backend a nájde každé miesto, kde ``async`` funkcia priamo volá niečo, čo čaká na proces.
"""

from __future__ import annotations

import ast
import asyncio
import pathlib
import time
import uuid
from types import SimpleNamespace

import pytest

from backend.core.offload import BlockingWorkTimedOut, run_blocking

#: Moduly, ktoré spúšťajú vonkajšie procesy. Práca v nich čaká na disk, sieť alebo dockerovho démona —
#: teda presne to, čo sa nesmie diať na hlavnej slučke.
#: Zoznam sa NEVYPISUJE ručne — dopĺňa ho stráž nižšie, ktorá ho porovná so skutočnosťou. Pri prvom
#: písaní bol ručný a hneď mu chýbali dva moduly.
SHELLING_MODULES = {
    "app_kit",
    "app_languages",
    "app_template",
    "back_to_priprava",
    "backend_reach",
    "build_db",
    "build_leftovers",
    "build_provenance",
    "build_sandbox",
    "ci_runner",
    "ci_runs",
    "ci_status",
    "ci_watch",
    "claude_agent",
    "cockpit_commit",
    "create_project_postscaffold",
    "database_schema",
    "dead_code",
    "delivered_tokens",
    "delivery_statement",
    "doc_ages",
    "git_push",
    "git_state",
    "host_docker_guard",
    "instance_adoption",
    "instance_data_dirs",
    "kb_git",
    "knowledge_link",
    "library_upgrades",
    "machine_disk",
    "nexshared",
    "notify",
    "ns_code",
    "orchestrator",
    "port_registry",
    "turn_survival",
    "predeploy_backup",
    "project_adoption",
    "project_ci_runner",
    "project_files",
    "reference_docs",
    "remote_instance",
    "source_language",
    "subscription_usage",
    "system_setting",
    "template_bootstrap",
    "uat_guide",
    "uat_provisioner",
    "unsaved_work",
    "verified_build",
    "vizual_sandbox",
    "web_workspace",
    "workspace_owner",
}

BACKEND = pathlib.Path(__file__).resolve().parents[1]

#: The calls that start a process and wait for it.
PROCESS_WAITS = {("subprocess", name) for name in ("run", "check_output", "call", "Popen")}

#: The calls that set work running beside the caller on the same loop — work a wait on the loop would stop.
TASK_STARTS = {"create_task", "ensure_future", "call_soon", "call_later", "call_at"}

_Key = tuple[str, str]  # (module, function)


def _module_of(path: pathlib.Path) -> str:
    """``backend/services/deploy.py`` → ``backend.services.deploy``; a package's ``__init__`` is the package."""
    parts = list(path.relative_to(BACKEND.parent).with_suffix("").parts)
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


_SOURCES: dict[str, ast.Module] = {}


def _backend_sources() -> dict[str, ast.Module]:
    """Every module of the backend outside its tests, parsed once."""
    if not _SOURCES:
        for path in sorted(BACKEND.rglob("*.py")):
            if "tests" not in path.parts:
                _SOURCES[_module_of(path)] = ast.parse(path.read_text(encoding="utf-8"))
    return _SOURCES


def _known_modules() -> set[str]:
    return set(_backend_sources()) | {"subprocess"}


def _dotted(node: ast.AST) -> str | None:
    """``a.b.c`` of a chain of names — ``None`` when the chain starts with anything else (a call, a subscript)."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    parts.append(node.id)
    return ".".join(reversed(parts))


def _imports(tree: ast.Module, module: str, modules: set[str]) -> dict[str, set[tuple[str, ...]]]:
    """What each name of a file stands for, whatever it was imported as: ``("module", M)``, or ``("function", M, f)``
    for a function imported by name. Imports anywhere in the file count — the backend imports inside a function to
    avoid a cycle (``deploy.deploy`` imports ``deployable_commit`` in its body).

    DEV-833: the guard knew a module only by its own name. ``from backend.services import orchestrator as
    orchestrator_service`` (``main.py``) and ``from backend.services.orchestrator import deployable_commit``
    (``deploy.py``) hid three calls that wait for git from it."""
    package = module if _is_package(module) else module.rpartition(".")[0]
    names: dict[str, set[tuple[str, ...]]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                target = alias.name if alias.asname else alias.name.partition(".")[0]
                if target in modules:
                    names.setdefault(alias.asname or target, set()).add(("module", target))
        elif isinstance(node, ast.ImportFrom):
            source = node.module or ""
            if node.level:  # ``from .orchestrator import x`` — relative to the file's own package
                base = package
                for _ in range(node.level - 1):
                    base = base.rpartition(".")[0]
                source = f"{base}.{source}" if source else base
            for alias in node.names:
                local = alias.asname or alias.name
                if f"{source}.{alias.name}" in modules:
                    names.setdefault(local, set()).add(("module", f"{source}.{alias.name}"))
                else:
                    names.setdefault(local, set()).add(("function", source, alias.name))
    return names


def _is_package(module: str) -> bool:
    return (BACKEND.parent / module.replace(".", "/") / "__init__.py").exists()


def _targets(call: ast.Call, module: str, names: dict, modules: set[str]) -> tuple[set[_Key], set[_Key]]:
    """The functions a call reaches — ``(resolved, neighbours)``. Resolved: a function of a module the file imported,
    under any name, or a function imported by name. A neighbour: a bare name the file did not import, or
    ``self.x()`` / ``obj.x()`` — taken as the module's own function of that name."""
    func = call.func
    if isinstance(func, ast.Name):
        bound = {(b[1], b[2]) for b in names.get(func.id, ()) if b[0] == "function"}
        return (bound, set()) if bound else (set(), {(module, func.id)})
    if not isinstance(func, ast.Attribute):
        return set(), set()
    owner = _dotted(func.value)
    if owner is not None:
        head, _, rest = owner.partition(".")
        owners = {f"{b[1]}.{rest}" if rest else b[1] for b in names.get(head, ()) if b[0] == "module"}
        hits = {(m, func.attr) for m in owners | {owner} if m in modules}
        if hits:
            return hits, set()
    return set(), {(module, func.attr)}


def _spread(
    sources: dict[str, ast.Module],
    modules: set[str],
    seed,
    *,
    known: frozenset[_Key] = frozenset(),
    through_neighbours: bool = True,
) -> dict[_Key, bool]:
    """Each function of ``sources`` → whether it does what ``seed(call, module, names)`` asks for, itself or through
    a function it calls (another module's under any name, or one of ``known``), spread until nothing changes. The
    value says whether the function is synchronous."""
    functions: dict[_Key, list] = {}
    for module, tree in sources.items():
        names = _imports(tree, module, modules)
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            entry = functions.setdefault((module, node.name), [False, set(), False])
            entry[0] = entry[0] or isinstance(node, ast.FunctionDef)  # two functions of one name: a sync one counts
            for call in ast.walk(node):
                if not isinstance(call, ast.Call):
                    continue
                resolved, neighbours = _targets(call, module, names, modules)
                entry[1] |= resolved | (neighbours if through_neighbours else set())
                entry[2] = entry[2] or seed(call, module, names, modules)
    changed = True
    while changed:
        changed = False
        for entry in functions.values():
            if not entry[2] and any(c in known or functions.get(c, (0, 0, False))[2] for c in entry[1]):
                entry[2] = changed = True
    return {key: is_sync for key, (is_sync, _calls, hit) in functions.items() if hit}


def _starts_a_process(call: ast.Call, module: str, names: dict, modules: set[str]) -> bool:
    return bool(_targets(call, module, names, modules)[0] & PROCESS_WAITS)


def _starts_a_task(call: ast.Call, *_context) -> bool:
    func = call.func
    return (func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)) in TASK_STARTS


def _shelling_sources() -> dict[str, ast.Module]:
    sources = _backend_sources()
    return {
        f"backend.services.{m}": sources[f"backend.services.{m}"]
        for m in SHELLING_MODULES
        if f"backend.services.{m}" in sources
    }


_WAITING: set[_Key] = set()
_STARTERS: set[_Key] = set()


def _waiting() -> set[_Key]:
    """The synchronous functions of the modules that start processes which wait for one — themselves, through a
    neighbour, or through another such module's function under whatever name it was imported (DEV-158, DEV-833)."""
    if not _WAITING:
        found = _spread(_shelling_sources(), _known_modules(), _starts_a_process)
        _WAITING.update(key for key, is_sync in found.items() if is_sync)
    return _WAITING


def _task_starters() -> set[_Key]:
    """Every function of the backend that sets a task running on the loop — itself or through what it calls."""
    if not _STARTERS:
        _STARTERS.update(_spread(_backend_sources(), _known_modules(), _starts_a_task))
    return _STARTERS


def _sync_functions_that_wait(module: str) -> set[str]:
    """Synchrónne funkcie modulu, ktoré spúšťajú proces — samy, cez suseda v tom istom module, alebo cez funkciu
    iného modulu zo zoznamu (``ci_runner.state()``).

    DEV-158: susedia sa najprv hľadali len v tom istom module. ``project_ci_runner.overview`` čaká na Docker cez
    ``ci_runner.state`` — keď som ho naschvál zavolal priamo z ``async`` dverí, stráž ostala zelená."""
    return {name for owner, name in _waiting() if owner == f"backend.services.{module}"}


def _calls_on_the_loop(node: ast.AST):
    """The calls the ``async`` function makes itself. A nested ``def`` or ``lambda`` runs where it is handed —
    ``asyncio.to_thread(_provision)`` in ``deploy._default_deploy_runner`` — so its body is not on the loop (DEV-158:
    following waits across modules showed that function's ``_provision`` as an offender it is not)."""
    stack = list(ast.iter_child_nodes(node))
    while stack:
        current = stack.pop()
        if isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            continue
        if isinstance(current, ast.Call):
            yield current
        stack.extend(ast.iter_child_nodes(current))


def _lifespans(tree: ast.Module) -> set[str]:
    """The functions the file hands to ``FastAPI(lifespan=…)`` — what the application runs at its start."""
    return {
        keyword.value.id
        for call in ast.walk(tree)
        if isinstance(call, ast.Call) and (_dotted(call.func) or "").rpartition(".")[2] == "FastAPI"
        for keyword in call.keywords
        if keyword.arg == "lifespan" and isinstance(keyword.value, ast.Name)
    }


def _before_serving(lifespan: ast.AsyncFunctionDef, module: str, names: dict, modules: set[str], starters) -> set[int]:
    """DEV-833 — the calls of the application's start that wait for nobody: those of the statements before the first
    one that sets work beside it on the loop — a task (itself or through a function that starts one, like
    ``_go_on_after_update``) or the ``yield`` after which the server serves. Until then uvicorn has opened no socket
    and nothing else runs on the loop, so a wait there delays only the start itself (``main.py``: the readiness of
    the build sandbox, the builds a restart cut off). Moved after the first task, the same call is an offender."""
    calls: set[int] = set()
    for statement in lifespan.body:
        inside = list(_calls_on_the_loop(ast.Module(body=[statement], type_ignores=[])))
        yields = any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in ast.walk(statement))
        starts = any(
            _starts_a_task(call)
            or any(target in starters for group in _targets(call, module, names, modules) for target in group)
            for call in inside
        )
        if yields or starts:
            break
        calls |= {id(call) for call in inside}
    return calls


def _offenders_in(tree: ast.Module, module: str, *, waiting: set[_Key], starters: set[_Key]) -> list[str]:
    """The calls of ``async`` functions of one file that wait for a process on the loop. Only calls into another
    module are judged — whatever name the module or the function was imported under (DEV-833); the module's own
    bare calls are ICCINT-82's."""
    modules = _known_modules() | {module}
    names = _imports(tree, module, modules)
    lifespans = _lifespans(tree)
    found: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.AsyncFunctionDef):
            continue
        starting = _before_serving(node, module, names, modules, starters) if node.name in lifespans else set()
        for call in _calls_on_the_loop(node):
            if id(call) in starting:
                continue
            resolved, _neighbours = _targets(call, module, names, modules)
            for owner, name in sorted(resolved & waiting):
                spelled = ast.unparse(call.func)
                found.append(f"{module}:{call.lineno} — async {node.name}() calls {spelled}() ({owner}.{name})")
    return found


def _offenders() -> list[str]:
    waiting, starters = _waiting(), _task_starters()
    found: list[str] = []
    for module, tree in _backend_sources().items():
        found += _offenders_in(tree, module, waiting=waiting, starters=starters)
    return sorted(set(found))


def test_no_async_function_waits_for_a_process_on_the_main_loop() -> None:
    """⚠️ Jadro ICCINT-74 — a jediná stráž, ktorá tomu vie zabrániť do budúcna.

    Keď táto stráž spadne, nie je to „upratovanie kódu“: znamená to, že niekto pridal volanie, ktoré
    dokáže na minúty zhasnúť celý kokpit. Riešenie je vždy to isté — poslať tú prácu cez
    :func:`backend.core.offload.run_blocking` do vlákna a dať jej strop.

    **Čo táto stráž ZATIAĽ nekryje, a treba to vedieť.** Pozerá sa na volania NAPRIEČ modulmi
    (``vizual_sandbox.spin_up`` a spol.) — teda tam, kde býva dlhá práca. Nepozerá sa na volania
    v rámci orchestrátora samotného: tie sú písané holým menom (``_repo_head(...)``) a je ich 46.
    Sú to gitové príkazy so stropmi 15 s, pri odosielaní vydania 60 s — čiže tá istá choroba,
    ale rádovo kratšia. Vlastný tiket **ICCINT-82** s presnými číslami; nemieša sa sem zámerne,
    lebo 46 zmien v najcitlivejšom súbore engine-u by sa nedalo poriadne overiť spolu s touto opravou.
    """
    offenders = _offenders()
    assert offenders == [], (
        "práca, ktorá čaká na proces, patrí do vlákna (run_blocking), nie na hlavnú slučku:\n  "
        + "\n  ".join(offenders)
    )


def test_the_scan_actually_finds_such_a_call() -> None:
    """⚠️ Stráž nad strážou: prehľadávanie, ktoré nikdy nič nenájde, je zelené aj v horiacom dome.

    Overuje, že rozpoznávanie funguje na tej funkcii, ktorá 07.09.2026 kokpit reálne položila.
    """
    assert "spin_up" in _sync_functions_that_wait("vizual_sandbox"), (
        "prehľadávanie nerozpozná ani tú funkciu, ktorá kokpit reálne položila"
    )


def test_the_scan_follows_a_wait_into_another_module() -> None:
    """DEV-158: ``project_ci_runner.overview`` asks Docker through ``ci_runner.state`` — a wait one module away. Called
    straight from the ``async`` route on purpose, the scan stayed green while it looked only inside one module."""
    assert {"overview", "run_start"} <= _sync_functions_that_wait("project_ci_runner")


def test_the_scan_looks_everywhere_a_process_is_started() -> None:
    """⚠️ Pri prvom písaní mala táto stráž presne tú dieru, ktorú stráži.

    Zoznam modulov bol vypísaný ručne. Keď som ho pri skúške naschvál oslepil — vyhodil
    ``vizual_sandbox``, teda ten jediný modul, cez ktorý kokpit spadol — stráž zostala **zelená**.
    Ručný zoznam je stráž, ktorá si sama vyberá, kam sa pozrie.

    Preto sa zoznam porovnáva so skutočnosťou: každý modul služby, ktorý spúšťa proces, v ňom musí byť.
    Nový modul tak nemôže vzniknúť mimo dohľadu — buď sa doplní, alebo je táto stráž červená.
    """
    spusta_proces = {
        path.stem for path in (BACKEND / "services").glob("*.py") if "subprocess." in path.read_text(encoding="utf-8")
    }
    chyba = spusta_proces - SHELLING_MODULES
    assert chyba == set(), "tieto moduly spúšťajú proces, ale prehľadávanie sa do nich vôbec nepozerá: " + ", ".join(
        sorted(chyba)
    )


# ─── Under another name, and the start of the application (DEV-833) ────────────
#
# The guard knew a module only by its own name: ``from backend.services import orchestrator as orchestrator_service``
# (``main.py``) and ``from backend.services.orchestrator import deployable_commit`` (``deploy.py``) hid three calls that
# wait for git. Two of them run at the start, before the server serves anyone; the third ran in every deploy.

PROBE = "backend.services.dev833_probe"


def _probe(source: str, module: str = PROBE) -> list[str]:
    """The offenders the guard finds in ``source`` as if it were the backend's module ``module``."""
    tree = ast.parse(source)
    modules = _known_modules() | {module}
    own_starters = _spread({module: tree}, modules, _starts_a_task, known=frozenset(_task_starters()))
    return _offenders_in(tree, module, waiting=_waiting(), starters=_task_starters() | set(own_starters))


def _line_of(source: str, text: str) -> int:
    (line,) = [n for n, row in enumerate(source.splitlines(), start=1) if text in row]
    return line


@pytest.mark.parametrize(
    ("imported", "called"),
    [
        ("from backend.services import vizual_sandbox", "vizual_sandbox.spin_up"),
        ("from backend.services import vizual_sandbox as sandbox", "sandbox.spin_up"),
        ("import backend.services.vizual_sandbox as sandbox", "sandbox.spin_up"),
        ("import backend.services.vizual_sandbox", "backend.services.vizual_sandbox.spin_up"),
        ("from backend.services.vizual_sandbox import spin_up", "spin_up"),
        ("from backend.services.vizual_sandbox import spin_up as bring_up", "bring_up"),
        ("from .vizual_sandbox import spin_up", "spin_up"),
        ("from . import vizual_sandbox as sandbox", "sandbox.spin_up"),
    ],
)
def test_the_scan_knows_a_module_and_its_function_under_any_name(imported: str, called: str) -> None:
    """The function that put the cockpit down on 07.09.2026, called from an ``async`` function however it was
    imported, at the top of the file or inside the function."""
    for source in (
        f'{imported}\n\n\nasync def route():\n    {called}("slug")\n',
        f'async def route():\n    {imported}\n\n    {called}("slug")\n',
    ):
        assert _probe(source) == [
            f"{PROBE}:{_line_of(source, called + '(')} — async route() calls {called}() "
            "(backend.services.vizual_sandbox.spin_up)"
        ]


@pytest.mark.parametrize(
    ("module", "source"),
    [
        ("backend.services.vizual_sandbox", 'async def route():\n    spin_up("slug")\n'),
        (
            "backend.services.vizual_sandbox",
            'class Preview:\n    async def route(self):\n        self.spin_up("slug")\n',
        ),
        (
            PROBE,
            "from backend.core.offload import run_blocking\n"
            "from backend.services import vizual_sandbox as sandbox\n\n\n"
            'async def route():\n    await run_blocking(sandbox.spin_up, "slug", cap=900)\n',
        ),
    ],
)
def test_the_scan_judges_only_calls_into_another_module_on_the_loop(module: str, source: str) -> None:
    """The module's own waiting function called by its bare name or on ``self`` is ICCINT-82's question, not this
    guard's; a function handed to a thread does not run on the loop."""
    assert _probe(source, module=module) == []


@pytest.mark.parametrize(
    "source",
    [
        "from backend.services.orchestrator import deployable_commit as anchor\n\n\n"
        "def look(db, version_id):\n    return anchor(db, version_id)\n",
        "from backend.services import orchestrator as engine\n\n\n"
        "def look(db, version_id):\n    return engine.deployable_commit(db, version_id)\n",
        'import subprocess as sp\n\n\ndef look():\n    return sp.run(["git", "status"], timeout=15)\n',
        'from subprocess import run\n\n\ndef look():\n    return run(["git", "status"], timeout=15)\n',
    ],
)
def test_a_wait_spreads_through_whatever_name_it_was_imported_under(source: str) -> None:
    """A synchronous function waits when it calls what waits — another module's function or ``subprocess`` under any
    name (DEV-158 followed a wait one module away only by the module's own name)."""
    found = _spread(
        {PROBE: ast.parse(source)}, _known_modules() | {PROBE}, _starts_a_process, known=frozenset(_waiting())
    )
    assert found == {(PROBE, "look"): True}


def test_the_deploy_asks_for_its_commit_off_the_loop() -> None:
    """DEV-833 — the deploy asked git whether the version's commit is in the repository right on the main loop; when
    git hung, the cockpit would answer nobody for up to 15 s."""
    assert "deployable_commit" in _sync_functions_that_wait("orchestrator")
    assert not [offender for offender in _offenders() if offender.startswith("backend.services.deploy:")]


@pytest.mark.asyncio
async def test_the_loop_answers_while_the_deploy_asks_git_for_its_commit(monkeypatch: pytest.MonkeyPatch) -> None:
    """DEV-833 — measured, not believed: both git questions of the deploy wait in a thread. The scan above stops at the
    deploy's call; whether the function it calls keeps the promise of its name only a run shows."""
    from backend.services import orchestrator

    version = SimpleNamespace(version_number="1.0.0", status="done")
    db = SimpleNamespace(get=lambda _model, _id: version)

    def slow(answer):
        def git(*_args):
            time.sleep(0.5)
            return answer

        return git

    monkeypatch.setattr(orchestrator, "_project_slug_for_version", lambda _db, _id: "probe")
    monkeypatch.setattr(orchestrator, "_commit_on_record", lambda _db, _version, tag: (tag() or "abc", "commit"))
    monkeypatch.setattr(orchestrator, "_tag_commit", slow("def"))
    monkeypatch.setattr(orchestrator, "_commit_in_repo", slow(True))
    gaps: list[float] = []

    async def ticking() -> None:
        last = time.monotonic()
        while True:
            await asyncio.sleep(0.01)
            now = time.monotonic()
            gaps.append(now - last)
            last = now

    ticker = asyncio.create_task(ticking())
    await asyncio.sleep(0.05)  # the ticker runs before the first question — and ticks once more after the last one
    try:
        found = await orchestrator.deployable_commit_off_the_loop(db, uuid.uuid4())
        await asyncio.sleep(0.05)
    finally:
        ticker.cancel()
    assert found == ("def", "commit")
    assert len(gaps) >= 20 and max(gaps) < 0.25, f"the loop stood still for {max(gaps):.2f} s while git was asked"


_LIFESPAN = """import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI

from backend.services import turn_survival as survival
from backend.services import vizual_sandbox as sandbox


def _go_on():
    return [asyncio.create_task(asyncio.sleep(0))]


@asynccontextmanager
async def lifespan(app):
{body}


app = FastAPI({lifespan})
"""

_WAIT = 'sandbox.spin_up("slug")'


@pytest.mark.parametrize(
    ("body", "lifespan"),
    [
        (f"    {_WAIT}\n    task = asyncio.create_task(asyncio.sleep(0))\n    yield", "lifespan=lifespan"),
        (f"    if app:\n        {_WAIT}\n    tasks = _go_on()\n    yield", "lifespan=lifespan"),
    ],
)
def test_the_start_before_the_first_task_waits_for_nobody(body: str, lifespan: str) -> None:
    """Until the lifespan sets the first task running or yields, uvicorn has opened no socket and nothing else runs on
    the loop — a wait there delays only the start (``main.py``: the build sandbox's readiness, the builds a restart cut
    off)."""
    assert _probe(_LIFESPAN.format(body=body, lifespan=lifespan), module="backend.dev833_main") == []


@pytest.mark.parametrize(
    ("body", "lifespan"),
    [
        (f"    task = asyncio.create_task(asyncio.sleep(0))\n    {_WAIT}\n    yield", "lifespan=lifespan"),
        (
            f"    loop = asyncio.get_running_loop()\n    loop.call_later(1, print)\n    {_WAIT}\n    yield",
            "lifespan=lifespan",
        ),
        (f"    tasks = _go_on()\n    {_WAIT}\n    yield", "lifespan=lifespan"),
        (f"    tasks = survival.start([], [])\n    {_WAIT}\n    yield", "lifespan=lifespan"),
        (
            f"    for _ in range(2):\n        {_WAIT}\n        asyncio.create_task(asyncio.sleep(0))\n    yield",
            "lifespan=lifespan",
        ),
        (f"    try:\n        yield\n    finally:\n        {_WAIT}", "lifespan=lifespan"),
        (f"    {_WAIT}\n    task = asyncio.create_task(asyncio.sleep(0))\n    yield", ""),
    ],
)
def test_a_wait_after_the_first_task_or_outside_the_start_is_an_offender(body: str, lifespan: str) -> None:
    """The same wait once a task runs beside it — started here, through a function of this module or another one, or
    in an earlier round of the same loop —, after the server began to serve, or in a function the application does not
    run at its start."""
    source = _LIFESPAN.format(body=body, lifespan=lifespan)
    assert _probe(source, module="backend.dev833_main") == [
        f"backend.dev833_main:{_line_of(source, _WAIT)} — async lifespan() calls sandbox.spin_up() "
        "(backend.services.vizual_sandbox.spin_up)"
    ]


@pytest.mark.asyncio
async def test_the_main_loop_keeps_answering_while_the_work_waits() -> None:
    """Meranie, nie viera: kým práca vo vlákne čaká, hlavná slučka stíha ďalšie kolá.

    Práve toto v ten večer neplatilo — server nestihol odbaviť ani vlastnú kontrolu zdravia.
    """
    ticks = 0

    async def tikanie() -> None:
        nonlocal ticks
        while True:
            ticks += 1
            await asyncio.sleep(0.01)

    tikac = asyncio.create_task(tikanie())
    try:
        await run_blocking(time.sleep, 0.3, cap=5)
    finally:
        tikac.cancel()
    assert ticks >= 5, f"slučka počas čakania takmer nebežala (kôl: {ticks})"


@pytest.mark.asyncio
async def test_work_that_never_ends_gives_the_loop_back() -> None:
    """Strop existuje preto, aby ťah nečakal donekonečna a v kokpite naveky nesvietilo „pracuje sa“.

    Vlákno sa zabiť nedá a beží ďalej — podstatné je, že volajúci sa dozvie, že sa nedočkal, a vie
    stav usadiť a povedať to Manažérovi.
    """
    with pytest.raises(BlockingWorkTimedOut):
        await run_blocking(time.sleep, 5, cap=0.05)


# ─── Čakanie na sieť a stropy (ICCINT-82) ─────────────────────────────────────
#
# Pokračovanie ICCINT-74 na gitové príkazy v samotnom orchestrátore. Zmerané 08.09.2026, čo tie príkazy
# reálne stoja na najväčšom repozitári (nex-productcatalogs, päť meraní):
#
#   rev-parse HEAD        2,0 – 4,5 ms
#   status --porcelain    8,4 – 15,2 ms
#   rev-list --count     16,7 – 24,0 ms
#   show --name-only      2,6 – 6,4 ms
#
# Milisekundy, nie minúty — a každý z nich má strop 15 s. Sú to teda čakania miestne a ohraničené.
# JEDINÉ, ktoré siaha za hranicu tohto stroja, je odosielanie vydania do vzdialeného repozitára
# (strop 60 s). Práve to je ten druh čakania, ktorý kokpit vie zhasnúť — pokazená sieť a server minútu
# neodbaví nikoho — a preto ide do vlákna.


def test_nothing_that_waits_for_another_machine_runs_on_the_main_loop() -> None:
    """⚠️ Sieť je iná trieda čakania než disk.

    Miestny gitový príkaz beží milisekundy a má strop 15 s. Odosielanie do vzdialeného repozitára závisí
    od cudzieho stroja: keď je sieť pokazená, čaká sa až do stropu 60 s — a to je presne tá minúta, počas
    ktorej server neodbaví nikoho, vrátane vlastnej kontroly zdravia.
    """
    import inspect

    from backend.services import orchestrator

    src = inspect.getsource(orchestrator)
    bare = [
        line.strip()
        for line in src.splitlines()
        if "_push_release_artifacts(" in line and "def " not in line and "run_blocking" not in line
    ]
    assert bare == [], "odosielanie vydania beží na hlavnej slučke:\n  " + "\n  ".join(bare)


def test_every_process_we_start_has_a_cap() -> None:
    """⚠️ Strop je to jediné, čo delí „pomalé“ od „naveky“.

    Našlo to jedno konkrétne miesto: pauza medzi pokusmi o kontrolu zdravia pri zakladaní projektu bola
    napísaná ako ``subprocess.run(["sleep", "5"])`` — jediné volanie procesu v celom backende bez stropu.
    Rozbehnúť kvôli päťsekundovej pauze cudzí program je aj tak zbytočné.
    """
    bez_stropu: list[str] = []
    for path in sorted(BACKEND.rglob("*.py")):
        if "tests" in path.parts:
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError:  # pragma: no cover
            continue
        for call in ast.walk(tree):
            if not isinstance(call, ast.Call):
                continue
            func = call.func
            full = (
                f"{func.value.id}.{func.attr}"
                if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name)
                else None
            )
            if full in {"subprocess.run", "subprocess.check_output", "subprocess.call"} and not any(
                kw.arg == "timeout" for kw in call.keywords
            ):
                bez_stropu.append(f"{path.relative_to(BACKEND.parent)}:{call.lineno}")
    assert bez_stropu == [], "spustený proces bez stropu môže čakať naveky:\n  " + "\n  ".join(bez_stropu)
