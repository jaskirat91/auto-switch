"""
schedules.py — Schedule management router.

Endpoints:
  GET    /api/schedules           → List all schedule jobs
  POST   /api/schedules           → Create and register a new job
  DELETE /api/schedules/{id}      → Remove job from scheduler + DB
  PATCH  /api/schedules/{id}/toggle → Enable / disable a job
"""

import logging
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import ApplianceConfig, ScheduleJob
from app.schemas import ScheduleCreateRequest, ScheduleResponse, ScheduleToggleRequest
from app.services.auth_service import get_current_user
from app.services.scheduler_service import register_job, unregister_job
from app.models import User

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/schedules", tags=["Schedules"])


def _to_response(job: ScheduleJob) -> ScheduleResponse:
    """Convert ORM ScheduleJob to response schema."""
    return ScheduleResponse(
        id=job.id,
        appliance_id=job.appliance_id,
        appliance_name=job.appliance.name if job.appliance else "Unknown",
        label=job.label,
        action=job.action,
        trigger_type=job.trigger_type,
        cron_expression=job.cron_expression,
        interval_seconds=job.interval_seconds,
        is_enabled=job.is_enabled,
        created_at=job.created_at,
        last_run_at=job.last_run_at,
    )


@router.get(
    "",
    response_model=list[ScheduleResponse],
    summary="List all schedule jobs",
)
def list_schedules(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> list[ScheduleResponse]:
    """Return all schedule jobs with their appliance names."""
    jobs = db.query(ScheduleJob).order_by(ScheduleJob.id).all()
    return [_to_response(j) for j in jobs]


@router.post(
    "",
    response_model=ScheduleResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new schedule job",
)
def create_schedule(
    request: ScheduleCreateRequest,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> ScheduleResponse:
    """
    Create and immediately register a new schedule job with APScheduler.
    Validates that exactly one trigger type is provided.
    """
    # Validate trigger consistency
    if request.trigger_type == "cron" and not request.cron_expression:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="cron_expression is required for trigger_type='cron'",
        )
    if request.trigger_type == "interval" and not request.interval_seconds:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="interval_seconds is required for trigger_type='interval'",
        )

    # Verify appliance exists
    appliance = db.query(ApplianceConfig).filter(
        ApplianceConfig.id == request.appliance_id
    ).first()
    if not appliance:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Appliance {request.appliance_id} not found",
        )

    # Persist to DB first (need the ID for job_id)
    job = ScheduleJob(
        appliance_id=request.appliance_id,
        label=request.label,
        action=request.action,
        trigger_type=request.trigger_type,
        cron_expression=request.cron_expression,
        interval_seconds=request.interval_seconds,
        is_enabled=True,
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    # Register with APScheduler
    success = register_job(job, appliance)
    if not success:
        # Rollback DB record if APScheduler registration fails
        db.delete(job)
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Failed to register schedule. Check cron expression or interval value.",
        )

    logger.info("[SCHEDULE] Created job '%s' for appliance '%s'", job.label, appliance.name)
    return _to_response(job)


@router.delete(
    "/{schedule_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a schedule job",
)
def delete_schedule(
    schedule_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> None:
    """Remove a schedule from APScheduler and delete it from the database."""
    job = db.query(ScheduleJob).filter(ScheduleJob.id == schedule_id).first()
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Schedule not found")

    unregister_job(job.job_id)
    db.delete(job)
    db.commit()
    logger.info("[SCHEDULE] Deleted job %d", schedule_id)


@router.patch(
    "/{schedule_id}/toggle",
    response_model=ScheduleResponse,
    summary="Enable or disable a schedule job",
)
def toggle_schedule(
    schedule_id: int,
    request: ScheduleToggleRequest,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> ScheduleResponse:
    """Enable or disable a schedule without deleting it."""
    job = db.query(ScheduleJob).filter(ScheduleJob.id == schedule_id).first()
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Schedule not found")

    job.is_enabled = request.is_enabled
    db.commit()

    if request.is_enabled:
        register_job(job, job.appliance)
    else:
        unregister_job(job.job_id)

    db.refresh(job)
    return _to_response(job)
