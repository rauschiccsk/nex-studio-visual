"""The approved database schema of a project — written by the agent in Návrh, approved by Ri, published to the
Knowledge Base by the cockpit (DEV-7).

``icc/SCHEMA_GOVERNANCE.md`` makes ``projects/<slug>/DATABASE_SCHEMAS.md`` in the Knowledge Base the single source
of truth for a project's database and gives its approval to Ri alone. The cockpit honoured neither: 02.10.2026 the
dedo-home schema was approved in a free-text answer and copied into the Knowledge Base by Dedo from a terminal, and
on 09.10.2026 the NEX Inbox document still described v0.1.0 (14.05.2026) while the app ran 25 migrations.

The flow this module serves:

* the agent writes the WHOLE target schema of the version next to the design document (never a delta — so a
  project whose Knowledge Base lags behind catches up on its next approval);
* :func:`compare` says whether that document differs from the Knowledge Base — the gate and the screen read it;
* only a user with :data:`APPROVER_ROLE` may approve a difference;
* :class:`KnowledgeBaseSchemaPublisher` writes the document and the project's rows, commits exactly those
  files and sends the commit to GitHub (DEV-94). The agent keeps the Knowledge Base read-only (Director,
  23.08.2026) — the cockpit server writes it.
"""

from __future__ import annotations

import difflib
import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from backend.config.settings import settings
from backend.services import kb_git, kb_owner

#: The schema document's name — in the version's spec folder and in the Knowledge Base alike.
SCHEMA_FILENAME = "DATABASE_SCHEMAS.md"

#: ``SCHEMA_GOVERNANCE.md``: „Výlučne Ri … Ha a Shu nemajú oprávnenie schvaľovať zmeny databázovej štruktúry."
APPROVER_ROLE = "ri"

#: Where a generated app keeps its migrations — a project with any of them has a database.
MIGRATION_DIRS = ("backend/alembic/versions",)

GOVERNANCE_REL = "icc/SCHEMA_GOVERNANCE.md"
INDEX_REL = "projects/INDEX.md"

#: The table in ``SCHEMA_GOVERNANCE.md`` that lists every project's schema document.
_GOVERNANCE_HEADING = "## Kde sú schémy"
#: The table in ``projects/INDEX.md`` that lists the projects living in ``/opt/projects``.
_INDEX_HEADING = "## Active"

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")

#: The longest project description that goes into the project index — one line of a table.
_INDEX_DESCRIPTION_MAX = 200


def kb_root() -> Path:
    """The Knowledge Base the cockpit publishes into. A function, so the test suite can point it elsewhere."""
    return Path(settings.knowledge_base_path)


def kb_schema_rel(slug: str) -> str:
    return f"projects/{slug}/{SCHEMA_FILENAME}"


def _normalized(text: str) -> list[str]:
    return [line.rstrip() for line in text.replace("\r\n", "\n").strip("\n").split("\n")] if text.strip() else []


#: DEV-444: the lines of a schema document that ARE the structure — headings, table rows, list items (keys, checks,
#: indexes, triggers) and lines of code blocks. Paragraphs of prose are its description.
_STRUCTURE_LINE = re.compile(r"^\s*(#|\||[-*+] |\d+\. )")


def _structural(text: str) -> list[str]:
    """DEV-444 — the structure a schema document describes, without its description.

    20.11.2026 Orthodox Hermenia 0.2.0: only the introduction of ``DATABASE_SCHEMAS.md`` changed (the template's
    version and migrations named in it), yet the cockpit said „Návrh mení štruktúru databázy … pribúda 13 a ubúda 2
    riadkov“ and asked Ri to approve. Compared is what follows the introduction (from the first second-level heading)
    and of it only headings, table rows, list items and code — a sentence of prose changes no table."""
    lines = _normalized(text)
    start = next((i for i, line in enumerate(lines) if line.startswith("## ")), len(lines))
    kept: list[str] = []
    in_code = False
    for line in lines[start:]:
        if line.lstrip().startswith("```"):
            in_code = not in_code
            kept.append(line)
        elif in_code or (line.strip() and _STRUCTURE_LINE.match(line)):
            kept.append(line)
    return kept


