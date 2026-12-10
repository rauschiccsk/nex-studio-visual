"""The Projektant's tools in a new idea (Nápady, DEV-318, ``docs/specs/ideas.md`` §4.3).

An idea belongs to no project, so none of the project's tools fit it. The Projektant reads here what helps shape a new
project: the Knowledge Base (by the rights of the person asking), every project of the cockpit, their documentation
(not code, not data), what the cockpit can found and a project's Zásobník — read from the sources the screens read.

DEV-345: every project, whoever it belongs to — until 10.11.2026 only the projects of the person asking. Director: „Pri
návrhu často potrebujem odkázať sa na riešenie, ktoré sme robili v inom projekte, a kvôli tomu, aby projektant to
pozrel nechcem zbytočne presúvať projekty medzi manažérmi.“ For everyone in Nápady: „Áno“. Reading only; the screens
keep the owner rule (``authz``). DEV-413: the overview and the documentation reach the project's Poradca too
(:func:`project_documentation_tools`) — the rest of what it reads stays its own project's.
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Optional
from uuid import UUID

from sqlalchemy import select

from backend.core import authz
from backend.db.models.customers import Customer
from backend.db.models.foundation import User
from backend.db.models.projects import Project
from backend.db.models.versions import Version
from backend.db.session import SessionLocal
from backend.services import doc_ages, project_docs
from backend.services.poradca.mcp_server import Tool, ToolError
from backend.services.poradca.tools import PoradcaTools, _schema, knowledge_tools, latest_finished_number

#: The most projects one overview lists — far more than the cockpit has; a longer list is cut with a sentence.
_PROJECTS_MAX = 200
#: The most documents one listing names, and the most characters of one document.
_DOC_CHARS = 60_000
#: What of a project is its documentation — never its code.


class IdeaTools:
    """Tools of one question in a new idea — bound to the person asking, never to a project."""

    def __init__(self, *, user_id: UUID) -> None:
        self.user_id = user_id

    def _user(self, db) -> User:
        user = db.get(User, self.user_id)
        if user is None:
            raise ToolError("Človek, ktorý sa pýta, už v NEX Studio Visual nie je.")
        return user

    def _project(self, db, slug: object) -> Project:
        """The project by its slug — any project of the cockpit, whoever it belongs to (DEV-345)."""
        if not isinstance(slug, str) or not slug.strip():
            raise ToolError("Zadaj slug projektu, ako ho vrátil nástroj projekty.")
        project = db.execute(select(Project).where(Project.slug == slug.strip())).scalar_one_or_none()
        if project is None:
            raise ToolError(f"Projekt „{slug}“ v NEX Studio Visual nie je.")
        self._user(db)  # the person asking is still in the cockpit
        return project

    async def projekty(self, args: dict) -> str:
        """Every project of the cockpit, with what a new idea is compared with and who manages it (DEV-345)."""
        from backend.services import project as project_service

        with SessionLocal() as db:
            self._user(db)
            rows = project_service.list_projects(db, created_by=None, limit=_PROJECTS_MAX, offset=0)
            if not rows:
                return "V NEX Studio Visual nie je žiadny projekt."
            lines = [f"Projekty NEX Studio Visual ({len(rows)}):"]
            for p in rows:
                customers = db.execute(
                    select(Customer.name).where(Customer.project_id == p.id).order_by(Customer.name)
                ).scalars()
                versions = db.execute(
                    select(Version.version_number).where(Version.project_id == p.id).order_by(Version.created_at)
                ).scalars()
                manager = db.get(User, authz.project_owner_id(p))
                lines.append(
                    f"- {p.name} ({p.slug}) — manažér: {_person(manager)}; typ {p.type}, prihlásenie {p.auth_mode}, "
                    f"šablóna {p.template or 'žiadna'}, stav {p.status}; "
                    f"zákazníci: {', '.join(customers) or 'žiadny'}; verzie: {', '.join(versions) or 'žiadna'}; "
                    f"opis: {' '.join((p.description or '').split()) or '—'}"
                )
            if len(rows) == _PROJECTS_MAX:
                lines.append(f"(zoznam má najviac {_PROJECTS_MAX} projektov)")
            return "\n".join(lines)

    async def dokumentacia_projektu(self, args: dict) -> str:
        """A project's documentation — the list of its documents, or one of them; never its code."""
        from backend.services.claude_agent import PROJECTS_ROOT

        with SessionLocal() as db:
            project = self._project(db, args.get("projekt"))
            root = os.path.realpath(PROJECTS_ROOT / project.slug)
            slug, latest = project.slug, latest_finished_number(db, project.id)
        wanted = args.get("cesta")
        if not wanted:
            # DEV-359: every document with the date of its last change — git, off the main loop.
            return await asyncio.to_thread(doc_ages.listing, root, slug, latest)
        return _read_doc(root, str(wanted))

    async def moznosti_zalozenia(self, args: dict) -> str:
        """What the cockpit can found — the very options the form Nový projekt reads (``/projects/create-presets``)."""
        from backend.api.routes.projects import get_create_presets

        with SessionLocal() as db:
            presets = get_create_presets(db)
        templates = "; ".join(f"{t.id} — {t.label}" for t in presets.templates) or "žiadna"
        web = "áno" if presets.web_available else f"nie — {presets.web_note}"
        return "\n".join(
            [
                "Čo NEX Studio Visual pri založení projektu vie (tie isté možnosti ako formulár Nový projekt):",
                "- typ: standard (jeden frontend); web (administrácia a verejný web na jednom backende) — "
                f"dostupný: {web}",
                "- prihlásenie: password (meno a heslo); token (aplikáciu spúšťa NEX Manager)",
                f"- šablóny aplikácií: {templates}; predvolená: {presets.default_template or 'žiadna'} — šablóna "
                "len pre typ standard",
                "- jazyky aplikácie (len so šablónou; hlavný prvý, každý človek si potom vyberie svoj): "
                + "; ".join(f"{lang.code} — {lang.label}" for lang in presets.languages)
                + f"; predvolené: {', '.join(presets.default_languages)}",
                "- porty pridelí NEX Studio Visual z evidencie stroja; zákazníka zapíše človek po založení na "
                "obrazovke Zákazníci",
            ]
        )

    async def tikety_projektu(self, args: dict) -> str:
        """A project's open Plane tickets (DEV-455: the Zásobník is gone, the tickets are the one list of work) —
        read by the same tool Poradca has inside the project."""
        with SessionLocal() as db:
            project = self._project(db, args.get("projekt"))
            project_id = project.id
        return await PoradcaTools(project_id=project_id, version_id=None, user_id=self.user_id).plane_tikety({})


