"""DEV-699 — the standing tells when each open version was founded, so the strip „Rozpracované“ keeps that order.

09.12.2026 the Director: „V kokpite máme v hornej lište rozpracované projekty. Systém automaticky posúva záložky podľa
ich stavu. Mňa to mýli, preto nech zostáva v takom poradí v akom boli vytvorené.“
"""

from __future__ import annotations

from backend.db.models.foundation import User
from backend.db.models.projects import Project
from backend.db.models.versions import Version
from backend.services import standing
from tests.test_orchestrator_v2_consultation import _seed_consultation


def test_an_open_version_says_when_it_was_founded(db_session):
    version = _seed_consultation(db_session)
    project = db_session.get(Project, version.project_id)
    owner = db_session.get(User, project.created_by)
    mine = next(p for p in standing.project_standing(db_session, owner) if p.project_id == project.id)

    founded = db_session.get(Version, version.id).created_at
    assert [v.created_at for v in mine.open_versions] == [founded]