@dataclass(frozen=True)
class SchemaComparison:
    """The version's schema document against the approved one in the Knowledge Base."""

    #: The version's document, or ``None`` when the agent has not written one.
    version_doc: Optional[str]
    #: The approved document in the Knowledge Base, or ``None`` before the project's first approval.
    kb_doc: Optional[str]
    added_lines: int = 0
    removed_lines: int = 0

    @property
    def changes(self) -> bool:
        """The version asks for a schema Ri has not approved yet."""
        # DEV-444: the structure, not its description — a changed sentence of prose asks no approval.
        return self.version_doc is not None and _structural(self.version_doc) != _structural(self.kb_doc or "")


def _read(path: Path) -> Optional[str]:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None


def compare(project_dir: Path, version_rel: str, kb: Path, slug: str) -> SchemaComparison:
    """Compare the version's schema document (``project_dir/version_rel``) with the Knowledge Base one."""
    version_doc = _read(Path(project_dir) / version_rel)
    kb_doc = _read(Path(kb) / kb_schema_rel(slug)) if _SLUG_RE.match(slug) else None
    if version_doc is None:
        return SchemaComparison(version_doc=None, kb_doc=kb_doc)
    added = removed = 0
    for line in difflib.ndiff(_structural(kb_doc or ""), _structural(version_doc)):
        if line.startswith("+ "):
            added += 1
        elif line.startswith("- "):
            removed += 1
    return SchemaComparison(version_doc=version_doc, kb_doc=kb_doc, added_lines=added, removed_lines=removed)


def project_has_database(project_dir: Path, kb: Path, slug: str) -> bool:
    """Does the project already have a database — an approved schema, or migrations in its code?

    A NEW project has neither while it is being designed; whether it needs one is then the Auditor's question
    (the upfront review checks the design against the schema document)."""
    if _SLUG_RE.match(slug) and (Path(kb) / kb_schema_rel(slug)).is_file():
        return True
    for rel in MIGRATION_DIRS:
        folder = Path(project_dir) / rel
        if folder.is_dir() and any(p.suffix == ".py" and p.name != "__init__.py" for p in folder.iterdir()):
            return True
    return False


def may_approve(role: Optional[str]) -> bool:
    return role == APPROVER_ROLE


# ── publishing into the Knowledge Base ─────────────────────────────────────────────────────────────────────────


class SchemaPublishRefused(Exception):
    """The Knowledge Base was not written — the message says why, in words the Manažér can act on."""


@dataclass(frozen=True)
class PublishResult:
    #: The new Knowledge Base commit, or ``None`` when it already held exactly this schema and both rows.
    commit: Optional[str]
    kb_path: str
    changed: list[str] = field(default_factory=list)
    #: Why the Knowledge Base did not reach GitHub, or ``None`` when GitHub holds it (DEV-94).
    unpublished: Optional[str] = None


@contextmanager
def _refused_in_these_words() -> Iterator[None]:
    """A git refusal as this module's refusal — repeating the approval is what the manager can do."""
    try:
        yield
    except kb_git.Moved as exc:
        raise SchemaPublishRefused("Znalostná báza sa práve menila — schválenie skús ešte raz.") from exc
    except kb_git.Refused as exc:
        raise SchemaPublishRefused(str(exc)) from exc


def _table_end(lines: list[str], heading: str) -> Optional[int]:
    """Index just past the last row of the first table under the heading starting with ``heading``."""
    start = next((i for i, line in enumerate(lines) if line.startswith(heading)), None)
    if start is None:
        return None
    end = None
    for i in range(start + 1, len(lines)):
        if lines[i].startswith("## "):
            break
        if lines[i].startswith("|"):
            end = i + 1
        elif end is not None:
            break
    return end


def _with_row(text: str, heading: str, row: str, present: str, label: str) -> str:
    """``text`` with ``row`` appended to the table under ``heading`` — unchanged when ``present`` is already in it."""
    if present in text:
        return text
    lines = text.split("\n")
    end = _table_end(lines, heading)
    if end is None:
        raise SchemaPublishRefused(
            f"V Znalostnej báze sa v {label} nenašla tabuľka „{heading.lstrip('# ')}“ — riadok projektu by sa "
            "zapísal naslepo, preto sa nezapísalo nič."
        )
    return "\n".join([*lines[:end], row, *lines[end:]])


def _one_line(text: str, fallback: str) -> str:
    first = next((line.strip() for line in (text or "").splitlines() if line.strip()), "") or fallback
    first = first.replace("|", "/")
    return first if len(first) <= _INDEX_DESCRIPTION_MAX else first[: _INDEX_DESCRIPTION_MAX - 1].rstrip() + "…"


