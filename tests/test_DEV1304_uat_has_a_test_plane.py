"""DEV-1304 — UAT has a test Plane: NEX Studio Visual keeps a program that answers an app in UAT as Plane's REST API
does, gives each installation a workspace of its own, and tells Tester UAT the connection on every card about Plane;
Tester enters it in the app as a person does and reads what the app wrote with the tool ``plane``.

31.12.2026 five cards of Chat Desk 0.2.1 at the customer Tibor stayed „Pre človeka“: Tester's account had no connection
to Plane. The Director, on the proposal of a test Plane of NEX Studio Visual's own, like the test bank of UAT:
„Súhlasím“.
"""

from __future__ import annotations

import asyncio
import http.client
import json
import socket
import subprocess
import threading
from http.server import ThreadingHTTPServer
from types import SimpleNamespace
from typing import Any

import pytest

from backend.config.settings import settings
from backend.services import uat_bank, uat_plane, uat_plane_server
from backend.services.poradca.mcp_server import ToolError
from backend.services.skusac import accounts, runner, step_words, tools
from tests.test_delivered_tokens_statement import project  # noqa: F401 — the fixture is used by name
from tests.test_DEV1017_skusac_reads_the_mail_of_uat import _load

WORKSPACE = "tibi-chat-desk"
OTHER = "magerstav-chat-desk"

# --- the server -------------------------------------------------------------------------------------------------------


