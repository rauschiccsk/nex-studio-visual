"""DEV-1368 — a sentence of a deploy the Manažér needs nothing from is not shown at all.

Director 02.01.2027, on Orthodox Register's UAT: „to čo nie je potrebné nemá byť vôbec zobrazené. Pracujeme na tom,
aby kokpit bol intuitývny a maximálne prehladný“. The sentence was „Nová verzia potrebuje premenné, ktoré inštalácia
nemala — doplnené: …“: the installation gets the variable from its own ``.env`` or from the project, and a required
value missing at the customer stops the deploy before it begins — there is nothing for the Manažér to do. A redeploy no
longer says it (the backend log keeps it for whoever looks for a cause), and the deploys that stored it — 27 of them
among the warnings, from before DEV-992 — are read without it.
"""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

from backend.api.routes import deploy as deploy_routes
from backend.db.models.deploy import DeployEvent
from backend.services import deploy as deploy_service
from backend.services import deploy_notices
from backend.services import uat_provisioner as P
from backend.services.deploy_notices import information, warning
from backend.services.poradca import tools as poradca_tools
from tests.test_deploy_service import _make_customer, _make_project, _make_user
from tests.test_DEV952_a_redeploy_takes_what_a_new_version_changed_in_a_service import SOURCE_021, _deploy, _project

#: The sentence as the deploy of Orthodox Register 0.3.0 stored it on 25.12.2026 (the keys are only names).
ADDED = (
    "Nová verzia potrebuje premenné, ktoré inštalácia nemala — doplnené: backend: MANAGEMENT_INITIAL_NAME, "
    "MANAGEMENT_INITIAL_PASSWORD, MANAGEMENT_INITIAL_USERNAME, RESERVE_ADMIN_INITIAL_PASSWORD"
)
ACT = "Párovanie s NEX Managerom chýba — zadaj ho pri zákazníkovi."
TOOK = "Inštalácia prevzala nastavenie služieb, ktoré zmenila nová verzia: backend."


def test_a_redeploy_that_adds_variables_says_nothing_of_it_and_logs_which(tmp_path, monkeypatch) -> None:
    project = _project(tmp_path, monkeypatch)
    _deploy(tmp_path, "0.2.0")
    (project / "docker-compose.yml").write_text(SOURCE_021, encoding="utf-8")
    logged: list[str] = []
    monkeypatch.setattr(P.logger, "info", lambda message, *args: logged.append(message % args))

    again = _deploy(tmp_path, "0.2.1")

    assert [said for said in again.warnings if "ARCHIVE_UID" in said] == []
    assert [said for said in again.warnings if said.startswith("Nová verzia potrebuje premenné")] == []
    assert [line for line in logged if "ARCHIVE_UID" in line] == [
        f"DEV-1368: the uat redeploy of 0.2.1 into {tmp_path / 'uat' / 'icc' / 'nex-archive'} added the variables "
        "the installation lacked — prepare-storage: ARCHIVE_GID, ARCHIVE_UID"
    ]


def test_an_older_deploy_that_stored_it_is_drawn_without_it_among_the_warnings_and_the_information(db_session) -> None:
    user = _make_user(db_session)
    project = _make_project(db_session, user=user)
    customer = _make_customer(db_session, project)
    for environment, warnings, said in (("uat", [ADDED, ACT], [ADDED]), ("prod", [ACT], [TOOK, ADDED])):
        db_session.add(
            DeployEvent(
                customer_id=customer.id,
                project_id=project.id,
                version_number="0.3.0",
                environment=environment,
                event_type="deploy",
                status="ok",
                detail="OK",
                warnings=warnings,
                information=said,
            )
        )
    db_session.flush()

    row = deploy_service.build_matrix(db_session, project)["rows"][0]

    assert (row["uat_last_deploy_warnings"], row["uat_last_deploy_information"]) == ([ACT], [])
    assert (row["prod_last_deploy_warnings"], row["prod_last_deploy_information"]) == ([ACT], [TOOK])


def test_the_answer_of_a_deploy_leaves_it_out(db_session) -> None:
    user = _make_user(db_session)
    project = _make_project(db_session, user=user)
    customer = _make_customer(db_session, project)
    event = DeployEvent(
        customer_id=customer.id,
        project_id=project.id,
        version_number="0.3.0",
        environment="uat",
        event_type="deploy",
        status="ok",
        detail="OK",
    )
    db_session.add(event)
    db_session.flush()

    answer = deploy_routes._deploy_result(event, None, None, [warning(ACT), information(ADDED), information(TOOK)])

    assert (answer.warnings, answer.information) == ([ACT], [TOOK])


def test_the_poradca_reads_an_older_deploy_without_it() -> None:
    event = SimpleNamespace(
        created_at=datetime(2026, 12, 25, 9, 0, tzinfo=timezone.utc),
        event_type="deploy",
        environment="uat",
        version_number="0.3.0",
        status="ok",
        detail="OK",
        warnings=[ADDED, ACT],
        information=[ADDED, TOOK],
    )

    assert poradca_tools._deploy_line(event).split("\n")[1:] == [f"    upozornenie: {ACT}", f"    informácia: {TOOK}"]


def test_only_a_sentence_no_deploy_says_any_more_is_left_out_and_the_rest_keeps_its_order() -> None:
    brought = "Nová verzia priniesla služby, ktoré inštalácia nemala — doplnené tak, ako ich zapisuje: worker."
    kept = [brought, TOOK, ACT]

    assert deploy_notices.shown([kept[0], ADDED, kept[1], ADDED, kept[2]]) == kept
    assert deploy_notices.shown([]) == []