class KnowledgeBaseSchemaPublisher:
    """The narrow door through which the cockpit writes an approved schema into the Knowledge Base.

    Three fixed targets and nothing else: the project's schema document and the project's row in the governance
    table and in the project index. The commit is built on a private index from the committed versions of those
    files, so somebody's uncommitted work — in other files or inside a file that gets a row — is never committed;
    it stays in the working tree as it was. The schema document itself is refused rather than written over an
    edit. The commit then goes to GitHub; when it cannot, the result says why (:mod:`backend.services.kb_git`).
    """

    def __init__(self, base_path: Path | str) -> None:
        self._root = Path(base_path).resolve()

    def publish(
        self,
        *,
        slug: str,
        project_name: str,
        description: str,
        source_path: str,
        content: str,
        version_number: str,
        approved_by: str,
    ) -> PublishResult:
        if not _SLUG_RE.match(slug or ""):
            raise SchemaPublishRefused(
                f"Meno projektu „{slug}“ nezodpovedá pravidlu — do Znalostnej bázy sa nezapísalo nič."
            )
        if not (self._root / ".git").exists():
            raise SchemaPublishRefused("Znalostná báza nie je git úložisko — schéma sa nedá uložiť s históriou.")
        schema_rel = kb_schema_rel(slug)
        for rel in (schema_rel, GOVERNANCE_REL, INDEX_REL):
            target = (self._root / rel).resolve()
            if not target.is_relative_to(self._root):
                raise SchemaPublishRefused(f"Cesta {rel} vedie mimo Znalostnej bázy — nezapísalo sa nič.")

        document = content.replace("\r\n", "\n").strip("\n") + "\n"
        head_doc = self._committed(schema_rel)
        if (_read(self._root / schema_rel) or None) != head_doc:
            raise SchemaPublishRefused(
                f"Dokument {schema_rel} má v Znalostnej báze neuložené zmeny — NEX Studio Visual ho neprepíše. Treba "
                "ich najprv uložiť alebo vrátiť."
            )

        governance_row = f"| {project_name} | `{schema_rel}` |"
        index_row = f"| **{slug}** | `{source_path}` | {_one_line(description, project_name)} |"
        rows = {
            GOVERNANCE_REL: (_GOVERNANCE_HEADING, governance_row, f"`{schema_rel}`", GOVERNANCE_REL),
            INDEX_REL: (_INDEX_HEADING, index_row, f"| **{slug}** |", INDEX_REL),
        }
        committed: dict[str, str] = {}
        on_disk: dict[str, str] = {}
        if _normalized(head_doc or "") != _normalized(document):
            committed[schema_rel] = document
            on_disk[schema_rel] = document
        for rel, (heading, row, present, label) in rows.items():
            head_text = self._committed(rel)
            if head_text is None:
                raise SchemaPublishRefused(f"V Znalostnej báze chýba {rel} — riadok projektu nie je kam zapísať.")
            new_head = _with_row(head_text, heading, row, present, label)
            if new_head != head_text:
                committed[rel] = new_head
                work_text = _read(self._root / rel)
                on_disk[rel] = _with_row(work_text, heading, row, present, label) if work_text is not None else new_head

        if not committed:
            return PublishResult(commit=None, kb_path=schema_rel, unpublished=kb_git.publish(self._root))

        with _refused_in_these_words():
            commit = kb_git.commit_files(
                self._root,
                committed,
                f"docs({slug}): schválená štruktúra databázy v{version_number} — schválil {approved_by} "
                "v NEX Studio Visual",
            )
        for rel, text in on_disk.items():
            self._write(rel, text)

        for rel, text in committed.items():
            if self._committed(rel) != text:
                raise SchemaPublishRefused(f"Po zápise sa {rel} v Znalostnej báze nezhoduje so schválenou podobou.")
        if _read(self._root / schema_rel) != (on_disk.get(schema_rel) or head_doc):
            raise SchemaPublishRefused(f"Po zápise sa {schema_rel} na disku nezhoduje so schválenou podobou.")
        return PublishResult(
            commit=commit, kb_path=schema_rel, changed=sorted(committed), unpublished=kb_git.publish(self._root)
        )

    # ── git plumbing ──────────────────────────────────────────────────────────────────────────────────────────

    def _committed(self, rel: str) -> Optional[str]:
        with _refused_in_these_words():
            return kb_git.committed(self._root, rel)

    def _write(self, rel: str, text: str) -> None:
        kb_owner.write_text(self._root, self._root / rel, text)
