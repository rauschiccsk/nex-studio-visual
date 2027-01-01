"""DEV-579, DEV-1333 — an update of NEX Studio Visual pauses the work in flight and the cockpit resumes it by itself.

Director 01.12.2026, to the question what happens to the screens: „…a čo ak zmena sa týka ja frontendu?“ — to the
proposal: „Súhlasím“. Director 01.01.2027: „…ak potrebuješ nasadiť novú verziu kokpitu, aby si vedel pozastaviť prácu a
po nasadení znovu pustiť.“

``scripts/deploy-prod.sh`` begins the pause right before the backend restarts (``python -m backend.cli.update_pause
begin``). From then on nothing new starts — a deploy to a customer, a run of Tester UAT, a Verifikácia's next step, a
Poradca answer — and every open window says the update is under way. What runs goes on to its nearest boundary and
stops there: Tester after the card it tries (:mod:`backend.services.skusac.runner`), Verifikácia after its step
(:func:`verifying`, the smoke it ran kept by :func:`keep_verification`), a Poradca answer and a deploy at their end.
The update waits for that (``/health/busy``), restarts the backend, and the new backend ends the pause at its start
(:func:`end_after_restart`) and lets everything paused go on from where it stood. An update that gives up withdraws the
pause (:func:`withdraw`) and the paused work goes on in the old backend.

The pause is a row in the database (:class:`UpdatePause`) — until 1.1.2027 it was a file in the old backend's ``/tmp``,
which died with it, so the new backend could not know what to resume. An update that dies without withdrawing it
leaves a row that ends by itself (:attr:`UpdatePause.expires_at`).
"""

from __future__ import annotations

import asyncio
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Iterator, Optional

from sqlalchemy import delete
from sqlalchemy.orm import Session

from backend.config.settings import settings
from backend.db.models.update_pause import ONE, UpdatePause, VerificationCheckpoint
from backend.db.session import SessionLocal

#: Why a deploy does not start now — said on the screen and as the refusal.
UPDATING = "NEX Studio Visual sa o chvíľu aktualizuje — nasadenie spusti, keď sa aktualizácia skončí."


def _now() -> datetime:
    return datetime.now(timezone.utc)


# --- the pause -------------------------------------------------------------------------------------------------------


def current(db: Session) -> Optional[UpdatePause]:
    """The pause of an update under way — ``None`` when there is none, or it outlived its update."""
    row = db.get(UpdatePause, ONE)
    if row is None or row.expires_at <= _now():
        return None
    return row


def announced(db: Optional[Session] = None) -> bool:
    """Whether an update of NEX Studio Visual is under way: nothing new may start."""
    if db is not None:
        return current(db) is not None
    with SessionLocal() as own:
        return current(own) is not None


def begin(db: Session, wait_seconds: int) -> UpdatePause:
    """The update begins: nothing new starts from now. *wait_seconds* — how long the update waits for the work in flight
    to reach its boundary; the pause stands that long and the restart after it (``update_pause_restart_margin_seconds``)
    before it is taken for the rest of an update that died. Begun again, it is the same pause, its time renewed."""
    now = _now()
    until = now + timedelta(seconds=max(0, wait_seconds) + settings.update_pause_restart_margin_seconds)
    row = db.get(UpdatePause, ONE)
    if row is None or row.expires_at <= now:
        if row is not None:
            db.delete(row)
            db.flush()
        row = UpdatePause(id=ONE, began_at=now, expires_at=until)
        db.add(row)
    else:
        row.expires_at = until
    db.commit()
    return row


def withdraw(db: Session) -> bool:
    """The update gave up: the pause ends and the paused work goes on where it waits. ``False`` when there was none."""
    gone = db.execute(delete(UpdatePause).where(UpdatePause.id == ONE)).rowcount
    db.commit()
    return bool(gone)


def end_after_restart(db: Session) -> bool:
    """At backend start: the update that paused the work has restarted the backend — its pause ends, and what it paused
    goes on (each kind of work by its own startup step). ``True`` when a pause stood."""
    return withdraw(db)


async def wait_out() -> float:
    """At a boundary: wait here while an update is under way — until it is withdrawn, or the restart it brings ends
    this process. Returns the seconds waited (0 when no update is under way)."""
    if not await asyncio.to_thread(announced):
        return 0.0
    began = time.monotonic()
    while await asyncio.to_thread(announced):
        await asyncio.sleep(settings.update_pause_poll_seconds)
    return time.monotonic() - began


# --- Verifikácia -----------------------------------------------------------------------------------------------------


@dataclass
class _Rounds:
    """The rounds of Verifikácia in this process — a round runs in the backend itself (its smoke, the Auditor's turn),
    so only it can say which one is at a boundary."""

    working: set[uuid.UUID] = field(default_factory=set)
    held: set[uuid.UUID] = field(default_factory=set)

    def short(self) -> int:
        """The rounds still short of their boundary — the update waits for them."""
        return len(self.working - self.held)


rounds = _Rounds()


@contextmanager
def verifying(version_id: uuid.UUID) -> Iterator[None]:
    """A round of Verifikácia of *version_id* runs in this process."""
    rounds.working.add(version_id)
    try:
        yield
    finally:
        rounds.working.discard(version_id)
        rounds.held.discard(version_id)


async def hold_verification(version_id: uuid.UUID) -> float:
    """A round at a boundary between its steps waits out the update (:func:`wait_out`), counted as paused meanwhile."""
    rounds.held.add(version_id)
    try:
        return await wait_out()
    finally:
        rounds.held.discard(version_id)


def keep_verification(
    db: Session,
    version_id: uuid.UUID,
    head_sha: str,
    smoke: tuple[bool, str],
    acceptance: Optional[tuple[bool, str, bool]],
) -> None:
    """A round pauses after its release smoke: what the smoke found over *head_sha*, for the round after the restart."""
    row = db.get(VerificationCheckpoint, version_id)
    if row is None:
        row = VerificationCheckpoint(version_id=version_id)
        db.add(row)
    row.head_sha = head_sha
    row.smoke = {"ok": smoke[0], "detail": smoke[1], "acceptance": list(acceptance) if acceptance is not None else None}
    db.flush()


def take_verification(
    db: Session, version_id: uuid.UUID, head_sha: Optional[str]
) -> Optional[tuple[tuple[bool, str], Optional[tuple[bool, str, bool]]]]:
    """A round begins: the release smoke a paused round of the version ran over *head_sha* — ``((ok, detail),
    acceptance)`` as the smoke returns it — or ``None`` when there is none, or it was over another commit. Taken once:
    the next round runs its own."""
    row = db.get(VerificationCheckpoint, version_id)
    if row is None:
        return None
    db.delete(row)
    db.flush()
    if not head_sha or row.head_sha != head_sha:
        return None
    found = row.smoke
    acceptance = found.get("acceptance")
    return (
        (bool(found["ok"]), str(found["detail"])),
        (bool(acceptance[0]), str(acceptance[1]), bool(acceptance[2])) if acceptance is not None else None,
    )


def drop_verification(db: Session, version_id: uuid.UUID) -> None:
    """The round that kept its smoke goes on in this process after all — the update was withdrawn."""
    db.execute(delete(VerificationCheckpoint).where(VerificationCheckpoint.version_id == version_id))
    db.flush()
