"""DEV-992 — a deploy's sentence is information (ℹ) when NEX Studio Visual did something by itself, or left it out on
purpose while the installation runs; a warning (⚠, yellow) only when the Manažér has to act or something does not work.

29.12.2026 the Director, the UAT page of NEX Knowledge 1.6.1 at ICC s.r.o.: „Na obrazovke sú žlté varovania, sú to
skutočne varovania alebo má to len informatívny charakter. Ak je to informácia, s ktorým ja nič nemám robiť tak potom
zobrazme to ako informáciu.“ Both sentences of the screenshot were information: „NEX Studio Visual prevzalo do
inštalácie nastavenie verzie …“ and „Projekt má služby, ktoré NEX Studio Visual do inštalácie nedoplnilo: data-owner …“.
"""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from backend.api.routes import deploy as deploy_routes
from backend.db.models.deploy import DeployEvent
from backend.services import deploy as deploy_service
from backend.services import deploy_notices
from backend.services import uat_provisioner as P
from backend.services.deploy_notices import INFORMATION, WARNING, information, warning
from backend.services.poradca import tools as poradca_tools
from backend.tests.test_a_renamed_client_is_found_at_the_next_deploy import (  # noqa: F401 — the fixture is used by name
    MISSING,
    WRITTEN,
    _deploy,
    _missing_warnings,
    released,
)
from backend.tests.test_an_app_reads_the_knowledge_of_its_customer import _deploy as _deploy_reading_knowledge
from backend.tests.test_an_app_reads_the_knowledge_of_its_customer import _reader
from tests.test_deploy_service import _make_customer, _make_project, _make_user, _make_version

TOOK = information("NEX Studio Visual prevzalo do inštalácie nastavenie verzie 1.6.1: backend (premenná A).")
ACT = warning("Webový projekt: inštalácia má vlastné smerovanie, preto do nej web nepribudol — doplň ho ručne.")
LEFT = information("Nová verzia priniesla služby, ktoré inštalácia nemala — doplnené: worker.")


def test_the_settings_of_its_version_taken_into_an_installation_are_information() -> None:
    said = P.drift_taken_said({"backend": P.Reconfigured(variables=("A",))}, version="1.6.1")

    assert said == ["NEX Studio Visual prevzalo do inštalácie nastavenie verzie 1.6.1: backend (premenná A)."]
    assert [deploy_notices.kind_of(s) for s in said] == [INFORMATION]


def test_a_service_the_project_has_and_a_uat_runs_on_without_is_information(tmp_path, released) -> None:  # noqa: F811
    import yaml

    compose_path = _deploy(tmp_path, "1.0.0").compose_path
    written = compose_path.read_text(encoding="utf-8")
    header = "".join(line for line in written.splitlines(keepends=True) if line.startswith("#"))
    compose = yaml.safe_load(written)
    del compose["services"][WRITTEN["mailer"]]
    compose_path.write_text(header + yaml.safe_dump(compose), encoding="utf-8")

    said = _missing_warnings(_deploy(tmp_path, "1.0.0"))

    assert [s.split(" — ")[0] for s in said] == [f"{MISSING}: mailer"]
    assert [deploy_notices.kind_of(s) for s in said] == [INFORMATION]


@pytest.mark.parametrize(("environment", "kind"), [("uat", INFORMATION), ("prod", WARNING)])
def test_a_change_of_the_version_left_out_waits_for_the_manazer_only_in_prod(environment, kind) -> None:
    changes = P.VersionChanges(removed={"mailer": []}, refused="inštalácia má vlastné smerovanie")

    said = P.version_changes_said(changes, environment=environment)

    assert len(said) == 1 and said[0].startswith("Nová verzia zrušila služby mailer, no inštalácia má vlastné")
    assert deploy_notices.kind_of(said[0]) == kind


def test_a_link_the_app_cannot_read_yet_asks_for_a_step_and_stays_a_warning(tmp_path, monkeypatch) -> None:
    _reader(tmp_path, monkeypatch)

    said = [s for s in _deploy_reading_knowledge(tmp_path).warnings if s == P.KNOWLEDGE_MISSING]

    assert [deploy_notices.kind_of(s) for s in said] == [WARNING]


