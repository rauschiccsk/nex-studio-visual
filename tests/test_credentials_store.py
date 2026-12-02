"""DEV-607 — the store of the customers' secrets has no door of its own; its rules stay guarded at the store.

02.12.2026 the Director on „Prístupy“: „…ja vôbec nepoužívam, načo tam je, načo používať, a vôbec či potrebujeme, ja
evidujem všetky prístupové údaje v Bitwarden.“ Nobody had founded an entry there; all 11 entries of the store were the
customers' secrets (5 initial admin passwords, 6 files of secret settings) — and every one of the 8 active accounts,
all of role ri, could read them as text on that page, change and delete them, while at the customer only the
Administrator may reveal them (DEV-437). The page and /api/v1/credentials went; the store stays for the customers'
secrets (entered at the customer, read by the deploy, kept out of Poradca's answers). On the fix: „Súhlasím“.

The rules of the store (§13 of the ICC codex: file 0600, folder 0700, no path out of the store) were guarded through
the page's routes (test_credentials_router.py); they are guarded here at the service the customers use.
"""

from __future__ import annotations

import os
from datetime import timedelta

import pytest
from sqlalchemy import update

from backend.core.errors import ConflictError, NotFoundError
from backend.db.models.credentials import Credential
from backend.main import app
from backend.schemas.credentials import CredentialCreate
from backend.services import credentials as store


@pytest.fixture()
def credentials_root(tmp_path, monkeypatch):
    """Point settings at a tmp credentials store; return the path."""
    from backend.config.settings import settings

    root = tmp_path / "credentials"
    monkeypatch.setattr(settings, "credentials_storage_path", str(root))
    return root


def _new(db, filename: str, content: str = "x", title: str = "T") -> Credential:
    return store.create(db, CredentialCreate(title=title, filename=filename, content=content))


def test_nex_studio_visual_has_no_route_into_the_store():
    """Nothing but the customer's row reaches the secrets — no list, no content, no edit, no delete of its own."""
    paths = sorted({getattr(route, "path", "") for route in app.routes})

    assert len(paths) > 100
    assert [p for p in paths if "credential" in p] == []


class TestTheStoreKeepsItsFiles:
    def test_create_writes_file_and_row_0600(self, db_session, credentials_root):
        cred = _new(db_session, "AWS.md", "# AWS\nkey=xyz", title="AWS keys")

        target = credentials_root / "AWS.md"
        assert (cred.title, cred.file_path.endswith("/AWS.md")) == ("AWS keys", True)
        assert target.read_text(encoding="utf-8") == "# AWS\nkey=xyz"
        assert (target.stat().st_mode & 0o777) == 0o600
        assert cred.id in [c.id for c in store.list_credentials(db_session)]

    def test_content_round_trips_and_stays_0600(self, db_session, credentials_root):
        cred = _new(db_session, "T3.md", "old")

        assert (
            store.read_content(db_session, cred.id).content,
            store.read_content(db_session, cred.id).size_bytes,
        ) == (
            "old",
            3,
        )
        store.write_content(db_session, cred.id, "new content")

        target = credentials_root / "T3.md"
        assert target.read_text(encoding="utf-8") == "new content"
        assert (target.stat().st_mode & 0o777) == 0o600

    def test_a_new_content_stamps_the_time_of_the_change(self, db_session, credentials_root):
        """DEV-317 — a new content is a change of the entry. The row is set a day back first; inside one test
        transaction now() is the same instant as the create."""
        cred = _new(db_session, "T4.md", "old")
        db_session.execute(
            update(Credential)
            .where(Credential.id == cred.id)
            .values(updated_at=Credential.updated_at - timedelta(days=1))
        )
        db_session.expire_all()
        before = store.get_by_id(db_session, cred.id).updated_at

        store.write_content(db_session, cred.id, "new content")
        db_session.expire_all()

        assert store.get_by_id(db_session, cred.id).updated_at > before

    def test_delete_removes_row_and_file(self, db_session, credentials_root):
        cred = _new(db_session, "T5.md")
        assert (credentials_root / "T5.md").is_file()

        store.delete(db_session, cred.id)

        assert not (credentials_root / "T5.md").exists()
        assert cred.id not in [c.id for c in store.list_credentials(db_session)]

    def test_store_dir_auto_created_with_0700(self, db_session, credentials_root):
        assert not credentials_root.exists()

        _new(db_session, "X.md")

        assert credentials_root.is_dir()
        assert (credentials_root.stat().st_mode & 0o777) == 0o700


class TestTheStoreRefuses:
    def test_an_existing_filename(self, db_session, credentials_root):
        _new(db_session, "DUP.md")

        with pytest.raises(ConflictError):
            _new(db_session, "DUP.md", "y")

    def test_a_filename_with_a_slash(self, db_session, credentials_root):
        with pytest.raises(ValueError):
            _new(db_session, "../etc/passwd")
        assert not (credentials_root.parent / "etc").exists()

    def test_a_file_missing_on_disk(self, db_session, credentials_root):
        cred = _new(db_session, "T6.md")
        os.unlink(credentials_root / "T6.md")

        with pytest.raises((FileNotFoundError, NotFoundError)):
            store.read_content(db_session, cred.id)

    def test_an_oversize_content(self, db_session, credentials_root, monkeypatch):
        from backend.config.settings import settings

        monkeypatch.setattr(settings, "credentials_content_max_bytes", 50)
        cred = _new(db_session, "T7.md", "ok")

        with pytest.raises(ValueError):
            store.write_content(db_session, cred.id, "x" * 100)
        assert (credentials_root / "T7.md").read_text(encoding="utf-8") == "ok"

    def test_a_symlink_out_of_the_store(self, db_session, credentials_root, tmp_path):
        cred = _new(db_session, "T8.md")
        target = credentials_root / "T8.md"
        target.unlink()
        outside = tmp_path / "outside.md"
        outside.write_text("escape", encoding="utf-8")
        target.symlink_to(outside)

        with pytest.raises(ValueError):
            store.read_content(db_session, cred.id)
