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
import re
import time
import uuid
from types import SimpleNamespace

import pytest

from backend.core.offload import BlockingWorkTimedOut, run_blocking

BACKEND = pathlib.Path(__file__).resolve().parents[1]

#: The calls that start a process and wait for it.
PROCESS_WAITS = {("subprocess", name) for name in ("run", "check_output", "call", "Popen")}

#: ICCINT-82 (08.09.2026) — git subcommands that only read the local repository. Measured then on the largest
#: repository: milliseconds (rev-parse 2–5 ms, status 8–15 ms); each capped at 15 s, and most run with the database
#: session in hand, which does not belong in another thread. Such a read may stay on the loop; nothing that writes
#: (commit, tag, add) or reaches another machine (push, fetch, clone, ls-remote) is one.
LOCAL_GIT_READS = {
    "rev-parse",
    "rev-list",
    "cat-file",
    "diff",
    "merge-base",
    "status",
    "show",
    "log",
    "ls-files",
    "ls-tree",
}

#: ICCINT-82 — the longest cap of a local git read that may stay on the loop, in seconds.
LOCAL_GIT_READ_CAP = 15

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


def _references(call: ast.Call, module: str, names: dict, modules: set[str]) -> tuple[set[_Key], set[_Key]]:
    """The functions a call hands over without calling them — ``older_open(db, version, deployable_commit)`` —
    ``(resolved, neighbours)`` as :func:`_targets` reads a callee."""
    resolved: set[_Key] = set()
    neighbours: set[_Key] = set()
    for argument in [*call.args, *(keyword.value for keyword in call.keywords)]:
        if isinstance(argument, ast.Starred):
            argument = argument.value
        if isinstance(argument, (ast.Name, ast.Attribute)):
            found, near = _targets(ast.Call(func=argument, args=[], keywords=[]), module, names, modules)
            resolved |= found
            neighbours |= near
    return resolved, neighbours


def _spread(
    sources: dict[str, ast.Module],
    modules: set[str],
    seed,
    *,
    known: frozenset[_Key] = frozenset(),
    through_async: bool = True,
) -> dict[_Key, bool]:
    """Each function of ``sources`` → whether it does what ``seed(call, module, names, modules)`` asks for, itself or
    through a function it calls (another module's under any name, or one of ``known``), spread until nothing changes.
    The value says whether the function is synchronous.

    DEV-834: a wait spreads only through a synchronous callee (``through_async=False``) — calling an ``async``
    function from synchronous code only makes a coroutine; a task started inside one does run, so task starters
    spread through any. A function handed to a synchronous function of the backend counts as called by the one that
    hands it (``version_tickets.older_open(db, version, deployable_commit)``): the receiver calls it, on the loop."""
    functions: dict[_Key, list] = {}
    handed: dict[_Key, list[tuple[set[_Key], set[_Key]]]] = {}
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
                entry[1] |= resolved | neighbours
                entry[2] = entry[2] or seed(call, module, names, modules)
                given, given_near = _references(call, module, names, modules)
                if given or given_near:
                    handed.setdefault((module, node.name), []).append((resolved | neighbours, given | given_near))
    for key, handovers in handed.items():  # the receiver must be a synchronous function of the backend
        for receivers, given in handovers:
            if any(functions.get(r, (False,))[0] or r in known for r in receivers):
                functions[key][1] |= given

    def does(callee: _Key) -> bool:
        if callee in known:
            return True
        entry = functions.get(callee)
        return bool(entry and entry[2] and (through_async or entry[0]))

    changed = True
    while changed:
        changed = False
        for entry in functions.values():
            if not entry[2] and any(does(c) for c in entry[1]):
                entry[2] = changed = True
    return {key: is_sync for key, (is_sync, _calls, hit) in functions.items() if hit}


def _runs_a_process(call: ast.Call, module: str, names: dict, modules: set[str]) -> bool:
    """The call starts a process and waits for it — ``subprocess.run`` and kin, under any name."""
    return bool(_targets(call, module, names, modules)[0] & PROCESS_WAITS)


