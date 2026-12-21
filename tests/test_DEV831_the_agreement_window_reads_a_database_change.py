"""DEV-831 — the agreement's window opens for a version whose Staviteľ and Poradca agreed on a database change.

21.12.2026, found checking the deploy of 5.46.0: ``GET …/agreement/dialog`` of NEX Archive 0.1.0 failed with 500 —
„AgreementTopicRead — kind: Input should be 'cards', 'question', 'spec' or 'plan' [input_value='schema']“. DEV-701
(09.12.2026) added the kind „schema“ to the model; the schemas the window reads through kept their own copy of four
kinds. Every version that approved a change of the database structure lost the window: nex-knowledge 1.3.0,
orthodox-register 0.2.0, nex-archive 0.1.0. The Director, 21.12.2026: „Súhlasím“.
"""

from __future__ import annotations

import inspect
import typing

import pytest
from pydantic import BaseModel

from backend.api.routes.pipeline import router
from backend.db.models import agreement as rows
from backend.schemas import agreement as schemas
from tests.test_DEV701_the_agreement_approves_a_database_change import (  # noqa: F401 — the fixtures
    _schema_stop,
    _settled,
    applied,
)
from tests.test_orchestrator_v2_consultation import _seed_consultation
from tests.test_the_builder_and_poradca_agree_by_themselves import _client, _owner, poradca  # noqa: F401


@pytest.mark.usefixtures("poradca")
async def test_the_window_of_an_agreement_on_a_database_change_opens_and_names_it(db_session, applied):  # noqa: F811
    version = _seed_consultation(db_session)
    _schema_stop(db_session, version)
    await _settled(db_session, version, "Stĺpec je správne navrhnutý.\n<dohoda>súhlas</dohoda>")
    client = _client(db_session, _owner(db_session, version), router, "/api/v1/pipeline")

    dialog = client.get(f"/api/v1/pipeline/{version.id}/agreement/dialog")
    latest = client.get(f"/api/v1/pipeline/{version.id}/agreement")

    assert dialog.status_code == 200, dialog.text
    assert [(t["kind"], t["status"]) for t in dialog.json()] == [("schema", "agreed")]
    assert latest.status_code == 200, latest.text
    assert (latest.json()["kind"], latest.json()["outcome"]) == ("schema", "agreed")


#: What the model allows for each field the window reads.
MODEL = {"kind": set(rows.KINDS), "outcome": set(rows.OUTCOMES)}


def _readers() -> list[tuple[str, str, set[str]]]:
    """Every schema of the agreement's window and each of its fields the model decides — found, never listed by hand."""
    return [
        (name, field, set(typing.get_args(cls.model_fields[field].annotation)))
        for name, cls in inspect.getmembers(schemas, inspect.isclass)
        if issubclass(cls, BaseModel) and cls.__module__ == schemas.__name__
        for field in MODEL
        if field in cls.model_fields
    ]


def test_the_window_knows_every_kind_and_outcome_the_agreement_has():
    """A kind or an outcome added to the model is readable at once — the window never keeps a copy of its own."""
    readers = _readers()
    assert {(name, field) for name, field, _ in readers} >= {
        ("AgreementRead", "kind"),
        ("AgreementTopicRead", "kind"),
        ("AgreementRead", "outcome"),
        ("AgreementTurnRead", "outcome"),
    }
    assert [(name, field) for name, field, allowed in readers if allowed != MODEL[field]] == []