def _person(user: Optional[User]) -> str:
    if user is None:
        return "—"
    return " ".join(p for p in (user.first_name, user.last_name) if p) or user.username


def _read_doc(root: str, wanted: str) -> str:
    # DEV-413: what a project's documentation is, is one rule — the Staviteľ's copy is made by it too.
    found = project_docs.document_path(root, wanted)
    if found is None:
        raise ToolError("Čítam len dokumentáciu projektu — súbory .md v docs/ a README.md, nie kód.")
    full, rel = found
    if project_docs.readable(root, wanted) is None:
        raise ToolError(f"Dokument {rel} v projekte nie je.")
    text: Optional[str] = None
    try:
        text = Path(full).read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise ToolError(f"Dokument {rel} sa nedá prečítať.") from exc
    if len(text) > _DOC_CHARS:
        text = text[:_DOC_CHARS] + "\n… (skrátené)"
    return text


_PROJEKT = {"projekt": {"type": "string", "description": "Slug projektu, ako ho vrátil nástroj projekty."}}


def project_documentation_tools(*, user_id: UUID, why: str) -> list[Tool]:
    """Every project of the cockpit and its documentation — the Projektant's pair, and since DEV-413 the project
    Poradca's too: a project that stands on another one is advised from that one's documentation, not from a file the
    Manažér is sent to fetch. ``why`` ends the overview's description: what the agent compares the projects with."""
    t = IdeaTools(user_id=user_id)
    return [
        Tool(
            "projekty",
            "Všetky projekty NEX Studio Visual, bez ohľadu na to, komu patria: meno, slug, manažér, typ, prihlásenie, "
            f"šablóna, stav, zákazníci, verzie a opis — {why}",
            _schema(),
            t.projekty,
            lambda a: "projekty NEX Studio Visual",
        ),
        Tool(
            "dokumentacia_projektu",
            "Dokumentácia projektu (súbory .md v docs/ a README.md, nie kód): bez cesty zoznam dokumentov, s cestou "
            "jeden dokument.",
            _schema(
                {**_PROJEKT, "cesta": {"type": "string", "description": "Cesta dokumentu zo zoznamu."}}, ["projekt"]
            ),
            t.dokumentacia_projektu,
            lambda a: f"{a.get('projekt', '')}/{a.get('cesta') or 'zoznam'}",
        ),
    ]


def build_idea_tools(*, user_id: UUID, conversation_id: Optional[UUID] = None) -> list[Tool]:
    """Tools of one question in a new idea. The agent reads the descriptions — they say what each returns."""
    from backend.services.poradca.tools import dedo_question_tool

    t = IdeaTools(user_id=user_id)
    projekt = _PROJEKT
    return [
        # DEV-714: the Projektant asks Dedo directly — the Manažér copies nothing.
        *([dedo_question_tool(conversation_id, "projektant")] if conversation_id is not None else []),
        *knowledge_tools(PoradcaTools(project_id=None, version_id=None, user_id=user_id)),
        *project_documentation_tools(user_id=user_id, why="aby si nový nápad porovnal s tým, čo už máme."),
        Tool(
            "moznosti_zalozenia",
            "Čo NEX Studio Visual pri založení projektu vie: typy, prihlásenie a šablóny aplikácií — tie isté možnosti "
            "ako formulár Nový projekt.",
            _schema(),
            t.moznosti_zalozenia,
            lambda a: "formulár Nový projekt",
        ),
        Tool(
            "tikety_projektu",
            "Otvorené tikety projektu v Plane: číslo, stav, názov a verzia, ktorá ich rieši — pred doplnením "
            "projektu over, či tam podobný tiket už nie je.",
            _schema(projekt, ["projekt"]),
            t.tikety_projektu,
            lambda a: str(a.get("projekt", "")),
        ),
    ]
