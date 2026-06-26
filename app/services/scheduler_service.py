"""
scheduler_service.py — APScheduler AsyncIOScheduler lifecycle management.

This module owns the single shared scheduler instance.
On startup, it loads all enabled ScheduleJob rows from the DB and registers
each one with APScheduler. The relay action is executed by calling the
GPIO controller directly inside the scheduled job function.

Supports two trigger types:
  - cron:     Standard 5-field cron syntax (minute hour dom month dow)
  - interval: Fire every N seconds
"""

import logging
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy.orm import Session

from app.models import ApplianceConfig, ScheduleJob

if TYPE_CHECKING:
    pass

logger = logging.getLogger(__name__)

# Shared scheduler instance
_scheduler = AsyncIOScheduler(timezone="UTC")


def get_scheduler() -> AsyncIOScheduler:
    """Return the shared APScheduler instance."""
    return _scheduler


def start_scheduler() -> None:
    """Start the APScheduler event loop integration."""
    if not _scheduler.running:
        _scheduler.start()
        logger.info("[SCHEDULER] APScheduler started.")


def shutdown_scheduler() -> None:
    """Gracefully shut down the scheduler without waiting for jobs."""
    if _scheduler.running:
        _scheduler.shutdown(wait=False)
        logger.info("[SCHEDULER] APScheduler stopped.")


# ── Job execution function ────────────────────────────────────────────────────

def _execute_relay_action(job_id: str, appliance_id: int, gpio_pin: int, action: str) -> None:
    """
    Called by APScheduler at the scheduled time.
    Runs in the asyncio thread; uses a fresh DB session to update state.
    """
    from app.hardware.gpio_controller import get_gpio_controller  # noqa: PLC0415
    from app.database import SessionLocal  # noqa: PLC0415

    gpio = get_gpio_controller()
    db: Session = SessionLocal()

    try:
        if action == "ON":
            gpio.turn_on(gpio_pin)
            new_state = True
        else:
            gpio.turn_off(gpio_pin)
            new_state = False

        # Update DB state
        appliance = db.query(ApplianceConfig).filter(ApplianceConfig.id == appliance_id).first()
        if appliance:
            appliance.current_state = new_state
            db.commit()

        # Update last_run_at on the job
        job_row = db.query(ScheduleJob).filter(ScheduleJob.job_id == job_id).first()
        # job_id is a property, filter by numeric id
        numeric_id = int(job_id.replace("schedule_", ""))
        job_row = db.query(ScheduleJob).filter(ScheduleJob.id == numeric_id).first()
        if job_row:
            job_row.last_run_at = datetime.now(timezone.utc)
            db.commit()

        logger.info(
            "[SCHEDULER] Job %s fired: appliance %d → %s (pin %d)",
            job_id, appliance_id, action, gpio_pin,
        )
    except Exception as exc:  # noqa: BLE001
        logger.error("[SCHEDULER] Job %s failed: %s", job_id, exc)
        db.rollback()
    finally:
        db.close()


# ── Job registration ──────────────────────────────────────────────────────────

def register_job(job: ScheduleJob, appliance: ApplianceConfig) -> bool:
    """
    Register a ScheduleJob with APScheduler.
    Returns True on success, False on failure (e.g. invalid cron string).
    """
    try:
        if job.trigger_type == "cron":
            parts = job.cron_expression.split()
            if len(parts) != 5:
                raise ValueError(f"Invalid cron expression: '{job.cron_expression}'")
            trigger = CronTrigger(
                minute=parts[0],
                hour=parts[1],
                day=parts[2],
                month=parts[3],
                day_of_week=parts[4],
                timezone="UTC",
            )
        elif job.trigger_type == "interval":
            trigger = IntervalTrigger(seconds=job.interval_seconds)
        else:
            raise ValueError(f"Unknown trigger_type: '{job.trigger_type}'")

        _scheduler.add_job(
            func=_execute_relay_action,
            trigger=trigger,
            id=job.job_id,
            kwargs={
                "job_id": job.job_id,
                "appliance_id": appliance.id,
                "gpio_pin": appliance.gpio_pin,
                "action": job.action,
            },
            replace_existing=True,
            misfire_grace_time=60,  # Allow up to 60s late execution
        )
        logger.info("[SCHEDULER] Registered job %s (%s)", job.job_id, job.label)
        return True

    except Exception as exc:  # noqa: BLE001
        logger.error("[SCHEDULER] Failed to register job %s: %s", job.job_id, exc)
        return False


def unregister_job(job_id: str) -> None:
    """Remove a job from the scheduler if it exists."""
    try:
        _scheduler.remove_job(job_id)
        logger.info("[SCHEDULER] Removed job %s", job_id)
    except Exception:  # noqa: BLE001
        pass  # Job may not exist if scheduler was restarted


def load_jobs_from_db(db: Session) -> int:
    """
    Load all enabled ScheduleJob rows from the database and register them.
    Called once during startup. Returns count of successfully registered jobs.
    """
    jobs = (
        db.query(ScheduleJob)
        .filter(ScheduleJob.is_enabled == True)  # noqa: E712
        .all()
    )

    count = 0
    for job in jobs:
        if job.appliance and register_job(job, job.appliance):
            count += 1

    logger.info("[SCHEDULER] Loaded %d/%d jobs from database.", count, len(jobs))
    return count