@pytest.mark.asyncio
async def test_a_deploy_keeps_its_warnings_and_its_information_apart_wherever_they_are_read(db_session) -> None:
    user = _make_user(db_session)
    project = _make_project(db_session, user=user)
    _make_version(db_session, project, "0.1.0")
    customer = _make_customer(db_session, project)

    async def runner(**_kwargs):
        return deploy_service.RunnerResult(True, "OK", "https://uat-icc-knowledge.icc.sk", [TOOK, ACT, LEFT])

    outcome = await deploy_service.deploy(
        db_session, customer.id, version_number="0.1.0", environment="uat", actor_id=user.id, deploy_runner=runner
    )
    db_session.flush()
    db_session.expire_all()
    event = db_session.get(DeployEvent, outcome[0].id)

    assert (event.warnings, event.information) == ([ACT], [TOOK, LEFT])
    row = deploy_service.build_matrix(db_session, project)["rows"][0]
    assert (row["uat_last_deploy_warnings"], row["uat_last_deploy_information"]) == ([ACT], [TOOK, LEFT])
    assert (row["prod_last_deploy_warnings"], row["prod_last_deploy_information"]) == ([], [])
    answer = deploy_routes._deploy_result(event, None, None, outcome.warnings)
    assert (answer.warnings, answer.information) == ([ACT], [TOOK, LEFT])
    assert poradca_tools._deploy_line(event).split("\n")[1:] == [
        f"    upozornenie: {ACT}",
        f"    informácia: {TOOK}",
        f"    informácia: {LEFT}",
    ]


def test_an_event_from_before_the_kinds_reads_every_sentence_as_a_warning(db_session) -> None:
    user = _make_user(db_session)
    project = _make_project(db_session, user=user)
    customer = _make_customer(db_session, project)
    db_session.add(
        DeployEvent(
            customer_id=customer.id,
            project_id=project.id,
            version_number="0.1.0",
            environment="uat",
            event_type="deploy",
            status="ok",
            detail="OK",
            warnings=[str(TOOK)],
        )
    )
    db_session.flush()

    row = deploy_service.build_matrix(db_session, project)["rows"][0]

    assert (row["uat_last_deploy_warnings"], row["uat_last_deploy_information"]) == ([str(TOOK)], [])


def test_a_notice_without_its_kind_is_drawn_as_a_warning_and_said(monkeypatch) -> None:
    logged: list[str] = []
    monkeypatch.setattr(deploy_notices.logger, "error", lambda message, *args: logged.append(message % args))

    warnings, said = deploy_notices.apart([TOOK, "Bez druhu."])
    made = list(deploy_notices.unkinded)
    deploy_notices.unkinded.clear()  # the suite's guard would fail this test for the notice it made on purpose

    assert (warnings, said) == (["Bez druhu."], [str(TOOK)])
    assert made == ["Bez druhu."]
    assert logged == ["A deploy notice without its kind (DEV-992), drawn as a warning: Bez druhu."]


def test_a_notice_is_a_sentence_every_reader_can_compare_join_and_store() -> None:
    import json

    assert TOOK == str(TOOK) and f"{ACT}" == str(ACT) and "; ".join([TOOK, ACT]).count("; ") == 1
    assert json.loads(json.dumps([TOOK, ACT])) == [str(TOOK), str(ACT)]
    assert [type(s) for s in deploy_notices.apart([TOOK, ACT])[0] + deploy_notices.apart([TOOK, ACT])[1]] == [str, str]


def test_the_poradca_line_of_an_older_event_has_no_information() -> None:
    event = SimpleNamespace(
        created_at=datetime(2026, 12, 29, 9, 0, tzinfo=timezone.utc),
        event_type="deploy",
        environment="uat",
        version_number="0.1.0",
        status="ok",
        detail="OK",
        warnings=["Párovanie chýba."],
    )

    assert poradca_tools._deploy_line(event).split("\n")[1:] == ["    upozornenie: Párovanie chýba."]
