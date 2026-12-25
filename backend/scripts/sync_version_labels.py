"""DEV-935 — every ticket of an open version gets the label of its version in Plane; labels nobody carries go away.

Gives the labels to the tickets put into versions before DEV-935 and puts right what a failed write left behind.
Without ``--apply`` it only says what it would change. In the backend container:

    python -m backend.scripts.sync_version_labels            # nanečisto
    python -m backend.scripts.sync_version_labels --apply    # naostro
"""

from __future__ import annotations

import argparse

from backend.db.session import SessionLocal
from backend.services import plane_tickets, version_labels


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Štítky verzií na tiketoch v Plane (DEV-935).")
    parser.add_argument("--apply", action="store_true", help="zapísať do Plane (bez neho len nanečisto)")
    args = parser.parse_args(argv)
    plane = plane_tickets.gateway()
    with SessionLocal() as db:
        plan = version_labels.plan_sync(db, plane)
    if not args.apply:
        for change in plan.changes:
            print(version_labels.describe(change))
        for label in plan.deletes:
            print(f"zmaže štítok „{label}“")
        print(f"Nanečisto: {len(plan.changes)} tiketov, {len(plan.deletes)} štítkov na zmazanie. Zapíše --apply.")
        return 0
    failures = version_labels.apply_sync(plane, plan, say=print)
    done = len(plan.changes) + len(plan.deletes) - len(failures)
    print(f"Naostro: {done} zápisov bez chyby, {len(failures)} s chybou.")
    return 1 if failures else 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
