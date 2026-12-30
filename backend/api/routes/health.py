"""Health check endpoint with database and Claude CLI status."""

import logging
import shutil
from pathlib import Path

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from backend.config.settings import settings
from backend.db.models.pipeline import PipelineState
from backend.db.models.skusac import RUNNING as SKUSAC_RUNNING
from backend.db.models.skusac import SkusacRun
from backend.db.session import engine
from backend.services import deploy_progress, notify
from backend.services.poradca import readiness as poradca_readiness
from backend.services.poradca import runner as poradca_runner

logger = logging.getLogger(__name__)


def _check_claude_cli_available() -> bool:
    """Return True if the ``claude`` CLI binary is on PATH."""
    return shutil.which(settings.claude_cli_path) is not None


def _check_claude_config_mounted() -> bool:
    """Return True if the Claude config directory exists."""
    try:
        return Path(settings.claude_config_dir).is_dir()
    except (PermissionError, OSError):
        return False


def health_check() -> dict:
    """Health check endpoint with database connectivity and Claude CLI status."""
    db_ok = False
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            db_ok = True
    except Exception:
        logger.warning("Database health check failed", exc_info=True)

    return {
        "status": "ok",
        "version": settings.app_version,
        "db": "connected" if db_ok else "disconnected",
        "claude_cli_available": _check_claude_cli_available(),
        "claude_config_mounted": _check_claude_config_mounted(),
        # ICCINT-167: Poradca has no route out of the container — an unmet condition should show up here, not at the
        # first question.
        "poradca": {"ready": not (problems := poradca_readiness.problems()), "problems": problems},
        # Empty ``app_public_url`` strips the cockpit deep link out of every Telegram nudge, so an away
        # Manažér gets a ping with no way back in. Report the absence rather than letting it stay invisible.
        "app_public_url_configured": bool(settings.app_public_url.strip()),
        # Nobody notices an out-of-band nudge that never arrives. ``attempted > 0 and delivered == 0`` is a
        # deployment whose notifications have never once worked — previously unknowable, because the notify
        # script exited 0 on every path and nothing inspected it.
        "telegram": notify.ledger.as_dict(),
    }


def busy(db: Session) -> dict:
    """How much work a restart of the backend would cut off (DEV-193) — counts only.

    An agent's turn runs as the backend's child — Verifikácia even inside its own process, with no ``nex-build-``
    container to see from outside; Poradca's answers and the deploys to customers are tracked in its memory only.
    DEV-998: a run of Tester UAT is driven by this process too, and a restart closes it unfinished
    (``skusac_runner.interrupted``). DEV-1112: only a run that got going — one that waits in the queue outlives the
    restart and waits on in it.
    """
    return {
        "agents_working": db.scalar(
            select(func.count()).select_from(PipelineState).where(PipelineState.status == "agent_working")
        )
        or 0,
        "poradca_answering": poradca_runner._slots.active,
        "deploys_running": deploy_progress.kolko_bezi(),
        "skusac_running": db.scalar(
            select(func.count()).select_from(SkusacRun).where(SkusacRun.status == SKUSAC_RUNNING)
        )
        or 0,
    }
