"""Tester UAT — a run of the agent that tries a version's cards in a customer's UAT, and what it found (DEV-980).

28.12.2026 the Director: „Skúšky UAT robíš ty … chcel by som aby sme to zabudovali do kokpitu“. A run belongs to one
version at one customer; each card it tried has one result with the evidence — what happened, a quote from the screen
and a screenshot, kept with the result and deleted with it (never in the project's repository).
"""

from __future__ import annotations

from sqlalchemy import (
    CheckConstraint,
    Column,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP, UUID

from backend.db.models.base import Base, TimestampMixin, UUIDMixin
from backend.db.models.uat_check import BROKEN, TESTED

#: The run waits for a free place (DEV-999: the setting „Tester UAT — behy naraz“ in Nastavenia) — DEV-1112: in the
#: queue's order, and for its customer's UAT installation when another run goes there; it outlives a restart.
QUEUED = "queued"
RUNNING = "running"
#: DEV-1333 — the run stopped at a card's boundary for an update of NEX Studio Visual: it keeps its place, the backend
#: the update starts lets it go on from its next card (``spent_seconds`` — the time of the run it had spent).
PAUSED = "paused"
DONE = "done"
#: The run could not go on — ``error`` says why in a sentence for the Manažér.
FAILED = "failed"
STOPPED = "stopped"
RUN_STATUSES = (QUEUED, RUNNING, PAUSED, DONE, FAILED, STOPPED)
LIVE = (QUEUED, RUNNING, PAUSED)
#: DEV-1112 — the live runs that hold a place and their installation: a paused one goes on in it (DEV-1333).
GOING = (RUNNING, PAUSED)

# The card works as it says (TESTED) or does not — ``said`` tells what happened, ``quote`` what the screen showed
# (BROKEN): the words of a person's record (:mod:`backend.db.models.uat_check`), so a result is recorded as one.
#: A machine cannot try the card (a day still ahead, a telephone, the customer's live system) — ``said`` says why.
HUMAN = "human"
#: Tester did not finish the card — out of its time or steps, or the agent failed; ``said`` says which.
UNFINISHED = "unfinished"
OUTCOMES = (TESTED, BROKEN, HUMAN, UNFINISHED)

# DEV-1129 — the kind of reason a card is for a person: its test data or a file is missing in UAT (a state no screen
# makes, a file the card does not name, a data program that failed) — the project prepares it, so the card files the
# ticket „Chýba príprava v UAT“; a connection to another system is missing (NEX Genesis, a bank); a device is needed (a
# telephone, a printer, paper); or another reason (a day still ahead, a judgement that belongs to a person). 30.12.2026
# Tester left 60 cards „Pre človeka“, most for data UAT lacked, and their reason stayed in the result's text only.
REASON_DATA = "data"
REASON_CONNECTION = "connection"
REASON_DEVICE = "device"
REASON_OTHER = "other"
#: DEV-1270 — Tester's own account cannot do the card: it waits for approval in the app, has no rights there, or cannot
#: sign in. 30.12.2026 Orthodox Register: Tester's accounts waited for the eparchy's approval, it saw only the overview
#: and recorded 83 cards as missing data — 83 tickets. DEV-1331 — it files the one ticket of the installation and
#: version again (:data:`PREPARATION_REASONS`): the test set prepares the account the card needs.
REASON_ACCOUNT = "account"
# DEV-1331 — „other“ split at the source, so that every card that did not pass can be sorted by a rule: 25.12.2026–
# 01.01.2027 Tester left 159 cards „Pre človeka“ without a reason and 33 „iné“, and which of them the app, its test
# set, a person or the cockpit was to answer, Dedo decided in the conversation. The agent gives these — a judgement
# that belongs to a person (look, sound, feel); a state UAT cannot make (an outage of another system, warnings that
# need months of real data); something outside the app (an account at a third party, a telephone number, the
# customer's decision); or the Tester itself could not (its tool or browser does not allow the step) — a fault of the
# cockpit, not of the app. „other“ stays readable in the results recorded before.
REASON_JUDGEMENT = "judgement"
REASON_STATE = "state"
REASON_OUTSIDE = "outside"
REASON_TESTER = "tester"
# DEV-1331 — what only the runner records, never the agent, also on an unfinished card: a fault on the cockpit's side
# (the backend of the installation, the agent's or the browser's container unavailable, the agent ended without a
# result), the card's or the run's time ran out, or the Manažér stopped the run during the card.
REASON_COCKPIT = "cockpit"
REASON_TIME = "time"
REASON_STOPPED = "stopped"
RUNNER_REASONS = (REASON_COCKPIT, REASON_TIME, REASON_STOPPED)
#: DEV-1385 — the kinds of reason of a card Tester cannot try for a fault of NEX Studio Visual itself: no person tries
#: it, a new version of NEX Studio Visual fixes it.
FOR_COCKPIT = (REASON_TESTER, REASON_COCKPIT)
REASONS = (
    REASON_DATA,
    REASON_CONNECTION,
    REASON_DEVICE,
    REASON_ACCOUNT,
    REASON_OTHER,
    REASON_JUDGEMENT,
    REASON_STATE,
    REASON_OUTSIDE,
    REASON_TESTER,
    REASON_COCKPIT,
    REASON_TIME,
    REASON_STOPPED,
)
#: DEV-1331 — the reasons that are the project's missing preparation: the card files the ticket „Chýba príprava v UAT“
#: (DEV-1129, DEV-1270) and is sorted as „nová verzia — príprava údajov“. Tester's own account and a state UAT cannot
#: make count so by the plan the Director approved on 01.01.2027: „schvaľujem celý balík“ — DEV-1270 filed no ticket for
#: the account before.
PREPARATION_REASONS = (REASON_DATA, REASON_STATE, REASON_ACCOUNT)


class SkusacRun(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "skusac_runs"

    customer_id = Column(UUID(as_uuid=True), ForeignKey("customers.id", ondelete="CASCADE"), nullable=False)
    version_id = Column(UUID(as_uuid=True), ForeignKey("versions.id", ondelete="CASCADE"), nullable=False)
    started_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    status = Column(String(10), nullable=False, default=QUEUED)
    #: The cards to try, in the guide's order, as they were when the run started.
    cards = Column(JSONB, nullable=False, default=list)
    #: The card being tried now — ``None`` before the first and after the last.
    current = Column(Text, nullable=True)
    #: The latest steps of the agent — ``{"card", "tool", "target", "at"}`` — for the Manažér to follow the run.
    steps = Column(JSONB, nullable=False, default=list)
    error = Column(Text, nullable=True)
    #: DEV-1088 — the cards put off to a later time, which the run comes back to — ``{"card", "at", "check",
    #: "settings"}``: when (UTC), what it checks then, and the labels of the app's settings it left changed meanwhile.
    come_backs = Column(JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb"))
    #: What the run's sessions of the agent spent, in the shape a build turn carries.
    usage = Column(JSONB, nullable=True)
    #: DEV-1112 — the run's place in the queue while it waits: the lowest goes first (when it meets no run going there,
    #: DEV-1126). Given after the last one when the run is recorded; only the admin changes the order (Director
    #: 30.12.2026: „Nie, poradie môže meniť len admin“).
    queue_position = Column(Integer, nullable=True)
    started_at = Column(TIMESTAMP(timezone=True), nullable=True)
    finished_at = Column(TIMESTAMP(timezone=True), nullable=True)
    #: DEV-1333 — of a paused run: the seconds of its time (``skusac_run_seconds``) it had spent; the run goes on with
    #: the rest.
    spent_seconds = Column(Float, nullable=True)

    __table_args__ = (
        CheckConstraint("status IN (" + ", ".join(f"'{s}'" for s in RUN_STATUSES) + ")", name="ck_skusac_runs_status"),
        # The UAT page asks for the latest run of a version at a customer — and a start, whether one is still live.
        Index("ix_skusac_runs_customer_version", "customer_id", "version_id"),
    )


class SkusacResult(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "skusac_results"

    run_id = Column(UUID(as_uuid=True), ForeignKey("skusac_runs.id", ondelete="CASCADE"), nullable=False)
    #: The card as the guide titles it — the same words a result of a person carries (``uat_checks.item``).
    item = Column(Text, nullable=False)
    outcome = Column(String(12), nullable=False)
    #: What happened, in a sentence for the Manažér.
    said = Column(Text, nullable=False)
    #: The words on the screen that show it.
    quote = Column(Text, nullable=True)
    screenshot = Column(LargeBinary, nullable=True)
    #: Where the screenshot was taken.
    url = Column(Text, nullable=True)
    steps = Column(Integer, nullable=False, default=0)
    seconds = Column(Float, nullable=True)
    usage = Column(JSONB, nullable=True)
    #: DEV-981 — the ticket „Nefunguje v UAT“ a broken card filed (its identifier in Plane), or why it was not filed;
    #: DEV-1129 — of a card for a person whose data are missing, the ticket „Chýba príprava v UAT“.
    ticket = Column(String(32), nullable=True)
    ticket_error = Column(Text, nullable=True)
    #: DEV-1129 — of a card for a person, the kind of reason (:data:`REASONS`); DEV-1331 — of an unfinished card too,
    #: recorded by the runner (:data:`REASON_COCKPIT`, :data:`REASON_TIME`, :data:`REASON_STOPPED`); ``None`` for a
    #: card that was tried, and for one recorded before the kind was kept.
    reason = Column(String(12), nullable=True)
    #: DEV-1331 — the writes the guard of Tester's browser refused during the card (``"PUT /api/…"``), each once;
    #: ``None`` when it refused none. A step the cockpit forbade is the cockpit's to answer, not the app's.
    refused = Column(JSONB, nullable=True)

    __table_args__ = (
        CheckConstraint("outcome IN ('tested', 'broken', 'human', 'unfinished')", name="ck_skusac_results_outcome"),
        CheckConstraint(
            "reason IS NULL OR reason IN (" + ", ".join(f"'{r}'" for r in REASONS) + ")",
            name="ck_skusac_results_reason",
        ),
        UniqueConstraint("run_id", "item", name="uq_skusac_results_item"),
    )


class SkusacMailbox(Base, TimestampMixin):
    """DEV-1286 — the mailbox an app's UAT installation downloads, as Tester's card proved it: the card sent a file
    there (the tool ``send_mail``) and passed. The tool sends there by itself, and every later card is told it.

    31.12.2026 NEX Inbox 2.5.2 at MÁGERSTAV: a card found the mailbox on the app's mail-settings screen, sent an invoice
    there and passed; twenty minutes later, in the same run, the next card did not find it on the same screen, sent its
    file to an address the app does not download and two cards stayed undone. Each card starts without the memory of
    the others and the cockpit did not know the address — the app keeps it in its own settings. Director on the
    proposal that Tester remembers the address it once delivered to in the installation: „Súhlasím“."""

    __tablename__ = "skusac_mailboxes"

    #: The customer's installation of the app — a customer belongs to one project.
    customer_id = Column(UUID(as_uuid=True), ForeignKey("customers.id", ondelete="CASCADE"), primary_key=True)
    address = Column(Text, nullable=False)
    #: The card that proved it last, and its run; ``updated_at`` — when.
    item = Column(Text, nullable=False)
    run_id = Column(UUID(as_uuid=True), ForeignKey("skusac_runs.id", ondelete="SET NULL"), nullable=True)
