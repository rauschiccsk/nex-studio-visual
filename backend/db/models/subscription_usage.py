"""The last measured state of each window of the Claude subscription's limit (DEV-830).

The Director, 21.12.2026: „Chcem to umiestniť v NSV v pravo hore pred menom prihláseného užívateľa“ — the bar of the
weekly limit. Claude Code reports the state in every turn it streams (``rate_limit_event``); the cockpit keeps the
newest one here, so the bar shows it to everyone signed in and it outlives a deploy.

One row = one window of the limit as Claude Code names it (``seven_day``, earlier also ``five_hour``). The rows are
always the windows of the newest event: a window the newest event no longer carries is removed.
"""

from sqlalchemy import TIMESTAMP, Column, Float, String

from backend.db.models.base import Base


class SubscriptionUsage(Base):
    __tablename__ = "subscription_usage"

    #: The window as Claude Code names it in ``rate_limit_info.unifiedWindows``.
    window = Column(String(40), primary_key=True)
    #: How much of the window's limit is spent, 0 to 1.
    utilization = Column(Float, nullable=False)
    #: When the window starts again from zero. Empty when the event did not say.
    resets_at = Column(TIMESTAMP(timezone=True), nullable=True)
    #: Claude Code's word for the state: ``allowed``, ``allowed_warning``, ``rejected``.
    status = Column(String(40), nullable=True)
    #: When the cockpit read the event.
    measured_at = Column(TIMESTAMP(timezone=True), nullable=False)
