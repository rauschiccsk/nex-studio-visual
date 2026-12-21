"""How much of the Claude subscription's limit is spent — the bar in the top bar (DEV-830).

The Director, 21.12.2026: „Niekedy dávnejšie som chcel aby sme zabudovali zobrazenie stav token limitu predplateného
balíku v kokpite … Chcem to umiestniť v NSV vpravo hore pred menom prihláseného užívateľa“. On the proposal: „Chcem mať
aj indikátor a tú bielu čiaru, ktorá ukazuje orientačne kedy mám rezervu a kedy som po. Farby chcem mať takto: zelená,
pokiaľ indikátor je pred hranicou, modrá ak prekročí hranicu, žltá po prekročení 75 % a červená po 95 %. Chcel by som
mať tlačidlo prekontroluj teraz, to je na prípad ak Dedovia pracujú a kokpit stojí.“

**Where the state comes from.** Claude Code, run with ``--output-format stream-json``, sends in every turn an event
``rate_limit_event``; its ``rate_limit_info.unifiedWindows`` carries each window of the limit with how much of it is
spent (``utilization``, 0–1) and when it starts again (``resetsAt``). Measured 21.12.2026: since 19.12.2026 only the
weekly window ``seven_day`` comes; older events also carried ``five_hour``, and a few carried one window only in the
event's head (``rateLimitType``, ``utilization``, ``resetsAt``). The cockpit keeps the newest event
(:func:`note_event` from every streamed turn of an agent and of Poradca); the Dedovia spend the same subscription,
so a turn of anyone shows their work too.

**„Prekontroluj teraz“** (:func:`check_now`) runs one tiny turn of the cheapest model, without tools and without
a session, only for its event — about 0.001 USD. A reading younger than the interval in Nastavenia is fresh enough:
the button then shows it without a run.

**The white line** is how much of the window has gone by (:func:`elapsed`): spent before it = reserve, past it =
spending faster than the week passes.
"""

from __future__ import annotations

import json
import logging
import subprocess
import tempfile
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Optional

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from backend.config.settings import settings
from backend.core.agent_env import agent_env
from backend.core.offload import run_blocking
from backend.db.models.subscription_usage import SubscriptionUsage
from backend.db.session import SessionLocal
from backend.services import system_setting

logger = logging.getLogger(__name__)

#: The type of the stream event that carries the state of the limit.
EVENT_TYPE = "rate_limit_event"
#: How long each window Claude Code names lasts — the white line needs it. A window not named here has no line.
WINDOW_SECONDS: dict[str, int] = {"seven_day": 7 * 24 * 3600, "five_hour": 5 * 3600}
#: The windows by the names a person reads on the bar.
WINDOW_NAMES: dict[str, str] = {"seven_day": "Týždeň", "five_hour": "5 hodín"}
#: Nastavenia — the colour thresholds and how often „Prekontroluj teraz“ may run.
YELLOW_KEY = "subscription_usage_yellow_percent"
RED_KEY = "subscription_usage_red_percent"
INTERVAL_KEY = "subscription_usage_check_interval_seconds"
#: The model family of the check — the cheapest; a family, never a version (the CLI runs the newest).
CHECK_FAMILY = "haiku"
CHECK_PROMPT = "Odpovedz len slovom: ok"
#: How long writing one event may take before the turn goes on without it.
NOTE_CAP_SECONDS = 15.0

_check_lock = threading.Lock()


class CheckFailed(Exception):
    """„Prekontroluj teraz“ did not bring the state; the message is for the person who clicked."""


@dataclass(frozen=True)
class Reading:
    window: str
    utilization: float
    resets_at: Optional[datetime]
    status: Optional[str]


def _number(value: Any) -> Optional[float]:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _moment(value: Any) -> Optional[datetime]:
    seconds = _number(value)
    return datetime.fromtimestamp(seconds, UTC) if seconds is not None else None


def _word(value: Any) -> Optional[str]:
    return str(value)[:40] if isinstance(value, str) and value else None


def readings_from(event: Any) -> list[Reading]:
    """The windows of the limit one stream event carries — none when it is another event or says no number."""
    if not isinstance(event, dict) or event.get("type") != EVENT_TYPE:
        return []
    info = event.get("rate_limit_info")
    if not isinstance(info, dict):
        return []
    windows = info.get("unifiedWindows")
    if isinstance(windows, dict) and windows:
        readings = []
        for name, window in windows.items():
            spent = _number(window.get("utilization")) if isinstance(window, dict) else None
            if spent is None:
                continue
            status = _word(window.get("status")) or _word(info.get("status"))
            readings.append(Reading(str(name)[:40], spent, _moment(window.get("resetsAt")), status))
        return readings
    # An older event: one window, in the event's head.
    spent, name = _number(info.get("utilization")), _word(info.get("rateLimitType"))
    if spent is None or name is None:
        return []
    return [Reading(name, spent, _moment(info.get("resetsAt")), _word(info.get("status")))]


def save(db: Session, readings: list[Reading], now: datetime) -> None:
    """Keep *readings* as the state: each window updated, a window the event no longer carries removed."""
    if not readings:
        return
    db.execute(delete(SubscriptionUsage).where(SubscriptionUsage.window.not_in([r.window for r in readings])))
    for reading in readings:
        row = db.get(SubscriptionUsage, reading.window)
        if row is None:
            row = SubscriptionUsage(window=reading.window)
            db.add(row)
        row.utilization = reading.utilization
        row.resets_at = reading.resets_at
        row.status = reading.status
        row.measured_at = now
    db.flush()