def _short_local_git_read(call: ast.Call) -> bool:
    """ICCINT-82 — the process is a git read of the local repository with a cap of at most 15 s, read off the call
    itself: a literal argument list that starts with ``git`` (``-C <path>`` may follow), a subcommand of
    :data:`LOCAL_GIT_READS` and a literal ``timeout``. Whatever the call does not show — an argument list built
    elsewhere, a cap held in a name — is no such read."""
    argv = call.args[0] if call.args else next((k.value for k in call.keywords if k.arg == "args"), None)
    if not isinstance(argv, (ast.List, ast.Tuple)):
        return False
    words = argv.elts
    if not words or not (isinstance(words[0], ast.Constant) and words[0].value == "git"):
        return False
    rest = words[1:]
    if rest and isinstance(rest[0], ast.Constant) and rest[0].value == "-C":
        rest = rest[2:]
    if not (rest and isinstance(rest[0], ast.Constant) and rest[0].value in LOCAL_GIT_READS):
        return False
    cap = next((k.value for k in call.keywords if k.arg == "timeout"), None)
    return (
        isinstance(cap, ast.Constant)
        and isinstance(cap.value, (int, float))
        and not isinstance(cap.value, bool)
        and 0 < cap.value <= LOCAL_GIT_READ_CAP
    )


def _starts_a_process(call: ast.Call, module: str, names: dict, modules: set[str]) -> bool:
    """A process the loop must not wait for — any, but a short local git read (ICCINT-82)."""
    return _runs_a_process(call, module, names, modules) and not _short_local_git_read(call)


def _starts_a_task(call: ast.Call, *_context) -> bool:
    func = call.func
    return (func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)) in TASK_STARTS


_WAITING: set[_Key] = set()
_STARTERS: set[_Key] = set()


def _waiting() -> set[_Key]:
    """The synchronous functions of the backend that wait for a process — themselves, through a neighbour, or through
    another module's synchronous function under whatever name it was imported (DEV-158, DEV-833). DEV-834: every
    module, not only those that start processes themselves — ``action_labels`` waited through ``pipeline._board``."""
    if not _WAITING:
        found = _spread(_backend_sources(), _known_modules(), _starts_a_process, through_async=False)
        _WAITING.update(key for key, is_sync in found.items() if is_sync)
    return _WAITING


def _task_starters() -> set[_Key]:
    """Every function of the backend that sets a task running on the loop — itself or through what it calls."""
    if not _STARTERS:
        _STARTERS.update(_spread(_backend_sources(), _known_modules(), _starts_a_task))
    return _STARTERS


_SYNC: set[_Key] = set()


def _sync_functions(sources: dict[str, ast.Module] | None = None) -> set[_Key]:
    """The synchronous functions of the backend (or of ``sources``) — those that run what they are handed right where
    they are called."""
    if sources is not None:
        return _defined(sources, ast.FunctionDef)
    if not _SYNC:
        _SYNC.update(_defined(_backend_sources(), ast.FunctionDef))
    return _SYNC


def _defined(sources: dict[str, ast.Module], kind: type) -> set[_Key]:
    return {
        (module, node.name) for module, tree in sources.items() for node in ast.walk(tree) if isinstance(node, kind)
    }


