"""DEV-1113 — a deploy that would cut a run of Tester UAT off is greyed out and refused while the run goes.

30.12.2026, while Tester UAT was started at 13 installations, the Director: „Kým beží Tester UAT u zákazníka, tlačidlo
Nasadiť pre tú istú aplikáciu u toho istého zákazníka má byť zašednuté s vetou prečo.“ — and the same holds for an app
the tried one depends on there: the customer's NEX Manager every run signs in through, and NEX Knowledge the tried app
reads through the link the cockpit writes and checks (``knowledge_link``). A deploy restarts the installation, and the
run would read a half-started app as a broken card. The other way round, a waiting run does not start while such a
deploy runs. PROD is not touched — Tester UAT tries only UAT.
"""

from __future__ import annotations

import ast
import importlib
import uuid
from pathlib import Path

import pytest

from backend.core.errors import ConflictError
from backend.db.models.customers import Customer
from backend.db.models.projects import Project
from backend.db.models.skusac import DONE as RUN_DONE
from backend.db.models.skusac import QUEUED, RUNNING, SkusacResult, SkusacRun
from backend.services import claude_agent, deploy_progress, env_contract, uat_provisioner
from backend.services import deploy as deploy_service
from backend.services.skusac import runner
from tests.test_deploy_service import (  # noqa: F401 — the fixture is used by name
    _auth_ri,
    _fake_default_runner,
    _FakeRunner,
    _make_customer,
    _make_project,
    _make_user,
    _make_version,
)

CARD_ONE = "Detail faktúry"
CARD_TWO = "Objednávkový kód z ISDOC"


class World:
    """One customer's UAT: the tried app with a run going (its second card of two), the customer's NEX Manager, its NEX
    Knowledge, NEX DualBook and another app of it. *contract* — the ``.env.example`` of the tried version's commit."""

    def __init__(self, db, contract: str | None = None):
        self.db = db
        self.owner = _make_user(db)
        self.installation = f"magerstav{uuid.uuid4().hex[:6]}"
        self.tried = self._app("NEX Inbox")
        if contract is not None:
            self.write_contract(contract)
        self.version = _make_version(db, self.tried, "2.5.1")
        self.customer = self._customer(self.tried)
        self.manager = self._app("NEX Manager", slug="nex-manager")
        self.knowledge = self._app("NEX Knowledge", slug=uat_provisioner.KNOWLEDGE_PROJECT)
        self.other = self._app("NEX Archive")
        self.dualbook = self._app("NEX DualBook", slug="nex-dualbook")
        self.run = SkusacRun(
            customer_id=self.customer.id,
            version_id=self.version.id,
            status=RUNNING,
            cards=[CARD_ONE, CARD_TWO],
            current=CARD_TWO,
            steps=[],
        )
        db.add(self.run)
        db.flush()
        db.add(SkusacResult(run_id=self.run.id, item=CARD_ONE, outcome="tested", said="Ide."))
        db.flush()

    def _app(self, name: str, slug: str | None = None):
        extra = {"slug": slug} if slug else {}
        return _make_project(self.db, user=self.owner, name=name, **extra)

    def _customer(self, project) -> Customer:
        customer = _make_customer(self.db, project, slug=self.installation, subdomain=self.installation)
        customer.name = "MÁGERSTAV s.r.o."
        self.db.flush()
        return customer

    def customer_of(self, project) -> Customer:
        """The customer row of *project* at the same installation (made with a deployable version)."""
        _make_version(self.db, project, "1.0.0")
        return self._customer(project)

    def write_contract(self, text: str) -> None:
        """The tried app's ``.env.example`` in its working tree — committed when its version is made."""
        (claude_agent.PROJECTS_ROOT / self.tried.slug).mkdir(parents=True, exist_ok=True)
        (claude_agent.PROJECTS_ROOT / self.tried.slug / env_contract.CONTRACT_FILE).write_text(text, encoding="utf-8")

    def reads_knowledge(self) -> None:
        """The tried app's installation is given the address of NEX Knowledge — as the cockpit writes it."""
        folder = uat_provisioner.instance_dir_for(
            environment="uat", customer_slug=self.installation, full_project_slug=self.tried.slug
        )
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "docker-compose.yml").write_text(
            "services:\n"
            "  worker:\n"
            f"    container_name: uat-{self.installation}-inbox-worker\n"
            "    environment:\n"
            f"      {uat_provisioner.KNOWLEDGE_URL_ENV}: http://uat-{self.installation}-knowledge-backend:8000\n",
            encoding="utf-8",
        )

    def row(self, project, viewer=None) -> dict:
        matrix = deploy_service.build_matrix(self.db, project, viewer or self.owner)
        (row,) = [r for r in matrix["rows"] if r["customer_name"] == "MÁGERSTAV s.r.o."]
        return row


