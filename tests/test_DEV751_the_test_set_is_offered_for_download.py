"""DEV-751 — the version's test set lies beside its guide; the card names its file and the UAT tab offers it — one file
or the whole set — as the verified commit has it.

14.12.2026 the UAT test of NEX Inbox at MÁGERSTAV: 42 test documents (invoices in PDF, e-invoices, a photo) were made
by hand outside the cockpit, by Dedo, and the Director had to fetch them over VS Code. The Director: „Ako to bude do
budúcna aj ostatné projekty plánuješ robiť tak, že ty budeš pripravovať údaje pre testovanie?“ — on the proposal (the
agent prepares the set with the guide): „Súhlasím, založ tiket a pokračujeme v skúškach.“
"""

from __future__ import annotations

import io
import zipfile

from backend.db.models.projects import Project
from backend.services import uat_guide
from tests.test_delivered_tokens_statement import _as, _git, _write, project  # noqa: F401 — the fixture is used by name
from tests.test_uat_shows_what_to_try import _verified

PDF = b"%PDF-1.4\n% SKUSOBNY DOKLAD\n\xe2\xe3\xcf\xd3\n"
CARD = (
    "## Faktúra v PDF sa prečíta\n"
    "Obrazovka: Faktúry → detail faktúry\n"
    "Testovacie údaje: nová faktúra len v PDF\n"
    "Príprava: Pošli e-mailom do schránky inštalácie faktúru zo sady.\n"
    "Súbor: skuska/10-faktúra.pdf\n"
    "Kedy: od 1. 1. 2027\n"
    "1. V ľavom paneli otvor „Faktúry“.\n"
    "Očakávané: faktúra je prečítaná.\n"
    "Zákazník: rovnaké pre všetkých\n"
)


def _world(project):  # noqa: F811
    db, root, owner, v010, _v011, _d010, _d011 = project
    guide = uat_guide.relative_path("0.2.0")
    _write(root, guide, CARD)
    (root / uat_guide.test_set_dir(root, "0.2.0")).mkdir(parents=True, exist_ok=True)
    (uat_guide.test_set_dir(root, "0.2.0") / "10-faktúra.pdf").write_bytes(PDF)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "feat: 0.2.0")
    _verified(db, v010.project_id, "0.2.0", _git(root, "rev-parse", "HEAD").strip())
    # Changed after the verification — the tab offers what was verified, not the working tree.
    (uat_guide.test_set_dir(root, "0.2.0") / "10-faktúra.pdf").write_bytes(b"later")
    _as(db, owner)
    return db.get(Project, v010.project_id).slug


def test_the_card_names_its_preparation_its_file_and_its_day(client, project):  # noqa: F811
    slug = _world(project)

    (section,) = client.get(f"/api/v1/projects/{slug}/uat-guide", params={"version": "0.2.0"}).json()["sections"]

    assert section["preparation"] == ["Pošli e-mailom do schránky inštalácie faktúru zo sady."]
    assert section["files"] == ["skuska/10-faktúra.pdf"]
    assert section["available_from"] == "2027-01-01"


def test_the_file_comes_as_the_verified_commit_has_it_under_its_own_name(client, project):  # noqa: F811
    slug = _world(project)

    got = client.get(
        f"/api/v1/projects/{slug}/uat-guide/file", params={"version": "0.2.0", "path": "skuska/10-faktúra.pdf"}
    )

    assert got.status_code == 200, got.text
    assert got.content == PDF
    assert got.headers["content-type"] == "application/pdf"
    assert got.headers["content-disposition"] == "attachment; filename*=UTF-8''10-fakt%C3%BAra.pdf"


def test_the_whole_set_comes_as_one_zip(client, project):  # noqa: F811
    slug = _world(project)

    got = client.get(f"/api/v1/projects/{slug}/uat-guide/files.zip", params={"version": "0.2.0"})

    assert got.status_code == 200, got.text
    with zipfile.ZipFile(io.BytesIO(got.content)) as archive:
        assert [n for n in archive.namelist() if not n.endswith("/")] == [
            uat_guide.relative_path("0.2.0").rsplit("/", 1)[0] + "/skuska/10-faktúra.pdf"
        ]
        (name,) = [n for n in archive.namelist() if n.endswith(".pdf")]
        assert archive.read(name) == PDF


def test_nothing_outside_the_set_is_given_out(client, project):  # noqa: F811
    slug = _world(project)

    for path in ("skuska/../UAT_SKUSKA.md", "../../.env", "UAT_SKUSKA.md", "skuska/nie-je.pdf"):
        got = client.get(f"/api/v1/projects/{slug}/uat-guide/file", params={"version": "0.2.0", "path": path})
        assert got.status_code == 404, path


async def test_the_verification_refuses_a_card_whose_file_the_set_does_not_have(db_session, monkeypatch, tmp_path):
    """The verification hands the guide check the version's test set (and the screens' texts): a card naming a file
    that is not beside the guide would offer the Manažér nothing to send."""
    from backend.services import orchestrator
    from tests.test_uat_shows_what_to_try import _msgs, _verify

    version = _verify(db_session, monkeypatch, tmp_path, lambda v: {uat_guide.relative_path(v.version_number): CARD})

    await orchestrator.run_dispatch(db_session, version.id)

    verdict = [m for m in _msgs(db_session, version.id) if m.kind == "verdict"][-1]
    assert verdict.payload["verdict"] == "FAIL"
    assert (
        "chce súbor „skuska/10-faktúra.pdf“, ktorý v skúšobnej sade verzie nie je"
        in verdict.payload["findings"][-1]["text"]
    )


async def test_the_verification_lets_a_card_pass_when_its_file_is_in_the_set(db_session, monkeypatch, tmp_path):
    from backend.services import orchestrator
    from tests.test_uat_shows_what_to_try import _verify

    def files(v):
        guide = uat_guide.relative_path(v.version_number)
        return {guide: CARD, guide.rsplit("/", 1)[0] + "/skuska/10-faktúra.pdf": "%PDF skúšobný\n"}

    version = _verify(db_session, monkeypatch, tmp_path, files)

    await orchestrator.run_dispatch(db_session, version.id)

    assert orchestrator._verifikacia_passed(db_session, version.id) is True