def record_event(event: Any) -> bool:
    """Keep the state one stream event carries, in a session of its own. Runs in a worker thread."""
    readings = readings_from(event)
    if not readings:
        return False
    with SessionLocal() as db:
        save(db, readings, datetime.now(UTC))
        db.commit()
    return True


async def note_event(event: Any) -> None:
    """For every streamed event of a turn: when it carries the state of the limit, keep it.

    Never breaks the turn — a failed write is logged and the turn goes on; the next event brings the state again.
    """
    if not isinstance(event, dict) or event.get("type") != EVENT_TYPE:
        return
    try:
        await run_blocking(record_event, event, cap=NOTE_CAP_SECONDS)
    except Exception:  # noqa: BLE001 — the bar must never cost a turn
        logger.exception("subscription usage: the state of the limit was not kept")


def elapsed(window: str, resets_at: Optional[datetime], now: datetime) -> Optional[float]:
    """How much of the window has gone by, 0–1 — the white line. ``None`` when its length or end is not known."""
    length = WINDOW_SECONDS.get(window)
    if length is None or resets_at is None:
        return None
    left = (resets_at - now).total_seconds()
    return min(1.0, max(0.0, 1.0 - left / length))


def tone(utilization: float, gone_by: Optional[float], yellow_percent: int, red_percent: int) -> str:
    """The colour of the bar, as the Director set it: each threshold counts once it is passed."""
    percent = utilization * 100
    if percent > red_percent:
        return "red"
    if percent > yellow_percent:
        return "yellow"
    if gone_by is not None and utilization > gone_by:
        return "blue"
    return "green"


def _aware(moment: Optional[datetime]) -> Optional[datetime]:
    return moment.replace(tzinfo=UTC) if moment is not None and moment.tzinfo is None else moment


def state(db: Session, now: datetime) -> dict[str, Any]:
    """What the bar shows: each window with its colour and white line, the thresholds and when a check may run."""
    yellow = system_setting.get_int(db, YELLOW_KEY)
    red = system_setting.get_int(db, RED_KEY)
    interval = system_setting.get_int(db, INTERVAL_KEY)
    windows = []
    for row in db.scalars(select(SubscriptionUsage).order_by(SubscriptionUsage.window.desc())):
        resets_at = _aware(row.resets_at)
        outdated = resets_at is not None and resets_at <= now
        gone_by = elapsed(row.window, resets_at, now)
        windows.append(
            {
                "window": row.window,
                "label": WINDOW_NAMES.get(row.window, row.window),
                "utilization": row.utilization,
                "percent": round(row.utilization * 100),
                "resets_at": resets_at,
                "status": row.status,
                "measured_at": _aware(row.measured_at),
                "elapsed": gone_by,
                "outdated": outdated,
                "tone": "grey" if outdated else tone(row.utilization, gone_by, yellow, red),
            }
        )
    return {"windows": windows, "yellow_percent": yellow, "red_percent": red, "check_interval_seconds": interval}


def check_argv() -> list[str]:
    """One turn of the cheapest model: no tools, no session kept, no settings or MCP servers loaded."""
    return [
        settings.claude_cli_path,
        "-p",
        "--output-format",
        "stream-json",
        "--verbose",
        "--model",
        CHECK_FAMILY,
        "--tools",
        "",
        "--no-session-persistence",
        "--strict-mcp-config",
        "--setting-sources",
        "",
        "--disable-slash-commands",
        CHECK_PROMPT,
    ]


def _fresh(db: Session, now: datetime) -> bool:
    newest = _aware(db.scalar(select(func.max(SubscriptionUsage.measured_at))))
    interval = system_setting.get_int(db, INTERVAL_KEY)
    return newest is not None and (now - newest).total_seconds() < interval


def _run_check() -> list[Reading]:
    timeout = settings.subscription_check_timeout_seconds
    with tempfile.TemporaryDirectory(prefix="subscription-check-") as cwd:
        try:
            done = subprocess.run(
                check_argv(), cwd=cwd, env=agent_env(), capture_output=True, text=True, timeout=timeout, check=False
            )
        except subprocess.TimeoutExpired as exc:
            raise CheckFailed(f"Claude neodpovedal do {timeout} s. Skús to o chvíľu znova.") from exc
        except OSError as exc:
            raise CheckFailed("Claude sa nepodarilo spustiť.") from exc
    readings: list[Reading] = []
    for line in done.stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        readings = readings_from(event) or readings
    if not readings:
        logger.warning("subscription check: no state of the limit (rc=%s)", done.returncode)
        raise CheckFailed("Claude stav limitu neposlal. Skús to o chvíľu znova.")
    return readings


def check_now(db: Session) -> bool:
    """„Prekontroluj teraz“: run the check unless the state is fresh. ``True`` when it ran.

    Blocks for the run (up to the timeout in settings) — call it from a worker thread, never from the event loop.
    One check at a time in the process; the one who waited then gets the reading the other brought.
    """
    with _check_lock:
        if _fresh(db, datetime.now(UTC)):
            return False
        readings = _run_check()
        save(db, readings, datetime.now(UTC))
        db.commit()
        return True