@pytest.fixture
def new_world(db_session, tmp_path, monkeypatch):
    """Makes the world — with the tried version's contract when a test gives one."""
    monkeypatch.setattr(uat_provisioner, "UAT_ROOT", tmp_path / "uat")
    monkeypatch.setattr(runner, "_gate", runner._Gate())
    yield lambda contract=None: World(db_session, contract)
    deploy_progress._vycisti_vsetko()


@pytest.fixture
def world(new_world):
    return new_world()


#: DEV-585 — how NEX Inbox links to NEX DualBook in its contract: its address, or a key its installation has.
LINKS_TO_DUALBOOK = {
    "app-url": "# @app-url: nex-dualbook\nNEX_DUALBOOK_URL=\n",
    "app-secret": "# @app-secret: nex-dualbook NEX_INBOX_API_KEY\nNEX_DUALBOOK_API_KEY=\n",
}
NO_LINK = "# Name of the app.\nAPP_NAME=inbox\n"


SAID = (
    "Teraz sa nedá — Tester UAT práve skúša NEX Inbox 2.5.1 u MÁGERSTAV s.r.o. (karta 2 z 2); "
    "nasadenie by ho prerušilo."
)


def _version_of(world: World, customer: Customer) -> str:
    """The deployable version of the customer's app — 2.5.1 of the tried app, 1.0.0 of each other."""
    return "2.5.1" if customer.project_id == world.tried.id else "1.0.0"


def _folder(world: World, customer: Customer) -> Path:
    project = world.db.get(Project, customer.project_id)
    return uat_provisioner.instance_dir_for(
        environment="uat", customer_slug=world.installation, full_project_slug=project.slug
    )


async def _refused(world: World, customer: Customer, deploy_runner=None) -> str:
    fake = deploy_runner or _FakeRunner()
    with pytest.raises(ConflictError) as caught:
        await deploy_service.deploy(
            world.db,
            customer.id,
            version_number=_version_of(world, customer),
            environment="uat",
            actor_id=world.owner.id,
            deploy_runner=fake,
        )
    if isinstance(fake, _FakeRunner):
        assert fake.calls == [], "the deploy never started"
    assert deploy_progress.bezi(_folder(world, customer)) is False, "no deploy is recorded as going"
    return str(caught.value)


async def _deployed(world: World, customer: Customer, environment: str = "uat") -> _FakeRunner:
    fake = _FakeRunner()
    event, _url, _bumped = await deploy_service.deploy(
        world.db,
        customer.id,
        version_number=_version_of(world, customer),
        environment=environment,
        actor_id=world.owner.id,
        deploy_runner=fake,
    )
    assert event.status == "ok", event.detail
    assert len(fake.calls) == 1
    return fake


# --- greyed out and refused ----------------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_deploy_of_the_app_the_run_tries_is_greyed_out_and_refused(world):
    assert world.row(world.tried)["uat_tester_busy"] == SAID

    assert await _refused(world, world.customer) == SAID
    world.db.refresh(world.run)
    assert world.run.status == RUNNING, "nothing is interrupted"


@pytest.mark.asyncio
async def test_a_deploy_of_the_customers_nex_manager_is_greyed_out_and_refused(world):
    at_manager = world.customer_of(world.manager)

    assert world.row(world.manager)["uat_tester_busy"] == SAID
    assert await _refused(world, at_manager) == SAID


@pytest.mark.asyncio
async def test_a_deploy_of_nex_knowledge_the_tried_app_reads_is_greyed_out_and_refused(world):
    at_knowledge = world.customer_of(world.knowledge)
    world.reads_knowledge()

    assert world.row(world.knowledge)["uat_tester_busy"] == SAID
    assert await _refused(world, at_knowledge) == SAID


@pytest.mark.asyncio
async def test_nex_knowledge_the_tried_app_does_not_read_may_be_deployed(world):
    """What the app depends on is read from the link the cockpit writes, not from the app's name."""
    at_knowledge = world.customer_of(world.knowledge)

    assert world.row(world.knowledge)["uat_tester_busy"] is None
    await _deployed(world, at_knowledge)


