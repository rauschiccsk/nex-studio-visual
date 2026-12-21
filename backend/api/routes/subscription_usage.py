"""DEV-830 — the bar of the Claude subscription's limit in the top bar.

* ``GET  /``      → the last measured state of each window, its colour and white line.
* ``POST /check`` → „Prekontroluj teraz“: one tiny turn of Claude brings the state (unless it is fresh).

Every signed-in person sees it — the subscription is the cockpit's, not a person's. Both routes are plain ``def``:
FastAPI runs them in a worker thread, so the check's wait never holds the event loop.
The mount prefix (``/api/v1/subscription-usage``) is applied in :mod:`backend.main`.
"""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.core.security import get_current_user
from backend.db.models.foundation import User
from backend.db.session import get_db
from backend.schemas.subscription_usage import SubscriptionUsageRead
from backend.services import subscription_usage

router = APIRouter(tags=["Subscription Usage"])


@router.get("", response_model=SubscriptionUsageRead)
def get_usage(db: Session = Depends(get_db), _user: User = Depends(get_current_user)) -> SubscriptionUsageRead:
    return SubscriptionUsageRead(**subscription_usage.state(db, datetime.now(UTC)))


@router.post("/check", response_model=SubscriptionUsageRead)
def check_usage(db: Session = Depends(get_db), _user: User = Depends(get_current_user)) -> SubscriptionUsageRead:
    try:
        ran = subscription_usage.check_now(db)
    except subscription_usage.CheckFailed as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    return SubscriptionUsageRead(**subscription_usage.state(db, datetime.now(UTC)), checked=ran)
