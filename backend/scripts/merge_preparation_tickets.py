"""DEV-1270 — the tickets „Chýba príprava v UAT“ filed per card merged into one per installation and version
(:mod:`backend.services.uat_preparation_merge`).

Without ``--apply`` it only says what it would do. In the backend container:

    python -m backend.scripts.merge_preparation_tickets            # nanečisto
    python -m backend.scripts.merge_preparation_tickets --apply    # naostro

A run stopped by a Plane error is run again — what was merged is skipped.
"""

from __future__ import annotations

import argparse
from typing import Callable, Optional

from backend.db.session import SessionLocal
from backend.services import uat_preparation_merge
from backend.services.plane_gateway import PlaneGateway


def main(argv: list[str] | None = None, plane_factory: Optional[Callable[[], PlaneGateway]] = None) -> int:
    parser = argparse.ArgumentParser(description="Zlúčenie tiketov „Chýba príprava v UAT“ (DEV-1270).")
    parser.add_argument("--apply", action="store_true", help="zapísať do Plane (bez neho len nanečisto)")
    args = parser.parse_args(argv)
    with SessionLocal() as db:
        plan = uat_preparation_merge.plan(db)
        for group in plan.groups:
            for line in uat_preparation_merge.described(db, group):
                print(line)
        if plan.in_versions:
            print(f"Zaradené vo verzii, ostávajú tak: {', '.join(plan.in_versions)}")
        cards = sum(len(group.cards) for group in plan.groups)
        if not args.apply:
            print(f"Nanečisto: {len(plan.groups)} skupín, {cards} tiketov na zlúčenie. Zapíše --apply.")
            return 0
        plane = (plane_factory or uat_preparation_merge.gateway)()
        outcome = uat_preparation_merge.apply(db, plane, plan, say=print)
    print(f"Súhrnné tikety: {', '.join(outcome.summaries) or 'žiadne'}; zavretých tiketov: {outcome.closed}.")
    if outcome.stopped is not None:
        print(f"Zastavené pri chybe Plane — {outcome.stopped}. Spusti znova, zlúčené sa preskočia.")
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