@pytest.mark.parametrize("kind", sorted(LINKS_TO_DUALBOOK))
async def test_a_deploy_of_an_app_the_tried_version_links_to_is_greyed_out_and_refused(new_world, kind):
    """NEX Inbox declares ``@app-url: nex-dualbook`` (or a key of it): a deploy of NEX DualBook would restart what its
    cards call."""
    world = new_world(LINKS_TO_DUALBOOK[kind])
    at_dualbook = world.customer_of(world.dualbook)

    assert world.row(world.dualbook)["uat_tester_busy"] == SAID
    assert await _refused(world, at_dualbook) == SAID


async def test_a_deploy_of_an_app_the_tried_version_does_not_link_to_may_go(new_world):
    world = new_world(NO_LINK)
    at_dualbook = world.customer_of(world.dualbook)

    assert world.row(world.dualbook)["uat_tester_busy"] is None
    await _deployed(world, at_dualbook)


async def test_a_link_written_after_the_tried_version_does_not_hold_the_deploy(new_world):
    """The links are read as the tried version's commit has them — not from later work in the working tree."""
    world = new_world(NO_LINK)
    world.write_contract(LINKS_TO_DUALBOOK["app-url"])
    at_dualbook = world.customer_of(world.dualbook)

    assert world.row(world.dualbook)["uat_tester_busy"] is None
    await _deployed(world, at_dualbook)


@pytest.mark.asyncio
async def test_a_deploy_of_another_app_of_the_same_customer_stays_allowed(world):
    at_other = world.customer_of(world.other)

    assert world.row(world.other)["uat_tester_busy"] is None
    await _deployed(world, at_other)


@pytest.mark.asyncio
async def test_the_deploy_opens_again_when_the_run_ends(world):
    world.run.status = RUN_DONE
    world.db.flush()

    assert world.row(world.tried)["uat_tester_busy"] is None
    await _deployed(world, world.customer)


def test_a_person_without_access_to_the_tried_app_is_not_told_which_it_is(world):
    stranger = _make_user(world.db)
    world.manager.created_by = stranger.id
    world.customer_of(world.manager)

    assert world.row(world.manager, stranger)["uat_tester_busy"] == (
        "Teraz sa nedá — u MÁGERSTAV s.r.o. práve skúša Tester UAT beh iného projektu; nasadenie by ho prerušilo."
    )


@pytest.mark.asyncio
async def test_prod_is_not_held_by_a_run_of_tester_uat(world):
    world.run.status = RUN_DONE
    world.db.flush()
    await _deployed(world, world.customer)
    deploy_service.accept(world.db, world.customer.id, "2.5.1", world.owner.id)
    world.run.status = RUNNING
    world.db.flush()

    await _deployed(world, world.customer, "prod")


def test_the_route_answers_409_with_the_sentence(client, db_session, world, _fake_default_runner):  # noqa: F811
    _auth_ri(client, db_session)

    answer = client.post(
        f"/api/v1/customers/{world.customer.id}/deploy", json={"version_number": "2.5.1", "environment": "uat"}
    )

    assert (answer.status_code, answer.json()["detail"]) == (409, SAID)
    assert _fake_default_runner == []


# --- every deploy runner goes through the check -----------------------------------------------------------------

BACKEND = Path(__file__).resolve().parents[1] / "backend"


def _sources():
    for path in sorted(BACKEND.rglob("*.py")):
        if "tests" in path.relative_to(BACKEND).parts:
            continue
        yield path, ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _name(node) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _runners() -> dict[str, str]:
    """``{runner: module}`` — every deploy runner of the backend: a module-level function named ``*deploy_runner``
    (the name ``deploy()``'s parameter gives it)."""
    found = {}
    for path, tree in _sources():
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.endswith("deploy_runner"):
                module = ".".join(path.relative_to(BACKEND.parent).with_suffix("").parts)
                found[node.name] = module
    return found


def test_every_runner_handed_to_a_deploy_is_a_runner_the_guard_knows():
    """A runner handed to ``deploy()`` under another name would slip past the walk below."""
    runners = _runners()
    handed = set()
    for path, tree in _sources():
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                for keyword in node.keywords:
                    if keyword.arg == "deploy_runner":
                        handed.add((_name(keyword.value), _name(node.func), path.name))
    assert handed, "the walk finds the deploys that hand a runner"
    assert {(runner_, func) for runner_, func, _ in handed if runner_ not in runners or func != "deploy"} == set()
    assert {"_default_deploy_runner", "adopting_deploy_runner", "taking_deploy_runner"} <= set(runners)


