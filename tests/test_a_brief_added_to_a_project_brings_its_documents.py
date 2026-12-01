"""DEV-581 — a brief added to an existing project („Pridať do projektu“) brings the documents from the internet its
answer lists into the project, as the founding of a new project does (DEV-511).

01.12.2026 the Projektant's brief for NEX Inbox listed the VERTECO interface, its error dictionary and its developer
documentation; „Stiahnuť do projektu“ under the answer failed with a sentence about founding a project, and „Pridať do
projektu“ downloaded nothing — the Staviteľ would have had none of them. Director: „Analyzuj BUG na snímku“ — on the
proposal: „Súhlasím“.
"""

from __future__ import annotations

from backend.services import reference_docs as R
from backend.services.poradca.references import Reference
from tests.test_ideas_end_in_a_project import _idea_with, _new_project, world  # noqa: F401
from tests.test_ideas_talk_without_a_project import ADDITION, answers  # noqa: F401
from tests.test_the_manager_sees_the_documents_from_the_internet import _client, web  # noqa: F401

#: The list inside the brief for the existing project — where the Projektant put it for NEX Inbox.
LISTED_ADDITION = ADDITION.replace(
    "</doplnenie-projektu>",
    "<podklady>\n"
    "docs/reference/dph/dph2025.xsd | https://ekr.financnasprava.sk/a/dph2025.xsd | Schéma XSD priznania k DPH\n"
    "docs/reference/banka/prirucka.pdf | https://www.unicreditbank.sk/b/prirucka.pdf | Príručka banky\n"
    "</podklady>\n</doplnenie-projektu>",
)


def _existing(world):  # noqa: F811
    db = world["db"]
    project = _new_project(db, world["me"], slug="nex-manager")
    root = world["root"] / project.slug
    root.mkdir(parents=True, exist_ok=True)
    project.source_path = str(root)
    db.flush()
    return project, root


def _add(world, client, answer_text: str):  # noqa: F811
    idea, (answer,) = _idea_with(world, answer_text)
    r = client.post(f"/api/v1/poradca/ideas/{idea['id']}/added", json={"message_id": answer})
    assert r.status_code == 200, r.text
    return idea, answer


def test_adding_the_brief_downloads_what_its_answer_lists_into_the_project(world, web):  # noqa: F811
    _pages, asked = web
    _project, root = _existing(world)
    client = _client(world["db"], world["me"])

    _add(world, client, LISTED_ADDITION)

    assert [(one.path, one.ok) for one in R.state(root)] == [
        ("docs/reference/dph/dph2025.xsd", True),
        ("docs/reference/banka/prirucka.pdf", False),
    ]
    assert (root / "docs/reference/dph/dph2025.xsd").is_file()
    assert sorted(set(asked)) == ["ekr.financnasprava.sk", "www.unicreditbank.sk"]


def test_a_second_click_downloads_nothing_again(world, web):  # noqa: F811
    _pages, asked = web
    _existing(world)
    client = _client(world["db"], world["me"])
    idea, answer = _add(world, client, LISTED_ADDITION)
    before = list(asked)

    again = client.post(f"/api/v1/poradca/ideas/{idea['id']}/added", json={"message_id": answer})

    assert again.status_code == 200
    assert asked == before


def test_an_answer_without_the_list_downloads_nothing(world, web):  # noqa: F811
    _pages, asked = web
    _project, root = _existing(world)

    _add(world, _client(world["db"], world["me"]), ADDITION)

    assert asked == []
    assert R.state(root) == []


def test_the_project_keeps_the_documents_it_had(world, web):  # noqa: F811
    _project, root = _existing(world)
    R.start(root, [Reference("docs/reference/dph/dph2025.xsd", "https://ekr.financnasprava.sk/a/dph2025.xsd", "DPH")])
    only_the_manual = ADDITION.replace(
        "</doplnenie-projektu>",
        "<podklady>\n"
        "docs/reference/banka/prirucka.pdf | https://www.unicreditbank.sk/b/prirucka.pdf | Príručka banky\n"
        "</podklady>\n</doplnenie-projektu>",
    )

    _add(world, _client(world["db"], world["me"]), only_the_manual)

    assert [one.path for one in R.state(root)] == [
        "docs/reference/dph/dph2025.xsd",
        "docs/reference/banka/prirucka.pdf",
    ]
