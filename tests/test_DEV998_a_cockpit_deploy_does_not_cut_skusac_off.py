"""DEV-998 — a deploy of NEX Studio Visual does not cut off the runs of Tester UAT.

A run of Tester is driven by the backend's own process: a restart closes it unfinished
(``skusac_runner.interrupted``), its cards „Tester nedokončil“. ``scripts/deploy-prod.sh`` asked the cockpit what runs
before the restart (DEV-193) — agents, Poradca, deploys to customers — but Tester, added later (DEV-978, 6.0.0), was not
in the answer. Found 29.12.2026 when the Director started testing with Tester; with runs going at once (DEV-999) one
deploy would cut them all off. „Nie sú to blokujúce problémy, zatiaľ stačí len založiť tiket, budeme riešiť v
nasledujúcom balíku.“ — then „Súhlasím“ to the package 6.2.0.

A run lasts up to hours, so the update is refused, not waited for; after the announcement no new run starts.
"""

from __future__ import annotations

import re

from backend.api.routes import health
from tests.test_a_cockpit_deploy_waits_for_work_in_flight import (  # noqa: F401 — the fixture is used by name
    ANNOUNCE,
    IDLE,
    NEXT_REFUSAL,
    SCRIPT,
    WITHDRAW,
    _deploy,
    _final,
    repo,
)

REFUSED = (
    "ODMIETNUTÉ: v NEX Studio Visual práve beží Tester UAT u {n} — reštart by behy prerušil a ich karty by ostali "
    "„Tester nedokončil“. Počkaj, kým dobehnú, alebo ich zastav na stránke UAT. Ak to musí byť teraz: --aj-ked-bezi "
    '"dôvod".'
)


def test_runs_of_skusac_stop_the_deploy_before_anything_is_built(repo, tmp_path):  # noqa: F811
    done, calls = _deploy(repo, tmp_path, "all", body={**IDLE, "skusac_running": 2})

    assert done.returncode == 1
    assert REFUSED.format(n="2 zákazníkov") in done.stderr
    assert not [c for c in calls if c.startswith("docker")], "nothing built, nothing restarted"


def test_one_run_is_said_in_the_singular(repo, tmp_path):  # noqa: F811
    done, _calls = _deploy(repo, tmp_path, "all", body={**IDLE, "skusac_running": 1})

    assert REFUSED.format(n="1 zákazníka") in done.stderr


def test_a_reason_lets_it_go_on_and_is_said(repo, tmp_path):  # noqa: F811
    done, _calls = _deploy(
        repo, tmp_path, "all", "--aj-ked-bezi", "Director: oprava hneď", body={**IDLE, "skusac_running": 1}
    )

    assert NEXT_REFUSAL.search(done.stderr), done.stderr
    assert "⚠️  nasadzujem napriek tomu, že beží: Tester UAT u 1 zákazníka — dôvod: Director: oprava hneď" in done.stderr


def test_the_screens_alone_restart_no_backend_and_ask_nothing(repo, tmp_path):  # noqa: F811
    done, calls = _deploy(repo, tmp_path, "frontend", body={**IDLE, "skusac_running": 3})

    assert NEXT_REFUSAL.search(done.stderr), done.stderr
    assert not [c for c in calls if c.startswith("curl")]


def test_a_run_found_after_the_announcement_stops_the_update_and_withdraws_it(tmp_path):
    done, calls = _final(tmp_path, [{**IDLE, "skusac_running": 1}], RESTART="1")

    assert done.returncode == 1
    assert REFUSED.format(n="1 zákazníka") in done.stderr
    assert (calls[0], calls[-1]) == (ANNOUNCE, WITHDRAW)
    assert "busy_check returned" not in done.stdout


def test_the_deploy_reads_every_kind_of_work_the_cockpit_counts(db_session):
    """The rule, not a list: whatever the cockpit counts as work a restart would touch, the deploy script reads."""
    counted = set(health.busy(db_session))
    script = SCRIPT.read_text(encoding="utf-8")
    read = set(re.findall(r'"(\w+)"', script.split("busy_counts() {", 1)[1].split("\n}\n", 1)[0]))

    assert "skusac_running" in counted
    assert counted <= read, f"the cockpit counts {sorted(counted - read)}, the deploy script does not read it"