def test_no_code_starts_a_runner_but_a_deploy():
    """A runner is started by ``deploy()`` only, after its check — or by another runner it wraps."""
    runners = _runners()
    started = []
    for path, tree in _sources():
        for outer in ast.walk(tree):
            if not isinstance(outer, (ast.FunctionDef, ast.AsyncFunctionDef)) or outer.name in runners:
                continue
            for node in ast.walk(outer):
                if isinstance(node, ast.Call) and _name(node.func) in runners:
                    started.append(f"{path.relative_to(BACKEND)}:{node.lineno} {outer.name}")
    assert started == []


@pytest.mark.asyncio
@pytest.mark.parametrize("name", sorted(_runners()))
async def test_every_deploy_runner_is_refused_while_the_run_goes(world, monkeypatch, name):
    started: list[dict] = []

    async def default(**run):
        started.append(run)
        return True, "OK", "https://uat.icc.sk"

    monkeypatch.setattr(deploy_service, "_default_deploy_runner", default)
    module = importlib.import_module(_runners()[name])

    assert await _refused(world, world.customer, deploy_runner=getattr(module, name)) == SAID
    assert started == []


# --- the other way round: a waiting run waits for the deploy -----------------------------------------------------


def _waiting(world: World) -> SkusacRun:
    world.run.status = RUN_DONE
    queued = SkusacRun(
        customer_id=world.customer.id, version_id=world.version.id, status=QUEUED, cards=[CARD_ONE], steps=[]
    )
    world.db.add(queued)
    world.db.flush()
    return queued


def _waits_for(world: World, run: SkusacRun):
    found = runner.queue(world.db)
    _place, wait = found.place_of(run.id)
    return None if wait is None else runner.wait_said(world.db, run, wait, world.owner, found)


@pytest.mark.parametrize(
    ("deployed", "said"),
    [
        ("tried", "čaká na MÁGERSTAV s.r.o. — nasadzuje sa tam NEX Inbox"),
        ("manager", "čaká na MÁGERSTAV s.r.o. — nasadzuje sa tam NEX Manager"),
        ("knowledge", "čaká na MÁGERSTAV s.r.o. — nasadzuje sa tam NEX Knowledge"),
        ("other", None),
    ],
)
def test_a_waiting_run_does_not_start_while_an_app_it_meets_is_deployed_there(world, deployed, said):
    run = _waiting(world)
    world.reads_knowledge()
    folder = uat_provisioner.instance_dir_for(
        environment="uat", customer_slug=world.installation, full_project_slug=getattr(world, deployed).slug
    )
    deploy_progress.zacni(folder)

    assert _waits_for(world, run) == said

    deploy_progress.skonci(folder)
    assert _waits_for(world, run) is None, "it starts when the deploy ends"


def test_a_waiting_run_does_not_start_while_an_app_its_version_links_to_is_deployed_there(new_world):
    world = new_world(LINKS_TO_DUALBOOK["app-url"])
    run = _waiting(world)
    folder = uat_provisioner.instance_dir_for(
        environment="uat", customer_slug=world.installation, full_project_slug=world.dualbook.slug
    )
    deploy_progress.zacni(folder)

    assert _waits_for(world, run) == "čaká na MÁGERSTAV s.r.o. — nasadzuje sa tam NEX DualBook"

    deploy_progress.skonci(folder)
    assert _waits_for(world, run) is None


def test_a_waiting_run_starts_while_an_app_its_version_does_not_link_to_is_deployed(new_world):
    world = new_world(NO_LINK)
    run = _waiting(world)
    deploy_progress.zacni(
        uat_provisioner.instance_dir_for(
            environment="uat", customer_slug=world.installation, full_project_slug=world.dualbook.slug
        )
    )

    assert _waits_for(world, run) is None


def test_a_waiting_run_starts_while_nex_knowledge_it_does_not_read_is_deployed(world):
    run = _waiting(world)
    deploy_progress.zacni(
        uat_provisioner.instance_dir_for(
            environment="uat", customer_slug=world.installation, full_project_slug=world.knowledge.slug
        )
    )

    assert _waits_for(world, run) is None
