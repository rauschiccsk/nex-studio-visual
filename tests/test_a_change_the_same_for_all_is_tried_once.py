"""DEV-634 — a change the same at every customer is tried once; at every other customer of the version it counts as
tried, named where; only what depends on the customer is offered at each.

05.12.2026 NEX Manager 1.8.0 at three customers: 2 of its 8 changes depended on the customer (its own Claude code, its
old grants), 6 were the same code tried again at each. The Director: „…aby pre ostatné firmy už neponúkal tie testy,
ktoré nezávisia od zákazníka … čo by sme urobili takto, ak tam už budeme mať 50+. Preto pre ďaľšie firmy ponúkať len to
čo skutočne závisí od zákazníka.“ — „Súhlasím“.

Pinned: the guide says per change `Zákazník: rovnaké pre všetkých` or `Zákazník: závisí — <prečo>` (the task brief
asks for it, the verification refuses a guide without it); a change the same for all recorded at one customer counts at
the others („Nefunguje“ anywhere wins); a customer's own record comes first; a guide that does not say (older ones)
keeps everything per customer.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlalchemy import update

from backend.db.models.customers import Customer
from backend.db.models.uat_check import UatCheck
from backend.services import uat_checks, uat_guide
from tests.test_delivered_tokens_statement import _as, _git, _write, project  # noqa: F401 — the fixture is used by name
from tests.test_uat_checks import _get, _put, _world, on_uat
from tests.test_uat_shows_what_to_try import _verified

DETAIL = "Detail faktúry v Chrome 109"  # Zákazník: rovnaké pre všetkých
ISDOC = "Objednávkový kód z ISDOC"  # Zákazník: závisí — faktúry jeho dodávateľov


# ── the guide says it ──────────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("line", "same", "reason"),
    [
        ("Zákazník: rovnaké pre všetkých", True, None),
        ("Zákazník: Rovnaké pre všetkých zákazníkov", True, None),
        ("Zákazník: závisí — vlastný kód predplatného Claude", False, "vlastný kód predplatného Claude"),
        ("Zákazník: závisí - jeho staré pridelenia", False, "jeho staré pridelenia"),
        ("Zákazník: závisí", False, None),
        ("Zákazník: neviem", None, None),
        (None, None, None),
    ],
)
def test_each_change_says_whether_it_depends_on_the_customer(line, same, reason) -> None:
    text = "## Export\n1. Klikni Export.\nOčakávané: XML vznikne.\n" + (f"{line}\n" if line else "")

    [section] = uat_guide.parse(text).sections

    assert (section.same_for_all, section.customer_reason) == (same, reason)


@pytest.mark.parametrize(
    ("line", "found"),
    [
        ("Zákazník: rovnaké pre všetkých\n", []),
        ("Zákazník: závisí — jeho dodávatelia\n", []),
        (
            "",
            [
                "zmena „Export“ nehovorí, či závisí od zákazníka (riadok „Zákazník: rovnaké pre všetkých“ alebo "
                "„Zákazník: závisí — prečo“)"
            ],
        ),
        ("Zákazník: závisí\n", ["zmena „Export“ nehovorí, prečo závisí od zákazníka („Zákazník: závisí — prečo“)"]),
    ],
    ids=["same for all", "depends, with why", "not said", "depends, without why"],
)
def test_the_verification_refuses_a_guide_that_does_not_say_it(line, found) -> None:
    assert uat_guide.problems("## Export\n1. Klikni Export.\nOčakávané: XML vznikne.\n" + line) == found


def test_every_task_brief_asks_for_it_and_says_what_it_means() -> None:
    rule = " ".join(uat_guide.BRIEF_RULE.format(path="docs/specs/versions/v1.0.0/UAT_SKUSKA.md").split())

    assert "Zákazník: rovnaké pre všetkých | závisí — <prečo>" in rule
    for said in (
        "`rovnaké pre všetkých`, keď je to ten istý kód a to isté správanie u každého zákazníka",
        "vyskúša raz, u ostatných sa počíta ako overená",
        "`závisí — <prečo>`, keď výsledok závisí od jeho údajov, nastavenia jeho inštalácie, jeho prepojení či "
        "prenosu jeho starých záznamov (vyskúša ju u každého)",
    ):
        assert said in rule


def test_the_stavitels_charter_says_it_too() -> None:
    from pathlib import Path

    charter = (Path(__file__).resolve().parents[1] / "templates" / "ai-agent-charter.md").read_text(encoding="utf-8")
    start = charter.index("**Návod na skúšku v UAT (DEV-90).**")
    rule = " ".join(charter[start : charter.index("\n- **", start)].split())

    assert "`Zákazník: rovnaké pre všetkých` alebo `Zákazník: závisí — <prečo>` (DEV-634)" in rule
    assert "Manažér vyskúša raz a u ostatných sa počíta ako overená" in rule


# ── what was tried, at each customer ───────────────────────────────────────────────────────────────────────────


def _third(db, version):
    third = Customer(project_id=version.project_id, name="SKIT o.z.", slug="skit")
    db.add(third)
    db.flush()
    on_uat(db, third, "0.2.0")
    return third


def test_a_change_the_same_for_all_tried_at_one_customer_counts_at_the_others(client, project) -> None:  # noqa: F811
    db, _owner, _version, customer, other = _world(project)
    _put(client, customer, DETAIL, "tested")
    _put(client, customer, ISDOC, "tested")

    seen = _get(client, other)

    assert (seen["tested"], seen["total"], seen["untested"]) == (1, 2, [ISDOC])
    [check] = seen["checks"]
    assert (check["item"], check["status"], check["from_customer"]) == (DETAIL, "tested", "MÁGERSTAV")


def test_a_change_the_same_for_all_that_does_not_work_anywhere_does_not_work_for_all(client, project) -> None:  # noqa: F811
    db, _owner, version, customer, other = _world(project)
    third = _third(db, version)
    _put(client, customer, DETAIL, "broken", "PDF sa neotvorí.")
    _put(client, third, DETAIL, "tested")
    # The working record is the NEWER one — a later „Vyskúšané“ elsewhere does not hide that it does not work.
    _when(db, customer, datetime(2026, 12, 5, 11, 0, tzinfo=timezone.utc))
    _when(db, third, datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc))

    seen = _get(client, other)

    assert (seen["tested"], seen["broken"]) == (0, [DETAIL])
    [check] = seen["checks"]
    assert (check["status"], check["note"], check["from_customer"]) == ("broken", "PDF sa neotvorí.", "MÁGERSTAV")


def _when(db, customer, at) -> None:
    db.execute(update(UatCheck).where(UatCheck.customer_id == customer.id).values(updated_at=at))
    db.flush()


def test_the_customers_own_record_comes_first(client, project) -> None:  # noqa: F811
    db, _owner, version, customer, _other = _world(project)
    third = _third(db, version)
    _put(client, customer, DETAIL, "broken", "PDF sa neotvorí.")
    _put(client, third, DETAIL, "tested")

    seen = _get(client, third)

    [check] = [c for c in seen["checks"] if c["item"] == DETAIL]
    assert (check["status"], check["from_customer"]) == ("tested", None)


def test_a_guide_that_does_not_say_keeps_everything_per_customer(client, project) -> None:  # noqa: F811
    db, root, owner, v010, _v011, _d010, _d011 = project
    _write(root, uat_guide.relative_path("0.2.0"), "## Detail\n1. Otvor detail.\nOčakávané: Otvorí sa.\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "feat: 0.2.0")
    _verified(db, v010.project_id, "0.2.0", _git(root, "rev-parse", "HEAD").strip())
    first = Customer(project_id=v010.project_id, name="MÁGERSTAV", slug="magerstav")
    second = Customer(project_id=v010.project_id, name="ICC s.r.o.", slug="icc")
    db.add_all([first, second])
    db.flush()
    on_uat(db, first, "0.2.0")
    _as(db, owner)
    _put(client, first, "Detail", "tested")

    seen = _get(client, second)

    assert (seen["tested"], seen["untested"], seen["checks"]) == (0, ["Detail"], [])


def test_the_uat_tab_shows_whether_each_change_depends_on_the_customer(client, project) -> None:  # noqa: F811
    _db, _owner, _version, customer, _other = _world(project)

    guide = client.get(f"/api/v1/projects/{customer_slug(project)}/uat-guide", params={"version": "0.2.0"}).json()

    assert [(s["title"], s["same_for_all"], s["customer_reason"]) for s in guide["sections"]] == [
        (DETAIL, True, None),
        (ISDOC, False, "faktúry jeho dodávateľov"),
    ]


def customer_slug(project) -> str:  # noqa: F811
    db, _root, _owner, v010, *_ = project
    from backend.db.models.projects import Project

    return db.get(Project, v010.project_id).slug


# ── the acceptance record ──────────────────────────────────────────────────────────────────────────────────────


def test_the_acceptance_says_how_many_changes_were_tried_at_another_customer() -> None:
    when = datetime(2026, 12, 5, 11, 33, tzinfo=timezone.utc)
    found = uat_checks.Progress(
        items=[DETAIL, ISDOC],
        checks={
            DETAIL: uat_checks.Check(DETAIL, "tested", None, "Z", when, from_customer="SKIT o.z."),
            ISDOC: uat_checks.Check(ISDOC, "tested", None, "Z", when),
        },
    )

    assert uat_checks.acceptance_detail(found) == (
        "UAT akceptované — PROD otvorené. Otestované 2 z 2. Z toho overené u iného zákazníka (rovnaké pre všetkých): 1."
    )
