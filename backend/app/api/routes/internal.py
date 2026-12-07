"""Endpoints called by a scheduler, not by people.

On serverless hosting (Vercel) there is no long-running process for the background scheduler, so
alerts, reminders and scheduled reports run when a cron service calls /internal/run-jobs.
"""

import hmac
import logging

from fastapi import APIRouter, Header, HTTPException, status

from app.core.config import settings
from app.core.deps import Db
from app.services.scheduler import run_jobs_once
from app.utils.dates import utcnow

router = APIRouter(prefix="/internal", tags=["internal"])
log = logging.getLogger("kvp.scheduler")


def _check_secret(authorization: str | None) -> None:
    secret = settings.cron_secret.strip()
    if not secret:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "CRON_SECRET is not set on the server")
    expected = f"Bearer {secret}"
    if not authorization or not hmac.compare_digest(authorization.encode(), expected.encode()):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid cron secret")


@router.api_route("/run-jobs", methods=["GET", "POST"])
async def run_jobs(db: Db, authorization: str | None = Header(None)):
    """Run alerts, reminders, case escalations and due scheduled reports once."""
    _check_secret(authorization)
    started = utcnow()
    result = await run_jobs_once(db)
    log.info("Scheduler run (cron): %s", result)
    return {"ok": True, "started_at": started, "finished_at": utcnow(), "result": result}