@pytest.fixture
def plane(tmp_path, monkeypatch):
    """The test Plane on a free port of this machine, keeping what it has in a folder of the test."""
    monkeypatch.setattr(uat_plane_server, "DATA", tmp_path / "data")
    server = ThreadingHTTPServer(("127.0.0.1", 0), uat_plane_server.Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield SimpleNamespace(port=server.server_address[1])
    server.shutdown()
    server.server_close()


def _call(plane, method: str, path: str, key: str | None, body: Any = None) -> tuple[int, Any]:
    connection = http.client.HTTPConnection("127.0.0.1", plane.port, timeout=5)
    headers = {"Content-Type": "application/json"}
    if key is not None:
        headers["X-Api-Key"] = key
    payload = json.dumps(body).encode() if body is not None else None
    try:
        connection.request(method, "/api/v1/" + path, body=payload, headers=headers)
        response = connection.getresponse()
        raw = response.read()
        return response.status, (json.loads(raw) if raw else None)
    finally:
        connection.close()


def _project(plane, key: str, workspace: str = WORKSPACE) -> dict:
    status, found = _call(plane, "GET", f"workspaces/{workspace}/projects/", key)
    assert status == 200
    return found["results"][0]


def _in_project(workspace: str, skus: dict, rest: str) -> str:
    return f"workspaces/{workspace}/projects/{skus['id']}/{rest}"


def test_each_installation_gets_its_workspace_once_with_a_key_that_opens_only_it(plane) -> None:
    first = uat_plane_server.workspace(WORKSPACE)
    again = uat_plane_server.workspace(WORKSPACE)
    other = uat_plane_server.workspace(OTHER)

    assert first == again, "the same connection on every call — the installation keeps its tickets"
    assert first["workspace"] == WORKSPACE and first["project"] == "SKUS" and first["api_key"].startswith("plane_api_")
    assert other["api_key"] != first["api_key"]
    assert _call(plane, "GET", f"workspaces/{WORKSPACE}/projects/", first["api_key"])[0] == 200
    assert _call(plane, "GET", f"workspaces/{OTHER}/projects/", first["api_key"])[0] == 404, "another's: not there"
    assert _call(plane, "GET", f"workspaces/{WORKSPACE}/projects/", None)[0] == 401
    assert _call(plane, "GET", f"workspaces/{WORKSPACE}/projects/", "zly-kluc")[0] == 401


def test_the_project_has_planes_states_two_labels_and_one_member(plane) -> None:
    key = uat_plane_server.workspace(WORKSPACE)["api_key"]

    skus = _project(plane, key)
    states = _call(plane, "GET", _in_project(WORKSPACE, skus, "states/"), key)[1]["results"]
    labels = _call(plane, "GET", _in_project(WORKSPACE, skus, "labels/"), key)[1]["results"]

    assert (skus["identifier"], skus["name"]) == ("SKUS", "Skúšky UAT")
    assert [(s["name"], s["group"]) for s in states] == [
        ("Backlog", "backlog"),
        ("Todo", "unstarted"),
        ("In Progress", "started"),
        ("Done", "completed"),
        ("Cancelled", "cancelled"),
    ]
    assert [label["name"] for label in labels] == ["Bug", "Task"]
    me = _call(plane, "GET", "users/me/", key)[1]
    assert _call(plane, "GET", f"workspaces/{WORKSPACE}/members/", key)[1] == [me]


def test_what_chat_desk_does_is_kept_and_given_back_as_plane_gives_it(plane) -> None:
    """Chat Desk ``app/plane/client.py``: a new issue with labels, the issue by its key and by its number, its state
    changed, a comment — and Tester reads all of it by names."""
    key = uat_plane_server.workspace(WORKSPACE)["api_key"]
    skus = _project(plane, key)
    labels = _call(plane, "GET", _in_project(WORKSPACE, skus, "labels/"), key)[1]["results"]
    bug = next(label["id"] for label in labels if label["name"] == "Bug")

    status, issue = _call(
        plane,
        "POST",
        _in_project(WORKSPACE, skus, "issues/"),
        key,
        {"name": "Skúška z Chat Desk", "description_html": "<p>Prvý <strong>riadok</strong></p>", "labels": [bug]},
    )
    assert status == 201 and issue["sequence_id"] == 1 and issue["priority"] == "none"
    assert _call(plane, "GET", f"workspaces/{WORKSPACE}/issues/SKUS-1/", key)[1]["id"] == issue["id"]
    assert _call(plane, "GET", f"workspaces/{WORKSPACE}/issues/skus-1/", key)[1]["id"] == issue["id"]
    assert _call(plane, "GET", f"workspaces/{WORKSPACE}/issues/SKUS-2/", key)[0] == 404
    numbered = _call(plane, "GET", _in_project(WORKSPACE, skus, "issues/?sequence_id=1"), key)[1]["results"]
    assert [i["id"] for i in numbered] == [issue["id"]]

    states = _call(plane, "GET", _in_project(WORKSPACE, skus, "states/"), key)[1]["results"]
    done = next(s["id"] for s in states if s["name"] == "Done")
    changed = _call(plane, "PATCH", _in_project(WORKSPACE, skus, f"issues/{issue['id']}/"), key, {"state": done})[1]
    assert changed["state"] == done and changed["completed_at"]
    comments = _in_project(WORKSPACE, skus, f"issues/{issue['id']}/comments/")
    assert _call(plane, "POST", comments, key, {"comment_html": "<p>Hotovo <em>teraz</em></p>"})[0] == 201
    assert [c["comment_html"] for c in _call(plane, "GET", comments, key)[1]["results"]] == [
        "<p>Hotovo <em>teraz</em></p>"
    ]

    found = uat_plane_server.read(WORKSPACE)
    assert [(i["key"], i["name"], i["state"], i["labels"], i["description"]) for i in found["issues"]] == [
        ("SKUS-1", "Skúška z Chat Desk", "Done", ["Bug"], "Prvý riadok")
    ]
    assert [c["text"] for c in found["issues"][0]["comments"]] == ["Hotovo teraz"]
    uat_plane_server.workspace(OTHER)
    assert uat_plane_server.read(OTHER)["issues"] == [], "another installation never sees the tickets"


def test_a_new_issue_starts_in_the_first_state_and_numbers_follow_one_another(plane) -> None:
    key = uat_plane_server.workspace(WORKSPACE)["api_key"]
    skus = _project(plane, key)
    issues = _in_project(WORKSPACE, skus, "work-items/")  # Plane's newer name of the same

    numbers = [_call(plane, "POST", issues, key, {"name": f"Tiket {n}"})[1]["sequence_id"] for n in range(3)]

    assert numbers == [1, 2, 3]
    assert {i["state"] for i in uat_plane_server.read(WORKSPACE)["issues"]} == {"Backlog"}


@pytest.mark.parametrize(
    "body,field",
    [
        ({}, "name"),
        ({"name": "  "}, "name"),
        ({"name": "A", "state": "neexistuje"}, "state"),
        ({"name": "A", "labels": ["neexistuje"]}, "labels"),
        ({"name": "A", "priority": "highest"}, "priority"),
    ],
)
def test_a_body_plane_refuses_is_refused_with_its_field(plane, body, field) -> None:
    key = uat_plane_server.workspace(WORKSPACE)["api_key"]
    skus = _project(plane, key)

    status, said = _call(plane, "POST", _in_project(WORKSPACE, skus, "issues/"), key, body)

    assert status == 400 and list(said) == [field]
    assert uat_plane_server.read(WORKSPACE)["issues"] == []


def test_a_list_comes_in_planes_pages(plane) -> None:
    key = uat_plane_server.workspace(WORKSPACE)["api_key"]
    skus = _project(plane, key)
    issues = _in_project(WORKSPACE, skus, "issues/")
    for n in range(5):
        _call(plane, "POST", issues, key, {"name": f"Tiket {n}"})

    first = _call(plane, "GET", issues + "?per_page=2", key)[1]
    last = _call(plane, "GET", issues + "?per_page=2&cursor=2:2:0", key)[1]

    assert [i["name"] for i in first["results"]] == ["Tiket 4", "Tiket 3"], "the newest first, as Plane lists"
    assert (first["total_count"], first["total_pages"], first["next_page_results"]) == (5, 3, True)
    assert [i["name"] for i in last["results"]] == ["Tiket 0"] and last["next_page_results"] is False


def test_a_deleted_issue_takes_its_comments_with_it(plane) -> None:
    key = uat_plane_server.workspace(WORKSPACE)["api_key"]
    skus = _project(plane, key)
    issue = _call(plane, "POST", _in_project(WORKSPACE, skus, "issues/"), key, {"name": "Preč"})[1]
    path = _in_project(WORKSPACE, skus, f"issues/{issue['id']}/")
    _call(plane, "POST", path + "comments/", key, {"comment_html": "<p>x</p>"})

    assert _call(plane, "DELETE", path, key)[0] == 204
    assert _call(plane, "GET", path, key)[0] == 404
    assert uat_plane_server.read(WORKSPACE)["issues"] == []


def test_nothing_outside_the_api_is_served(plane) -> None:
    connection = http.client.HTTPConnection("127.0.0.1", plane.port, timeout=5)
    connection.request("GET", f"/{WORKSPACE}/browse/SKUS-1/")
    assert connection.getresponse().status == 404
    connection.close()


def test_a_slug_that_cannot_be_a_workspace_is_refused(plane) -> None:
    for slug in ("../etc", "Tibi", ""):
        with pytest.raises(uat_plane_server.Unknown):
            uat_plane_server.workspace(slug)


def test_the_health_command_is_well_while_the_server_answers_and_not_without_it(plane, monkeypatch) -> None:
    monkeypatch.setattr(uat_plane_server, "PORT", plane.port)
    assert uat_plane_server.main(["health"]) == 0
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        monkeypatch.setattr(uat_plane_server, "PORT", free.getsockname()[1])
    assert uat_plane_server.main(["health"]) == 1


def test_the_commands_answer_in_json_and_an_unknown_workspace_is_said(plane, capsys) -> None:
    assert uat_plane_server.main(["workspace", WORKSPACE]) == 0
    assert json.loads(capsys.readouterr().out)["workspace"] == WORKSPACE
    assert uat_plane_server.main(["read", OTHER]) == 1
    assert capsys.readouterr().err.strip() == f"uat-plane: no workspace {OTHER}"


# --- NEX Studio Visual starts it ------------------------------------------------------------------------------------


def _pairs(argv: list[str]) -> list[tuple[str, str]]:
    return list(zip(argv, argv[1:]))


def test_the_test_plane_runs_on_the_uat_network_only_fenced_with_its_data_in_a_volume() -> None:
    argv = uat_plane.start_argv()
    pairs = _pairs(argv)

    assert ("--network", settings.this_machine.network) in pairs
    assert ("--network-alias", settings.uat_plane_name) in pairs and ("--name", settings.uat_plane_name) in pairs
    assert "--read-only" in argv and ("--cap-drop", "ALL") in pairs
    assert ("--volume", f"{settings.uat_plane_volume}:{uat_plane.DATA}") in pairs
    assert not [a for a in argv if a in ("-p", "--publish", "--privileged")], "no port, no privilege"
    assert ("--health-cmd", "python3 -m backend.services.uat_plane_server health") in pairs
    assert argv[-3:] == ["-m", uat_plane.SERVER, "serve"]
    assert ("--label", f"{uat_plane.LABEL}={uat_plane.spec()}") in pairs


class _Docker:
    def __init__(self, inspect: tuple[int, str], run: tuple[int, str] = (0, "id")) -> None:
        self.calls: list[tuple[str, ...]] = []
        self.inspect, self.run = inspect, run

    def __call__(self, *args: str, timeout: float = 0) -> tuple[int, str]:
        self.calls.append(args)
        if args[0] == "inspect":
            return self.inspect
        return self.run if args[0] == "run" else (0, "")


def test_a_missing_test_plane_is_started_and_one_started_otherwise_is_started_again(monkeypatch) -> None:
    for inspect in [(1, "Error: No such object: uat-plane"), (0, "starsi|true"), (0, f"{uat_plane.spec()}|false")]:
        docker = _Docker(inspect)
        monkeypatch.setattr(uat_plane, "_docker", docker)

        assert uat_plane.ensure() == (True, "")
        assert [c[0] for c in docker.calls] == ["inspect", "rm", "run"]


def test_a_test_plane_running_as_wanted_is_left_alone(monkeypatch) -> None:
    docker = _Docker((0, f"{uat_plane.spec()}|true"))
    monkeypatch.setattr(uat_plane, "_docker", docker)

    assert uat_plane.ensure() == (True, "") and [c[0] for c in docker.calls] == ["inspect"]


def test_a_test_plane_that_does_not_start_or_docker_that_does_not_answer_is_said(monkeypatch) -> None:
    monkeypatch.setattr(uat_plane, "_docker", _Docker((1, "No such object"), run=(125, "x\nport is already allocated")))
    assert uat_plane.ensure() == (False, "Skúšobný Plane UAT sa nespustil: port is already allocated")
    monkeypatch.setattr(uat_plane, "_docker", _Docker((1, "Cannot connect to the Docker daemon")))
    assert uat_plane.ensure() == (False, "Skúšobný Plane UAT sa nedá overiť: Cannot connect to the Docker daemon")


def _exec(monkeypatch, returncode: int, stdout: bytes = b"", stderr: bytes = b"") -> list[list[str]]:
    asked: list[list[str]] = []

    def run(argv, **kwargs):
        asked.append(argv)
        return subprocess.CompletedProcess(argv, returncode, stdout, stderr)

    monkeypatch.setattr(uat_plane.subprocess, "run", run)
    return asked


def test_the_connection_is_the_test_planes_address_and_the_installations_workspace(monkeypatch) -> None:
    monkeypatch.setattr(uat_plane, "ensure", lambda: (True, ""))
    made = {"workspace": WORKSPACE, "project": "SKUS", "api_key": "plane_api_abc"}
    asked = _exec(monkeypatch, 0, json.dumps(made).encode())

    found = uat_plane.connection(WORKSPACE)

    assert found == {"url": f"http://{settings.uat_plane_name}:{settings.uat_plane_port}", **made}
    assert asked == [["docker", "exec", "-i", settings.uat_plane_name, "python3", "-m", uat_plane.SERVER, "workspace",
                      WORKSPACE]]  # fmt: skip


def test_without_the_test_plane_there_is_no_connection_and_the_sentence_says_why(monkeypatch) -> None:
    monkeypatch.setattr(uat_plane, "ensure", lambda: (False, "Skúšobný Plane UAT sa nespustil: chyba"))
    asked = _exec(monkeypatch, 0, b"{}")

    with pytest.raises(uat_plane.PlaneUnavailable) as said:
        uat_plane.connection(WORKSPACE)

    assert str(said.value) == "Skúšobný Plane UAT sa nespustil: chyba" and asked == []


def test_a_half_connection_is_none(monkeypatch) -> None:
    monkeypatch.setattr(uat_plane, "ensure", lambda: (True, ""))
    _exec(monkeypatch, 0, json.dumps({"workspace": WORKSPACE, "project": "SKUS", "api_key": ""}).encode())

    with pytest.raises(uat_plane.PlaneUnavailable):
        uat_plane.connection(WORKSPACE)


def test_what_the_test_plane_refuses_is_said_without_what_it_was_given(monkeypatch) -> None:
    _exec(monkeypatch, 1, stderr=b"Traceback\nuat-plane: no workspace tibi-chat-desk\n")

    with pytest.raises(uat_plane.PlaneUnavailable) as said:
        uat_plane.read(WORKSPACE)

    assert str(said.value) == "Skúšobný Plane UAT odmietol „read“: no workspace tibi-chat-desk"


def test_the_workspace_is_the_installations_name_in_the_test_bank() -> None:
    assert uat_plane.workspace_for("tibi", "chat-desk") == uat_bank.user_for("tibi", "chat-desk") == WORKSPACE


# --- Tester -----------------------------------------------------------------------------------------------------------

CONNECTION = {
    "url": f"http://{settings.uat_plane_name}:{settings.uat_plane_port}",
    "workspace": WORKSPACE,
    "project": "SKUS",
    "api_key": "plane_api_skuska",
}
#: Chat Desk's cards (``docs/specs/versions/v0.1.0/UAT_SKUSKA.md``).
CONNECT = runner.uat_guide.Section(
    title="Overenie spojenia s Plane",
    screen="Moje nastavenia",
    data="tvoj kľúč API z Plane ICC a skratka tvojho projektu v Plane (napríklad TIBI)",
    steps=["Na karte „Plane“ klikni na „Uložiť“.", "Klikni na „Overiť spojenie“."],
)
HEADER = runner.uat_guide.Section(
    title="Tikety chatu v hlavičke",
    screen="Chaty",
    requires="Vyskúšaj najprv kartu „Claude založí tiket v Plane“.",
    steps=["V hlavičke toho istého chatu nájdi tiket so skúšobným názvom „Skúška z Chat Desk“."],
)
FOLDER = runner.uat_guide.Section(
    title="Claude uloží súbor do povoleného priečinka",
    steps=["Otvor chat, napíš „Ulož mi do priečinka Poznámky súbor vcely/plane.md.“"],
)


def test_a_card_that_names_plane_is_about_plane_and_one_that_does_not_is_not() -> None:
    assert runner.about_plane(CONNECT) and runner.about_plane(HEADER)
    assert not runner.about_plane(FOLDER), "a file named plane.md is not Plane"


def test_the_card_about_plane_is_told_the_connection_and_how_to_check_what_the_app_wrote() -> None:
    told = runner.plane_text(CONNECTION, "")

    assert told.splitlines()[2:6] == [
        f"  Adresa Plane: {CONNECTION['url']}",
        f"  Pracovný priestor: {WORKSPACE}",
        "  Projekt: SKUS",
        f"  Kľúč API: {CONNECTION['api_key']}",
    ]
    assert "nástrojom plane" in told and f"{CONNECTION['url']}/{WORKSPACE}/browse/<kľúč tiketu>/" in told
    assert "aj keď karta menuje skutočný Plane" in told


def test_without_the_test_plane_the_card_is_told_why_and_never_the_real_plane() -> None:
    told = runner.plane_text({}, "Skúšobný Plane UAT sa nespustil: chyba.")

    assert told == (
        "Plane — skúšobný Plane UAT pred behom nešiel: Skúšobný Plane UAT sa nespustil: chyba. Kartu, ktorá potrebuje "
        "prepojenie na Plane, zapíš „pre_cloveka“ s týmto dôvodom; skutočný Plane nepoužívaj."
    )


def test_the_key_never_shows_in_the_runs_records() -> None:
    ctx = runner._Context(
        run_id=None, project_name="Chat Desk", version_number="0.2.1", customer_name="Tibor", hosts=[], addresses={},
        manager_address=None, repo=None, sha=None, secret_values=[], run_accounts=accounts.for_project("chat-desk"),
    )  # type: ignore[arg-type]  # fmt: skip
    ctx.plane = dict(CONNECTION)

    assert CONNECTION["api_key"] in ctx.passwords
    shown = runner.SecretFilter([*ctx.secret_values, *ctx.passwords])(f"píše {CONNECTION['api_key']} do Kľúč API")
    assert CONNECTION["api_key"] not in shown


def test_a_run_with_a_card_about_plane_asks_for_the_installations_connection(project, monkeypatch) -> None:  # noqa: F811
    asked: list[str] = []
    monkeypatch.setattr(runner, "about_plane", lambda section: True)
    monkeypatch.setattr(uat_plane, "connection", lambda workspace: asked.append(workspace) or dict(CONNECTION))

    ctx, _given, _run_id = _load(project, monkeypatch)

    assert asked == [uat_plane.workspace_for("magerstav", project[1].name)]
    assert (ctx.plane, ctx.plane_problem) == (CONNECTION, "")
    section = runner.uat_guide.Section(title=next(iter(ctx.file_readers)))
    assert runner._card_session(None, ctx, section).plane_workspace == WORKSPACE
    assert runner.plane_text(CONNECTION, "") in runner.card_prompt(ctx, section, 1, 1, "").split("\n\n")


def test_a_run_goes_on_without_the_test_plane_and_its_cards_say_why(project, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(runner, "about_plane", lambda section: True)

    def unavailable(workspace: str) -> dict:
        raise uat_plane.PlaneUnavailable("Skúšobný Plane UAT sa nespustil: chyba")

    monkeypatch.setattr(uat_plane, "connection", unavailable)

    ctx, _given, _run_id = _load(project, monkeypatch)

    assert (ctx.plane, ctx.plane_problem) == ({}, "Skúšobný Plane UAT sa nespustil: chyba")
    section = runner.uat_guide.Section(title=next(iter(ctx.file_readers)))
    assert runner._card_session(None, ctx, section).plane_workspace == ""
    assert runner.plane_text({}, ctx.plane_problem) in runner.card_prompt(ctx, section, 1, 1, "").split("\n\n")


def test_a_run_without_a_card_about_plane_never_starts_the_test_plane(project, monkeypatch) -> None:  # noqa: F811
    asked: list[str] = []
    monkeypatch.setattr(uat_plane, "connection", lambda workspace: asked.append(workspace) or dict(CONNECTION))

    ctx, _given, _run_id = _load(project, monkeypatch)

    assert asked == [] and ctx.plane == {} and not ctx.plane_asked
    section = runner.uat_guide.Section(title=next(iter(ctx.file_readers)))
    assert "skúšobný Plane UAT" not in runner.card_prompt(ctx, section, 1, 1, "")


def test_only_a_card_about_plane_is_told_of_it(project, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(uat_plane, "connection", lambda workspace: dict(CONNECTION))
    monkeypatch.setattr(runner, "about_plane", lambda section: True)
    ctx, _given, _run_id = _load(project, monkeypatch)
    monkeypatch.setattr(runner, "about_plane", lambda section: section.title == CONNECT.title)

    assert runner.plane_text(CONNECTION, "") in runner.card_prompt(ctx, CONNECT, 1, 2, "").split("\n\n")
    assert "skúšobný Plane UAT" not in runner.card_prompt(ctx, FOLDER, 2, 2, "")


class _Browser:
    def hide(self, *values: str) -> None:
        pass


def _tool(workspace: str) -> tuple[tools.CardSession, Any]:
    session = tools.CardSession(
        _Browser(), [], [], lambda name: None, run_accounts=accounts.for_project("chat-desk"), plane_workspace=workspace
    )
    return session, {t.name: t for t in tools.build_tools(session)}["plane"]


FOUND = {
    "workspace": WORKSPACE,
    "project": "SKUS",
    "states": ["Backlog", "Todo", "In Progress", "Done", "Cancelled"],
    "labels": ["Bug", "Task"],
    "issues": [
        {
            "key": "SKUS-1",
            "name": "Skúška z Chat Desk",
            "state": "Backlog",
            "priority": "none",
            "labels": [],
            "description": "Založené z chatu",
            "created_at": "2026-12-31T12:05:00Z",
            "comments": [{"text": "Hotovo", "created_at": "2026-12-31T12:06:00Z"}],
        }
    ],
}


def test_the_tool_reads_what_the_app_wrote_in_the_installations_workspace(monkeypatch) -> None:
    read: list[str] = []
    monkeypatch.setattr(uat_plane, "read", lambda workspace: read.append(workspace) or FOUND)
    card, tool = _tool(WORKSPACE)

    said = asyncio.run(tool.handler({}))

    assert read == [WORKSPACE] and card.steps == 1
    assert said.splitlines() == [
        f"Skúšobný Plane UAT — pracovný priestor {WORKSPACE}, projekt SKUS",
        "Stavy: Backlog, Todo, In Progress, Done, Cancelled",
        "Štítky: Bug, Task",
        "Tikety (1):",
        "- SKUS-1 „Skúška z Chat Desk“ · stav Backlog · priorita none · štítky: žiadne · založený 31.12.2026 13:05",
        "  Popis: Založené z chatu",
        "  Komentár 31.12.2026 13:06: Hotovo",
    ]


def test_the_tool_without_the_test_plane_or_when_it_does_not_answer_is_said(monkeypatch) -> None:
    monkeypatch.setattr(uat_plane, "read", lambda workspace: FOUND)
    with pytest.raises(ToolError) as said:
        asyncio.run(_tool("")[1].handler({}))
    assert str(said.value) == tools.NO_PLANE

    def silent(workspace: str) -> dict:
        raise uat_plane.PlaneUnavailable("Skúšobný Plane UAT neodpovedal (TimeoutExpired).")

    monkeypatch.setattr(uat_plane, "read", silent)
    with pytest.raises(ToolError) as said:
        asyncio.run(_tool(WORKSPACE)[1].handler({}))
    assert str(said.value).startswith("Skúšobný Plane UAT neodpovedal (TimeoutExpired). Kartu, ktorá Plane potrebuje")


def test_the_live_step_says_what_happens_in_plane() -> None:
    assert step_words.of("plane")({}) == "číta tikety v skúšobnom Plane UAT"


def test_the_charters_tell_tester_and_the_builder_of_the_test_plane() -> None:
    tester = runner.CHARTER.read_text(encoding="utf-8")
    builder = (runner.CHARTER.parent / "ai-agent-charter.md").read_text(encoding="utf-8")

    assert "časť Plane" in tester and "`plane`" in tester and "Skutočný Plane nepoužívaj nikdy" in tester
    assert "Plane v UAT (DEV-1304)" in builder and "adresu `http://`" in builder
