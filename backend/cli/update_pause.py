"""``python -m backend.cli.update_pause`` — the pause of the work in flight for an update of the cockpit (DEV-1333).

Run by ``scripts/deploy-prod.sh`` in the backend's container (``docker exec``), the way it asks everything else:

    python -m backend.cli.update_pause begin --wait-seconds 1800   # nothing new starts; what runs stops at its boundary
    python -m backend.cli.update_pause status                      # „paused <since> <until>“ or „none“
    python -m backend.cli.update_pause withdraw                    # the update gave up: the paused work goes on

The backend the update starts ends the pause itself (:func:`cockpit_update.end_after_restart`); ``status`` after the
restart says it did. Deliberately thin: the meaning lives in :mod:`backend.services.cockpit_update`.
"""

from __future__ import annotations

import argparse
import sys

from backend.db.session import SessionLocal
from backend.services import cockpit_update


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m backend.cli.update_pause",
        description="Pause the work in flight for an update of NEX Studio Visual, say whether it is paused, or go on.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    begin = commands.add_parser("begin", help="nothing new starts; the work in flight stops at its nearest boundary")
    begin.add_argument(
        "--wait-seconds",
        type=int,
        required=True,
        help="how long the update waits for the work to reach its boundary (the pause lasts that long and the restart)",
    )
    commands.add_parser("status", help="„paused <since> <until>“ while an update is under way, else „none“")
    commands.add_parser("withdraw", help="the update gave up — the paused work goes on")
    return parser


def main(argv: list[str] | None = None) -> int:
    """One command; the exit code 0 unless the arguments are wrong (argparse's 2)."""
    args = _build_parser().parse_args(argv)
    with SessionLocal() as db:
        if args.command == "begin":
            cockpit_update.begin(db, args.wait_seconds)
            print(
                "Práca v NEX Studio Visual sa pozastavuje — nové sa nezačne, rozbehnuté dobehne po najbližšiu hranicu."
            )
        elif args.command == "status":
            row = cockpit_update.current(db)
            print(f"paused {row.began_at.isoformat()} {row.expires_at.isoformat()}" if row is not None else "none")
        else:
            gone = cockpit_update.withdraw(db)
            print("Pozastavenie je zrušené — práca pokračuje." if gone else "Žiadne pozastavenie nebolo.")
    return 0


if __name__ == "__main__":  # pragma: no cover — the module is run as a program
    sys.exit(main())
