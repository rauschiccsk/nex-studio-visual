"""DEV-193 — the cockpit is not restarted while an agent works, Poradca answers or a deploy runs.

23.10.2026 08:30 UTC Dedo's watcher reported „no build runs“ because no ``nex-build-`` container was up — while the
Auditor was verifying NEX Inbox 1.10.1 inside the backend's own process. A deploy of the cockpit then would have cut the
verification off. The cockpit now says how much work is in flight (``/health/busy`` — counts only), and
``scripts/deploy-prod.sh`` refuses to restart the backend while anything runs, unless told why it must
(``--aj-ked-bezi "<dôvod>"``). Approved by the Director 23.10.2026 (point 3 of 14).

The script is run for real in a throwaway repository, with ``docker``, ``gh`` and ``curl`` replaced by stubs.

DEV-579 (5.8.0): a Staviteľ's turn outlives the restart (DEV-577) and Verifikácia and Poradca run again (DEV-578), so
the update waits only for the deploys to customers — announced first, so none starts meanwhile. A version that changes
how the Staviteľ runs carries ``docs/specs/versions/v<X>/WAIT_FOR_AGENTS.md`` and waits for everything as before.
Director 01.12.2026: „…aby som nemusel čakať pokiaľ niekto pracuje…“ — „Súhlasím“.

DEV-1333: right before the restart the update pauses the work in flight (``python -m backend.cli.update_pause begin``)
and waits until everything stands at its boundary — a card of Tester UAT, a step of Verifikácia, a Poradca answer, a
deploy to a customer — at most 20 minutes (Director, DEV-1331). Over the cap it says what still runs, withdraws the
pause and stops without restarting. A cockpit from before DEV-1333 (its ``/health/busy`` says nothing of a pause) is
updated the DEV-579 way: announced by a file, only its deploys waited for.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import uuid
from pathlib import Path

import pytest

from backend.api.routes import health
from backend.db.models.pipeline import PipelineState
from backend.services import deploy_progress
from backend.services.poradca import runner
from tests.test_orchestrator_v2_verifikacia import _make_version

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "deploy-prod.sh"


# --- what the cockpit says --------------------------------------------------------------------------------------------


def test_the_cockpit_counts_the_work_in_flight(db_session, monkeypatch, tmp_path):
    version, _ = _make_version(db_session)
    db_session.add(
        PipelineState(
            version_id=version.id,
            flow_type="fast_fix",
            current_stage="verifikacia",
            current_actor="auditor",
            status="agent_working",
            next_action="Agent 'auditor' pracuje na fáze 'verifikacia'.",
        )
    )
    db_session.flush()
    monkeypatch.setattr(runner._slots, "_active", 1)
    deploy_progress.zacni(tmp_path / "inbox")
    try:
        assert health.busy(db_session) == {
            "agents_working": 1,
            "poradca_answering": 1,
            "deploys_running": 1,
            "skusac_running": 0,  # DEV-998 — its own test: test_DEV998_a_cockpit_deploy_does_not_cut_skusac_off.py
            # DEV-1333 — their own tests: test_an_update_of_nsv_is_announced.py
            "verifikacia_running": 0,
            "skusac_paused": 0,
            "verifikacia_paused": 0,
            "update_paused": False,
        }
    finally:
        deploy_progress.skonci(tmp_path / "inbox")
    monkeypatch.setattr(runner._slots, "_active", 0)

    assert health.busy(db_session)["deploys_running"] == 0
    assert health.busy(db_session)["poradca_answering"] == 0


def test_the_busy_route_answers_counts_only(client, db_session, monkeypatch):
    monkeypatch.setattr(health, "busy", lambda db: {"agents_working": 0, "poradca_answering": 2, "deploys_running": 0})

    response = client.get("/health/busy")

    assert response.status_code == 200
    assert response.json() == {"agents_working": 0, "poradca_answering": 2, "deploys_running": 0}


# --- what the deploy script does with it ------------------------------------------------------------------------------


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "nex-studio-visual"
    (root / "scripts").mkdir(parents=True)
    shutil.copy2(SCRIPT, root / "scripts" / "deploy-prod.sh")
    (root / "README.md").write_text("cockpit\n", encoding="utf-8")
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "t@t.sk")
    _git(root, "config", "user.name", "T")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "release")
    return root


def _stub(bin_dir: Path, name: str, body: str) -> None:
    path = bin_dir / name
    path.write_text(f'#!/usr/bin/env bash\necho "{name} $*" >> "$STUB_LOG"\n{body}\n', encoding="utf-8")
    path.chmod(0o755)


#: A stand-in for ``curl -s -o FILE -w '%{http_code}' URL``: writes ``$BUSY_BODY`` to FILE, prints ``$BUSY_CODE``.
_CURL = """out=""
while [[ $# -gt 0 ]]; do [[ "$1" == "-o" ]] && out="$2"; shift; done
[[ -n "$out" ]] && printf '%s' "$BUSY_BODY" > "$out"
printf '%s' "$BUSY_CODE"
"""


def _wait_for_agents(repo: Path) -> None:
    """The release marks itself as one that changes how the Staviteľ runs (DEV-579)."""
    marker = repo / "docs" / "specs" / "versions" / "v9.9.9" / "WAIT_FOR_AGENTS.md"
    marker.parent.mkdir(parents=True)
    marker.write_text("Mení spôsob behu Staviteľa.\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "marked")


def _deploy(repo: Path, tmp_path: Path, *args: str, code: str = "200", body: dict | str = "") -> tuple:
    bin_dir = tmp_path / f"bin-{uuid.uuid4().hex[:6]}"
    bin_dir.mkdir()
    log = tmp_path / "calls.log"
    log.write_text("", encoding="utf-8")
    _stub(bin_dir, "gh", 'echo "completed success"')
    _stub(bin_dir, "docker", "exit 0")
    _stub(bin_dir, "curl", _CURL)
    env = {
        **os.environ,
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "STUB_LOG": str(log),
        "DOCKER_HOST": "unix:///nonexistent",
        "BUSY_CODE": code,
        "BUSY_BODY": body if isinstance(body, str) else json.dumps(body),
    }
    done = subprocess.run(
        ["bash", "scripts/deploy-prod.sh", "--dry-run", "--version", "9.9.9", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )
    return done, log.read_text(encoding="utf-8").splitlines()


#: What a cockpit from before DEV-1333 answers: it cannot pause its work.
IDLE = {"agents_working": 0, "poradca_answering": 0, "deploys_running": 0}
#: DEV-1333 — what the cockpit answers now: a pause begun (``update_paused``) or not, and what stands paused.
QUIET = {
    **IDLE,
    "skusac_running": 0,
    "verifikacia_running": 0,
    "skusac_paused": 0,
    "verifikacia_paused": 0,
    "update_paused": False,
}
PAUSED = {**QUIET, "update_paused": True}
#: The refusal that follows the question in a throwaway checkout — reaching it means the question let the deploy on.
#: Which one depends on the machine: the live compose is there on ANDROS, not in CI.
NEXT_REFUSAL = re.compile(
    r"ODMIETNUTÉ: (compose súbor \S+ neexistuje|z projektu nex-studio-visual-prod nebeží ani jeden kontajner)"
)


def test_agents_and_poradca_at_work_no_longer_stop_the_update_of_an_older_cockpit(repo, tmp_path):
    """DEV-579 — they outlive it (DEV-577) or run again (DEV-578); the script says so and goes on."""
    done, _calls = _deploy(repo, tmp_path, "all", body={**IDLE, "agents_working": 1, "poradca_answering": 1})

    assert NEXT_REFUSAL.search(done.stderr), done.stderr
    assert (
        "ℹ️  agent pracuje na 1 stavbe, Poradca odpovedá na 1 otázku — pracujú ďalej, aktualizácia ich neprerušuje "
        "(DEV-577, DEV-578)."
    ) in done.stderr


def test_a_version_that_changes_how_the_staviter_runs_waits_for_every_agent(repo, tmp_path):
    _wait_for_agents(repo)

    done, calls = _deploy(repo, tmp_path, "all", body={**IDLE, "agents_working": 1, "poradca_answering": 1})

    assert done.returncode == 1
    assert (
        "ODMIETNUTÉ: v kokpite práve beží: agent pracuje na 1 stavbe, Poradca odpovedá na 1 otázku. Verzia v9.9.9 mení "
        "spôsob behu Staviteľa (docs/specs/versions/v9.9.9/WAIT_FOR_AGENTS.md), takže reštart by to prerušil — počkaj, "
        'kým dobehne. Ak to musí byť teraz: --aj-ked-bezi "dôvod".'
    ) in done.stderr
    assert not [c for c in calls if c.startswith("docker")]


def test_the_work_in_flight_is_said_before_the_build_and_waited_for_not_refused(repo, tmp_path):
    """DEV-1333 — before the build the script only says what runs: it is paused right before the restart."""
    body = {**QUIET, "agents_working": 2, "verifikacia_running": 1, "poradca_answering": 1, "deploys_running": 2}

    done, _calls = _deploy(repo, tmp_path, "all", body={**body, "skusac_running": 1})

    assert NEXT_REFUSAL.search(done.stderr), done.stderr
    assert "ℹ️  agent pracuje na 1 stavbe — pracujú ďalej, aktualizácia ich neprerušuje (DEV-577)." in done.stderr
    assert (
        "ℹ️  beží: Poradca odpovedá na 1 otázku, 2 nasadenia, Tester UAT u 1 zákazníka, 1 Verifikácia — pred reštartom "
        "sa nové nezačne a rozbehnuté dobehne po najbližšiu hranicu; po aktualizácii pokračuje samo."
    ) in done.stderr


def test_nothing_in_flight_lets_the_deploy_go_on(repo, tmp_path):
    done, _calls = _deploy(repo, tmp_path, "all", body=IDLE)

    assert NEXT_REFUSAL.search(done.stderr), done.stderr
    assert "v kokpite práve beží" not in done.stderr


def test_a_reason_lets_it_go_on_and_is_said(repo, tmp_path):
    _wait_for_agents(repo)
    busy = {**IDLE, "deploys_running": 1}

    done, _calls = _deploy(repo, tmp_path, "--aj-ked-bezi", "Director: oprava hneď", "all", body=busy)

    assert NEXT_REFUSAL.search(done.stderr), done.stderr
    assert "nasadzujem napriek tomu, že beží: 1 nasadenie — dôvod: Director: oprava hneď" in done.stderr


def test_the_screens_alone_do_not_restart_the_backend_and_ask_nothing(repo, tmp_path):
    done, calls = _deploy(repo, tmp_path, "frontend", body={**IDLE, "agents_working": 3})

    assert NEXT_REFUSAL.search(done.stderr), done.stderr
    assert not [c for c in calls if c.startswith("curl")]


def test_a_cockpit_that_cannot_tell_is_not_taken_for_idle(repo, tmp_path):
    done, _calls = _deploy(repo, tmp_path, "all", code="500", body="Internal Server Error")

    assert done.returncode == 1
    assert "ODMIETNUTÉ: kokpit nevie povedať, či niečo beží (HTTP 500)" in done.stderr


def test_a_cockpit_from_before_the_question_is_said_and_let_go_on(repo, tmp_path):
    done, _calls = _deploy(repo, tmp_path, "all", code="404", body="Not Found")

    assert NEXT_REFUSAL.search(done.stderr), done.stderr
    assert "kokpit ešte nevie povedať, či niečo beží (stará verzia) — over ručne" in done.stderr


def test_it_asks_again_after_the_build_before_anything_live_changes():
    """The build takes minutes; work started meanwhile is asked about once more — before the live compose is rewritten,
    so a refusal leaves it naming the images that really run. Read from the script: running it that far would
    rewrite the live compose."""
    lines = SCRIPT.read_text(encoding="utf-8").splitlines()
    calls = [i for i, line in enumerate(lines) if line.strip() == "busy_check final"]
    last_build = max(i for i, line in enumerate(lines) if line.strip().startswith("docker build"))
    first_live_change = min(i for i, line in enumerate(lines) if 'cp -a "$COMPOSE"' in line or "compose -f" in line)

    assert any(last_build < i < first_live_change for i in calls)


# --- right before the restart: announced, and the running deploys waited for (DEV-579) --------------------------------

#: The busy check of the script, run on its own: running the whole script that far would rewrite the live compose.
_FINAL = """set -euo pipefail
die() { echo "ODMIETNUTÉ: $*" >&2; exit 1; }
PROJECT=nex-studio-visual-prod TARGET=all VERSION=9.9.9 FORCE_REASON="${FORCE:-}" BUSY_URL=http://127.0.0.1:9216/health/busy
eval "$(sed -n '/^# ── What a restart would cut off/,/^busy_check first$/p' "$1" | sed '$d')"
UPDATE_WAIT_CAP="${CAP:-1200}" DEPLOY_WAIT_CAP="${DEPLOY_CAP:-1800}"  # ``sleep`` is a stub: steps are counted
busy_check final
echo "busy_check returned"
[[ "${RESTART:-0}" == 1 ]] && RESTARTED=1
true
"""

#: A ``curl`` stub answering in turn: the n-th call gets the n-th body of ``$BUSY_BODIES`` (the last one repeats).
_CURL_IN_TURN = """out=""
while [[ $# -gt 0 ]]; do [[ "$1" == "-o" ]] && out="$2"; shift; done
n=$(( $(cat "$CURL_COUNT" 2>/dev/null || echo 0) + 1 )); echo "$n" > "$CURL_COUNT"
body="$(python3 -c 'import json,os,sys; b=json.loads(os.environ["BUSY_BODIES"]); \
print(json.dumps(b[min(int(sys.argv[1]),len(b))-1]))' "$n")"
printf '%s' "$body" > "$out"
printf '200'
"""


#: A ``docker`` stub for a cockpit from before DEV-1333: it has no command to pause its work, only its ``/tmp``.
OLD_DOCKER = '[[ "$*" == *backend.cli.update_pause* ]] && exit 1\nexit 0'


def _final(tmp_path: Path, bodies: list[dict], docker: str = "exit 0", **env_extra: str) -> tuple:
    bin_dir = tmp_path / f"bin-{uuid.uuid4().hex[:6]}"
    bin_dir.mkdir()
    log = tmp_path / f"calls-{uuid.uuid4().hex[:6]}.log"
    _stub(bin_dir, "docker", docker)
    _stub(bin_dir, "curl", _CURL_IN_TURN)
    _stub(bin_dir, "sleep", "exit 0")
    harness = tmp_path / "final.sh"
    harness.write_text(_FINAL, encoding="utf-8")
    env = {
        **os.environ,
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "STUB_LOG": str(log),
        "CURL_COUNT": str(tmp_path / f"count-{uuid.uuid4().hex[:6]}"),
        "BUSY_BODIES": json.dumps(bodies),
        **env_extra,
    }
    done = subprocess.run(
        ["bash", str(harness), str(SCRIPT)], capture_output=True, text=True, env=env, timeout=60, cwd=tmp_path
    )
    return done, log.read_text(encoding="utf-8").splitlines() if log.exists() else []


BACKEND = "docker exec nex-studio-visual-prod-backend-1"
PAUSE = f"{BACKEND} python -m backend.cli.update_pause begin --wait-seconds 1800"
RESUME = f"{BACKEND} python -m backend.cli.update_pause withdraw"
ANNOUNCE = f"{BACKEND} touch /tmp/nex-studio-visual-update"
WITHDRAW = f"{BACKEND} rm -f /tmp/nex-studio-visual-update"


def test_the_update_pauses_the_work_then_waits_until_all_of_it_stands_at_its_boundary(tmp_path):
    bodies = [
        {**PAUSED, "skusac_running": 2, "verifikacia_running": 1, "poradca_answering": 1, "deploys_running": 1},
        {**PAUSED, "skusac_running": 1, "skusac_paused": 1, "verifikacia_paused": 1},
        {**PAUSED, "skusac_paused": 2, "verifikacia_paused": 1, "agents_working": 3},
    ]

    done, calls = _final(tmp_path, bodies, RESTART="1")

    assert done.returncode == 0, done.stderr
    assert calls[0] == PAUSE, "paused before the first question — nothing new may start in between"
    assert len([c for c in calls if c.startswith("curl")]) == 3
    assert done.stderr.count("… čakám, kým dobehne po najbližšiu hranicu") == 2
    assert (
        "… čakám, kým dobehne po najbližšiu hranicu: Poradca odpovedá na 1 otázku, 1 nasadenie, Tester UAT u 2 "
        "zákazníkov, 1 Verifikácia (nové sa medzitým nezačne)"
    ) in done.stderr
    assert (
        "ℹ️  na hranici pozastavené: Tester UAT u 2 zákazníkov, 1 Verifikácia — po aktualizácii pokračuje samo, hotové "
        "sa neopakuje."
    ) in done.stderr
    assert "busy_check returned" in done.stdout
    assert RESUME not in calls, "the backend restarted — the new one ends the pause itself"


def test_an_update_that_does_not_restart_gives_the_paused_work_back(tmp_path):
    done, calls = _final(tmp_path, [PAUSED])

    assert done.returncode == 0, done.stderr
    assert (calls[0], calls[-1]) == (PAUSE, RESUME)


def test_work_that_does_not_reach_its_boundary_in_time_stops_the_update_without_a_restart(tmp_path):
    """Over the cap: what still runs is said, the pause withdrawn, the backend not restarted."""
    done, calls = _final(tmp_path, [{**PAUSED, "skusac_running": 1, "deploys_running": 1}], CAP="120")

    assert done.returncode == 1
    assert (
        "ODMIETNUTÉ: ani po 2 min nie je na hranici: 1 nasadenie, Tester UAT u 1 zákazníka — reštart by to prerušil. "
        "Pozastavenie som zrušil, práca pokračuje; aktualizáciu skús neskôr."
    ) in done.stderr
    assert done.stderr.count("… čakám, kým dobehne po najbližšiu hranicu") == 120 // 15
    assert calls[-1] == RESUME
    assert "busy_check returned" not in done.stdout, "nothing after the check — no restart"


def test_the_update_waits_twenty_minutes_for_a_boundary_and_thirty_for_a_deploy():
    """Director, DEV-1331: the update waits at most 20 minutes for the work to reach its boundary; a deploy to a
    customer it waits for as before DEV-1333 — a deploy a restart cut off is worse than a longer wait."""
    script = SCRIPT.read_text(encoding="utf-8")
    assert "\nUPDATE_WAIT_CAP=1200\n" in script and "\nDEPLOY_WAIT_CAP=1800\n" in script


def test_a_deploy_to_a_customer_is_waited_for_past_the_cap_of_the_boundaries(tmp_path):
    """The Tester stands at its boundary in time; the deploy runs on past the 20 minutes and ends within its 30."""
    bodies = [
        {**PAUSED, "skusac_running": 1, "deploys_running": 1},
        {**PAUSED, "skusac_paused": 1, "deploys_running": 1},
        *[{**PAUSED, "skusac_paused": 1, "deploys_running": 1}] * 4,
        {**PAUSED, "skusac_paused": 1},
    ]

    done, calls = _final(tmp_path, bodies, CAP="60", DEPLOY_CAP="120", RESTART="1")

    assert done.returncode == 0, done.stderr
    assert done.stderr.count("… čakám, kým dobehne po najbližšiu hranicu") == 6, "90 s — past the boundaries' 60"
    assert "busy_check returned" in done.stdout


def test_a_deploy_that_does_not_end_in_its_time_stops_the_update_without_a_restart(tmp_path):
    done, calls = _final(tmp_path, [{**PAUSED, "deploys_running": 1}], CAP="60", DEPLOY_CAP="120")

    assert done.returncode == 1
    assert (
        "ODMIETNUTÉ: nasadenia u zákazníkov bežia aj po 2 min (1 nasadenie) — reštart by ich prerušil. Pozastavenie "
        "som zrušil, práca pokračuje; aktualizáciu skús neskôr."
    ) in done.stderr
    assert done.stderr.count("… čakám, kým dobehne po najbližšiu hranicu") == 120 // 15
    assert calls[-1] == RESUME
    assert "busy_check returned" not in done.stdout


def test_the_pause_lasts_as_long_as_the_longest_wait(tmp_path):
    """The pause the cockpit is given covers the wait for a deploy too — it must not end before the update does."""
    done, calls = _final(tmp_path, [PAUSED], CAP="60", DEPLOY_CAP="120")

    assert calls[0] == f"{BACKEND} python -m backend.cli.update_pause begin --wait-seconds 120"


def test_a_pause_that_ended_meanwhile_is_not_taken_for_a_quiet_cockpit(tmp_path):
    """The backend restarted under the update (or the pause was withdrawn): its work goes on unpaused — no restart."""
    done, calls = _final(tmp_path, [{**PAUSED, "poradca_answering": 1}, {**QUIET, "poradca_answering": 1}])

    assert done.returncode == 1
    assert "ODMIETNUTÉ: pozastavenie práce v kokpite medzitým skončilo" in done.stderr
    assert calls[-1] == RESUME
    assert "busy_check returned" not in done.stdout


def test_a_reason_restarts_without_waiting_for_the_boundary(tmp_path):
    done, _calls = _final(tmp_path, [{**PAUSED, "skusac_running": 1}], FORCE="Director: oprava hneď", RESTART="1")

    assert done.returncode == 0, done.stderr
    assert "⚠️  nasadzujem napriek tomu, že beží: Tester UAT u 1 zákazníka — dôvod: Director: oprava hneď" in done.stderr
    assert "… čakám" not in done.stderr


# --- a cockpit from before DEV-1333: announced by its file, its deploys waited for (DEV-579) --------------------------


def test_an_older_cockpit_is_announced_then_waited_for_until_its_running_deploys_end(tmp_path):
    bodies = [{**IDLE, "deploys_running": 2}, {**IDLE, "deploys_running": 1}, {**IDLE, "agents_working": 3}]

    done, calls = _final(tmp_path, bodies, docker=OLD_DOCKER, RESTART="1")

    assert done.returncode == 0, done.stderr
    assert calls[:2] == [PAUSE, ANNOUNCE], "announced before the first question — no deploy may start in between"
    assert len([c for c in calls if c.startswith("curl")]) == 3
    assert done.stderr.count("… čakám, kým dobehne") == 2
    assert "… čakám, kým dobehne po najbližšiu hranicu: 2 nasadenia (nové sa medzitým nezačne)" in done.stderr
    assert "busy_check returned" in done.stdout
    assert WITHDRAW not in calls, "the backend restarted — the new one carries no announcement"


def test_an_update_of_an_older_cockpit_that_does_not_restart_withdraws_its_announcement(tmp_path):
    done, calls = _final(tmp_path, [IDLE], docker=OLD_DOCKER)

    assert done.returncode == 0, done.stderr
    assert (calls[1], calls[-1]) == (ANNOUNCE, WITHDRAW)


def test_deploys_of_an_older_cockpit_that_do_not_end_stop_the_update_and_withdraw_it(tmp_path):
    done, calls = _final(tmp_path, [{**IDLE, "deploys_running": 1}], docker=OLD_DOCKER, CAP="60", DEPLOY_CAP="120")

    assert done.returncode == 1
    assert (
        "ODMIETNUTÉ: nasadenia u zákazníkov bežia aj po 2 min (1 nasadenie) — reštart by ich prerušil." in done.stderr
    )
    assert done.stderr.count("… čakám, kým dobehne") == 120 // 15, "an older cockpit's deploys get their 30 minutes too"
    assert calls[-1] == WITHDRAW
    assert "busy_check returned" not in done.stdout


# --- after the restart (DEV-1333) -------------------------------------------------------------------------------------

#: The check after the restart, run on its own over the script's functions.
_AFTER = """set -euo pipefail
die() { echo "ODMIETNUTÉ: $*" >&2; exit 1; }
PROJECT=nex-studio-visual-prod TARGET=all VERSION=9.9.9 FORCE_REASON="" BUSY_URL=http://127.0.0.1:9216/health/busy
eval "$(sed -n '/^# ── What a restart would cut off/,/^busy_check first$/p' "$1" | sed '$d')"
PAUSED=1 RESTARTED=1
PAUSE_LEFT=0
pause_ended_after_restart || PAUSE_LEFT=1
echo "left=${PAUSE_LEFT}"
"""


def _after(tmp_path: Path, status: str) -> tuple:
    bin_dir = tmp_path / f"bin-{uuid.uuid4().hex[:6]}"
    bin_dir.mkdir()
    log = tmp_path / f"calls-{uuid.uuid4().hex[:6]}.log"
    _stub(bin_dir, "docker", f'[[ "$*" == *" status" ]] && echo "{status}"\nexit 0')
    harness = tmp_path / "after.sh"
    harness.write_text(_AFTER, encoding="utf-8")
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "STUB_LOG": str(log)}
    done = subprocess.run(
        ["bash", str(harness), str(SCRIPT)], capture_output=True, text=True, env=env, timeout=60, cwd=tmp_path
    )
    return done, log.read_text(encoding="utf-8").splitlines() if log.exists() else []


def test_after_the_restart_the_update_sees_that_the_paused_work_went_on(tmp_path):
    done, calls = _after(tmp_path, "none")

    assert done.returncode == 0, done.stderr
    assert "==> pozastavená práca pokračuje sama — nový backend pozastavenie ukončil" in done.stdout
    assert "left=0" in done.stdout
    assert RESUME not in calls


def test_a_pause_the_new_backend_did_not_end_is_withdrawn_and_said(tmp_path):
    done, calls = _after(tmp_path, "paused 2027-01-01T10:00:00+00:00 2027-01-01T10:30:00+00:00")

    assert "left=1" in done.stdout, "the update ends with 1"
    assert "⚠️  pozastavenie práce po reštarte neskončilo samo (paused 2027-01-01T10:00:00" in done.stderr
    assert calls[-1] == RESUME


def test_the_update_ends_by_what_the_check_after_the_restart_found():
    lines = SCRIPT.read_text(encoding="utf-8").splitlines()
    restart = next(i for i, line in enumerate(lines) if line.startswith("RESTARTED=1"))
    check = next(i for i, line in enumerate(lines) if line.strip() == "pause_ended_after_restart || PAUSE_LEFT=1")

    assert restart < check
    assert lines[-1] == 'exit "$PAUSE_LEFT"'
