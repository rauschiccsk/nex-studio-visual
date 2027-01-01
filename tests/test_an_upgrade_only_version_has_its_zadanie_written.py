"""DEV-440 — a version that only upgrades the frame's libraries gets its Zadanie written by the cockpit.

20.11.2026, Orthodox Hermenia: the Manažér accepted „Povýšiť na v0.17.0“ on the „Nová verzia“ page; the task of the
version was plain — only the upgrade — yet the cockpit waited for a free-text Zadanie. Director: „keď robím len
povýšenie a nič iné a schválim to tak aby som ešte nemusel niečo dopisovať do zadania, veď úloha je jasná“. The cockpit
reads what rose since the previous finished version and the change notes in between (the same reading the Príprava
gets, DEV-354) and writes the Zadanie from them; without an upgrade it writes nothing.
"""

from __future__ import annotations

import uuid
from pathlib import Path

from backend.db.models.foundation import User
from backend.db.models.projects import Project
from backend.services import delivery_statement, library_offers, library_upgrades, nexshared
from tests import founding
from tests.test_the_priprava_hears_what_an_upgrade_brought import _notes, _repo


def _brief(repo: Path) -> str | None:
    return library_upgrades.founding_brief(library_upgrades.upgrades(repo, [("tag", "1.0.0")], changelog=_notes))


def test_the_zadanie_names_what_rose_takes_in_the_tickets_and_carries_the_changes_between(tmp_path):
    """DEV-498 — the Zadanie never excludes other work: tickets go into a version after it is founded (DEV-492) and the
    Staviteľ gets them with it. 22.11.2026 „Žiadna iná zmena … nepatrí“ stood against three tickets of Orthodox
    Hermenia 1.2.0; the Director: „dopisovanie čísla tiketov z mojej strany je nezmyseľná práca.“"""
    text = _brief(_repo(tmp_path / "p"))

    assert text is not None
    assert text.startswith("# Povýšenie knižníc rámu aplikácie\n\nVerzia prináša povýšenie, ktoré Manažér prijal")
    assert "- šablóna aplikácie nex-app-kit: z v0.9.0 na v0.11.2\n- nex-shared: z v0.29.0 na v0.35.0" in text
    assert (
        "Tikety, ktoré Manažér do verzie zaradí, sú tiež jej súčasťou — Staviteľ ich dostane v Príprave spolu s týmto "
        "zadaním." in text
    )
    assert "Žiadna iná zmena" not in text and "len povýšenie" not in text, "nothing that excludes the tickets"
    assert "migrácia kit_0002 ruší jedinečnosť e-mailu" in text and "nové tlačidlá" in text
    assert "budúca verzia" not in text and "už bolo" not in text, "only the changes between the two releases"
    assert "## Hotové, keď" in text


def test_a_version_without_an_upgrade_gets_no_written_zadanie(tmp_path):
    repo = _repo(tmp_path / "p", before=("0.11.2", "0.35.0"), now=("0.11.2", "0.35.0"))

    assert _brief(repo) is None


def _project(db, source_path: Path) -> Project:
    s = uuid.uuid4().hex[:8]
    user = User(username=f"up_{s}", email=f"up_{s}@t.local", password_hash="x", role="ri")
    db.add(user)
    db.flush()
    project = Project(
        name=f"U{s}",
        slug=f"u-{s}",
        type="standard",
        auth_mode="password",
        description="upgrade only",
        created_by=user.id,
        source_path=str(source_path),
        template="nsv-standard",
    )
    db.add(project)
    db.flush()
    _as(user)
    return project


def _as(user: User) -> None:
    from backend.core.security import get_current_user
    from backend.main import app

    app.dependency_overrides[get_current_user] = lambda: user


def _zadanie(client, founded) -> str:
    assert founded.status_code == 201, founded.text
    answer = client.get(f"/api/v1/versions/{founded.json()['id']}/zadanie")
    assert answer.status_code == 200, answer.text
    return answer.json()["content"]


def test_the_founded_version_gets_the_written_zadanie_for_its_number(client, db_session, tmp_path, monkeypatch):
    """DEV-1329: the founding writes it — the upgrade the checkout already carries, nothing more offered."""
    project = _project(db_session, _repo(tmp_path / "p"))
    asked: list[str] = []

    def plan(_db, version):
        asked.append(version.version_number)
        return [("tag", "1.0.0")]

    monkeypatch.setattr(delivery_statement, "base_plan", plan)
    monkeypatch.setattr(nexshared, "fetch_changelog", _notes)
    monkeypatch.setattr(library_offers, "offered", lambda _project: [])

    text = _zadanie(client, founding.found(client, project.id, number="1.1.0"))

    assert asked == ["1.1.0"], "the base is the finished version before the one being founded"
    assert text.startswith("# Povýšenie knižníc rámu aplikácie")
    assert "z v0.9.0 na v0.11.2" in text


def test_the_persons_zadanie_is_not_replaced_by_the_written_one(client, db_session, tmp_path, monkeypatch):
    project = _project(db_session, _repo(tmp_path / "p"))
    monkeypatch.setattr(delivery_statement, "base_plan", lambda _db, _version: [("tag", "1.0.0")])
    monkeypatch.setattr(nexshared, "fetch_changelog", _notes)
    monkeypatch.setattr(library_offers, "offered", lambda _project: [])

    text = _zadanie(client, founding.found(client, project.id, number="1.1.0", intent="Nový prehľad faktúr."))

    assert text.strip() == "Nový prehľad faktúr."