def _sync_functions_that_wait(module: str) -> set[str]:
    """Synchrónne funkcie modulu, ktoré spúšťajú proces — samy, cez suseda v tom istom module, alebo cez synchrónnu
    funkciu ktoréhokoľvek modulu backendu (``ci_runner.state()``).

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


def _offenders_in(
    tree: ast.Module, module: str, *, waiting: set[_Key], starters: set[_Key], sync: set[_Key] | None = None
) -> list[str]:
    """The calls of ``async`` functions of one file that wait for a process on the loop. Only calls into another
    module are judged — whatever name the module or the function was imported under (DEV-833). The module's own bare
    calls are not judged yet: they were left for ICCINT-82's git reads, which :func:`_short_local_git_read` now admits
    by rule — DEV-834 counted 16 such calls on the loop that are no short git read. DEV-834: a waiting function of
    another module handed to a synchronous function of the backend is called there, on the loop —
    ``version_tickets.older_open(db, version, deployable_commit)``."""
    sync = _sync_functions() | _sync_functions({module: tree}) if sync is None else sync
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
            resolved, neighbours = _targets(call, module, names, modules)
            for owner, name in sorted(resolved & waiting):
                spelled = ast.unparse(call.func)
                found.append(f"{module}:{call.lineno} — async {node.name}() calls {spelled}() ({owner}.{name})")
            if (resolved | neighbours) & sync:
                given, _given_near = _references(call, module, names, modules)
                for owner, name in sorted(given & waiting):
                    spelled = ast.unparse(call.func)
                    found.append(
                        f"{module}:{call.lineno} — async {node.name}() hands {owner}.{name} to {spelled}(), "
                        "which calls it on the loop"
                    )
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


def test_the_scan_sees_every_process_the_backend_starts() -> None:
    """⚠️ Pri prvom písaní mala táto stráž presne tú dieru, ktorú stráži: ručný zoznam modulov, do ktorých sa pozrie.
    Keď som z neho naschvál vyhodil ``vizual_sandbox`` — ten jediný modul, cez ktorý kokpit spadol —, stráž zostala
    zelená.

    DEV-834: zoznam nie je — prehľadávanie číta celý backend. Táto skúška preto porovná dva nezávislé pohľady: každý
    súbor, ktorého text spúšťa proces (``subprocess.run(`` a spol.), musí mať funkciu, v ktorej prehľadávanie stromu
    kódu spustenie procesu rozozná. Volanie, ktoré rozbor nevidí (mimo funkcie, pod menom, ktoré nepozná), ju
    zafarbí načerveno."""
    text_starts = {
        module
        for module, path in ((_module_of(p), p) for p in BACKEND.rglob("*.py") if "tests" not in p.parts)
        if re.search(r"\bsubprocess\.(run|check_output|call|Popen)\(", path.read_text(encoding="utf-8"))
    }
    seen = {module for module, tree in _backend_sources().items() if _a_function_runs_a_process(module, tree)}
    assert text_starts, "the text search found no process at all — it searches the wrong place"
    assert text_starts - seen == set(), "these files start a process the scan does not see: " + ", ".join(
        sorted(text_starts - seen)
    )


def _a_function_runs_a_process(module: str, tree: ast.Module) -> bool:
    """A function of the module starts a process itself — as the AST seed of the scan reads it."""
    names = _imports(tree, module, _known_modules())
    return any(
        isinstance(call, ast.Call) and _runs_a_process(call, module, names, _known_modules())
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        for call in ast.walk(node)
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
    """The module's own waiting function called by its bare name or on ``self`` is not judged yet (DEV-834 counted 16
    such calls on the loop — a known gap, not a rule); a function handed to a thread does not run on the loop."""
    assert _probe(source, module=module) == []


@pytest.mark.parametrize(
    "source",
    [
        'from backend.services.vizual_sandbox import spin_up as up\n\n\ndef look():\n    return up("slug")\n',
        'from backend.services import vizual_sandbox as preview\n\n\ndef look():\n    return preview.spin_up("slug")\n',
        'import subprocess as sp\n\n\ndef look():\n    return sp.run(["docker", "ps"], timeout=15)\n',
        'from subprocess import run\n\n\ndef look():\n    return run(["git", "push"], timeout=15)\n',
    ],
)
def test_a_wait_spreads_through_whatever_name_it_was_imported_under(source: str) -> None:
    """A synchronous function waits when it calls what waits — another module's function or ``subprocess`` under any
    name (DEV-158 followed a wait one module away only by the module's own name)."""
    found = _spread(
        {PROBE: ast.parse(source)}, _known_modules() | {PROBE}, _starts_a_process, known=frozenset(_waiting())
    )
    assert found == {(PROBE, "look"): True}


def test_the_deploys_git_questions_are_short_local_reads() -> None:
    """DEV-833 put the deploy's git questions into a thread. DEV-834 keeps ICCINT-82's measure: a short local git read
    may stay on the loop, so the scan no longer counts ``deployable_commit`` as a wait — it does start git, but only
    such reads. That the deploy asks off the loop all the same, only the run below measures."""
    key = ("backend.services.orchestrator", "deployable_commit")
    assert key in _spread(_backend_sources(), _known_modules(), _runs_a_process, through_async=False)
    assert key not in _waiting()
    assert not [offender for offender in _offenders() if offender.startswith("backend.services.deploy:")]


# ─── The whole backend, ICCINT-82 and a function handed over (DEV-834) ──────────
#
# The scan looked for waits only in the modules that start a process themselves: ``agreement.start_if_wanted`` waited
# for dockerd through Poradca's readiness and nobody saw it. Now every module counts — so the rule ICCINT-82 left to
# the loop is written out, and a wait handed to a function is followed too.

RELAY = "backend.services.dev834_relay"


@pytest.mark.parametrize(
    "call",
    [
        'subprocess.run(["git", "rev-parse", "HEAD"], timeout=15)',
        'subprocess.run(["git", "-C", root, "cat-file", "-e", sha], capture_output=True, timeout=15)',
        'subprocess.check_output(["git", "-C", str(root), "rev-list", "--count", "a..b"], timeout=5)',
        'subprocess.run(args=["git", "status", "--porcelain"], timeout=2.5)',
    ],
)
def test_a_short_local_git_read_may_stay_on_the_loop(call: str) -> None:
    """ICCINT-82 — a git read of the local repository, capped at 15 s, is milliseconds and works with the session."""
    source = f"import subprocess\n\n\ndef look(root, sha):\n    return {call}\n"
    assert _spread({PROBE: ast.parse(source)}, _known_modules() | {PROBE}, _starts_a_process) == {}


@pytest.mark.parametrize(
    "call",
    [
        'subprocess.run(["git", "push", "origin", "main"], timeout=15)',
        'subprocess.run(["git", "-C", root, "fetch", "--tags"], timeout=15)',
        'subprocess.run(["git", "-C", root, "commit", "-m", "x"], timeout=15)',
        'subprocess.run(["git", "tag", "v1"], timeout=15)',
        'subprocess.run(["git", "rev-parse", "HEAD"], timeout=30)',
        'subprocess.run(["git", "rev-parse", "HEAD"])',
        'subprocess.run(["git", "rev-parse", "HEAD"], timeout=CAP)',
        'subprocess.run(["git", sub, "HEAD"], timeout=15)',
        'subprocess.run(["git", "-C", root], timeout=15)',
        "subprocess.run(argv, timeout=15)",
        'subprocess.run(["docker", "image", "inspect", "x"], timeout=5)',
    ],
)
def test_anything_else_a_process_does_is_a_wait(call: str) -> None:
    """Whatever writes, reaches another machine, has no cap, a cap above 15 s or one the call does not show, or an
    argument list built elsewhere — a wait, as before ICCINT-82."""
    source = f"import subprocess\n\nCAP = 5\n\n\ndef look(root, sub, argv):\n    return {call}\n"
    assert _spread({PROBE: ast.parse(source)}, _known_modules() | {PROBE}, _starts_a_process) == {(PROBE, "look"): True}


_RELAY_SOURCE = """from backend.services import vizual_sandbox


def relay():
    vizual_sandbox.spin_up("slug")


async def later():
    vizual_sandbox.spin_up("slug")
"""


def _with_relay(source: str) -> dict[str, ast.Module]:
    return {RELAY: ast.parse(_RELAY_SOURCE), PROBE: ast.parse(source)}


def test_a_wait_spreads_through_a_module_that_starts_no_process() -> None:
    """``agreement`` starts no process, yet ``start_if_wanted`` waited for dockerd through Poradca's readiness."""
    source = "from backend.services.dev834_relay import relay\n\n\ndef look():\n    relay()\n"
    found = _spread(
        _with_relay(source),
        _known_modules() | {RELAY, PROBE},
        _starts_a_process,
        known=frozenset(_waiting()),
        through_async=False,
    )
    assert found == {(RELAY, "relay"): True, (RELAY, "later"): False, (PROBE, "look"): True}


def test_the_scan_follows_a_wait_into_a_module_that_starts_no_process() -> None:
    """The routes of Poradca start no process — their status route waits for dockerd through the readiness check (a
    synchronous route, which FastAPI runs in a thread). A scan of only the modules that start processes missed it."""
    assert ("backend.api.routes.poradca", "poradca_status") in _waiting()


def test_a_wait_does_not_spread_through_an_async_function() -> None:
    """Calling an ``async`` function from synchronous code only makes a coroutine — the wait inside runs where it is
    awaited, which the scan judges there (``pipeline_runner.schedule_dispatch`` was a false offender)."""
    source = "from backend.services import dev834_relay\n\n\ndef look():\n    return dev834_relay.later()\n"
    found = _spread(
        _with_relay(source),
        _known_modules() | {RELAY, PROBE},
        _starts_a_process,
        known=frozenset(_waiting()),
        through_async=False,
    )
    assert found == {(RELAY, "relay"): True, (RELAY, "later"): False}


def test_a_task_starter_spreads_through_an_async_function() -> None:
    """A task started inside an ``async`` function does run — whoever starts the function starts the task."""
    relay = "import asyncio\n\n\nasync def later():\n    asyncio.create_task(asyncio.sleep(0))\n"
    source = "from backend.services import dev834_relay\n\n\nasync def look():\n    await dev834_relay.later()\n"
    found = _spread(
        {RELAY: ast.parse(relay), PROBE: ast.parse(source)}, _known_modules() | {RELAY, PROBE}, _starts_a_task
    )
    assert found == {(RELAY, "later"): False, (PROBE, "look"): False}


_HANDED = """from backend.services import version_tickets
from backend.services.vizual_sandbox import spin_up


async def route(db, version):
    return version_tickets.older_open(db, version, spin_up)
"""


def test_a_wait_handed_to_a_synchronous_function_runs_on_the_loop() -> None:
    """``version_tickets.older_open(db, version, deployable_commit)`` in the deploy — the receiver calls what it was
    handed, right there on the loop; no scan saw it."""
    assert _probe(_HANDED) == [
        f"{PROBE}:{_line_of(_HANDED, 'older_open(')} — async route() hands backend.services.vizual_sandbox.spin_up to "
        "version_tickets.older_open(), which calls it on the loop"
    ]
    relayed = _HANDED.replace("async def route", "def look")
    receiver = "backend.services.version_tickets"
    sources = {PROBE: ast.parse(relayed), receiver: _backend_sources()[receiver]}
    found = _spread(sources, _known_modules() | {PROBE}, _starts_a_process, known=frozenset(_waiting()))
    assert found == {(PROBE, "look"): True}


async def _ticking_while(work) -> tuple[object, list[float]]:
    """Run ``work`` while a ticker on the same loop measures how long the loop ever stood still."""
    gaps: list[float] = []

    async def ticking() -> None:
        last = time.monotonic()
        while True:
            await asyncio.sleep(0.01)
            now = time.monotonic()
            gaps.append(now - last)
            last = now

    ticker = asyncio.create_task(ticking())
    await asyncio.sleep(0.05)  # the ticker runs before the work — and ticks once more after it
    try:
        try:
            result = await work
        except Exception as exc:  # noqa: BLE001 — the work's own answer, judged by the caller
            result = exc
        await asyncio.sleep(0.05)
    finally:
        ticker.cancel()
    return result, gaps


@pytest.mark.asyncio
async def test_the_loop_answers_while_a_question_asks_whether_poradca_can_run(monkeypatch: pytest.MonkeyPatch) -> None:
    """DEV-834 — measured: a question to Poradca asks dockerd about his image in a thread. The scan does not judge the
    route's own helper (a bare call in its module); the run does."""
    from fastapi import HTTPException

    from backend.api.routes import poradca as routes
    from backend.services.poradca import readiness

    def slow() -> list[str]:
        time.sleep(0.5)
        return ["obraz kontajnera chýba"]

    monkeypatch.setattr(readiness, "problems", slow)
    conversation = SimpleNamespace(project_id=uuid.uuid4())
    refused, gaps = await _ticking_while(routes._ask(SimpleNamespace(), conversation, "Otázka", SimpleNamespace()))
    assert isinstance(refused, HTTPException) and refused.status_code == 503
    assert "obraz kontajnera chýba" in refused.detail
    assert len(gaps) >= 20 and max(gaps) < 0.25, f"the loop stood still for {max(gaps):.2f} s while dockerd was asked"


@pytest.mark.asyncio
async def test_a_readiness_that_never_answers_cannot_be_verified(monkeypatch: pytest.MonkeyPatch) -> None:
    """A check stuck past its cap gives the loop back and says so — Poradca does not run on a guess."""
    from backend.services.poradca import readiness

    monkeypatch.setattr(readiness, "_READINESS_QUESTION_CAP", 0.1)
    monkeypatch.setattr(readiness, "problems", lambda: time.sleep(0.5) or [])
    found, gaps = await _ticking_while(readiness.problems_off_the_loop())
    assert found == [readiness.UNVERIFIABLE.format(cap=0.1)]
    assert max(gaps) < 0.25


@pytest.mark.parametrize(
    "call",
    ['pool.submit(spin_up, "slug")', "threading.Thread(target=spin_up).start()"],
)
def test_a_wait_handed_to_a_thread_is_no_wait_of_whoever_hands_it(call: str) -> None:
    """Only a synchronous function of the backend calls what it is handed where it stands."""
    source = (
        f"import threading\n\nfrom backend.services.vizual_sandbox import spin_up\n\n\ndef look(pool):\n    {call}\n"
    )
    found = _spread(
        {PROBE: ast.parse(source)}, _known_modules() | {PROBE}, _starts_a_process, known=frozenset(_waiting())
    )
    assert found == {}


@pytest.mark.parametrize(
    "call",
    [
        'await run_blocking(spin_up, "slug", cap=900)',
        'await asyncio.to_thread(spin_up, "slug")',
        'await asyncio.get_running_loop().run_in_executor(None, spin_up, "slug")',
        'await asyncio.get_running_loop().run_in_executor(None, functools.partial(spin_up, "slug"))',
        "await offload.run_blocking(spin_up, cap=900)",
        "return spin_up",
    ],
)
def test_a_wait_handed_to_a_thread_does_not_run_on_the_loop(call: str) -> None:
    """An offload is no synchronous function of the backend — what it is handed runs in a thread."""
    source = (
        "import asyncio\nimport functools\n\nfrom backend.core import offload\n"
        "from backend.core.offload import run_blocking\nfrom backend.services.vizual_sandbox import spin_up\n\n\n"
        f"async def route():\n    {call}\n"
    )
    assert _probe(source) == []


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
