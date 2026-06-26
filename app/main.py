"""
main.py — FastAPI application factory with full startup/shutdown lifecycle.

Startup sequence:
  1. Create all DB tables (if not exist)
  2. Ensure default admin user exists
  3. Detect hardware → initialize GPIO controller
  4. Re-initialize GPIO pins if setup is complete
  5. Load and register APScheduler jobs from DB
  6. Start Ngrok tunnel if configured and enabled

Shutdown:
  1. Stop APScheduler gracefully
  2. Stop Ngrok tunnel
  3. Cleanup GPIO pins (all OFF)
"""

import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.config import get_settings
from app.database import SessionLocal, engine
from app.models import Base, SystemConfig

settings = get_settings()

# ── Logging configuration ──────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.DEBUG if settings.DEBUG else logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


# ── Application Lifespan ───────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    """AsyncIO lifespan context — replaces deprecated @app.on_event handlers."""

    # ── STARTUP ───────────────────────────────────────────────────────────────
    logger.info("=" * 60)
    logger.info("  Auto-Switch Relay Controller — Starting Up")
    logger.info("=" * 60)

    # 1. Create DB tables
    Base.metadata.create_all(bind=engine)
    logger.info("[STARTUP] Database tables created/verified.")

    db = SessionLocal()
    try:
        # 2. Ensure default admin
        from app.services.auth_service import ensure_default_admin  # noqa: PLC0415
        ensure_default_admin(db)

        # 3. Initialize GPIO controller
        from app.hardware.gpio_controller import get_gpio_controller  # noqa: PLC0415
        gpio = get_gpio_controller(mock=settings.MOCK_GPIO)

        # 4. If setup is complete, initialize GPIO pins from DB
        setup_row = db.query(SystemConfig).filter(SystemConfig.key == "setup_complete").first()
        setup_complete = setup_row and setup_row.value == "true"

        if setup_complete:
            from app.models import ApplianceConfig  # noqa: PLC0415
            appliances = db.query(ApplianceConfig).filter(
                ApplianceConfig.is_active == True  # noqa: E712
            ).all()

            if appliances:
                channels = [
                    {"gpio_pin": a.gpio_pin, "channel_number": a.channel_number}
                    for a in appliances
                ]
                gpio.initialize(channels)
                logger.info("[STARTUP] GPIO initialized with %d channels.", len(channels))

                # Ensure all relays reflect DB state (safe defaults)
                for ap in appliances:
                    try:
                        if ap.current_state:
                            gpio.turn_on(ap.gpio_pin)
                        else:
                            gpio.turn_off(ap.gpio_pin)
                    except Exception:  # noqa: BLE001
                        pass

            # 5. Load APScheduler jobs
            from app.services.scheduler_service import (  # noqa: PLC0415
                load_jobs_from_db, start_scheduler
            )
            start_scheduler()
            count = load_jobs_from_db(db)
            logger.info("[STARTUP] Loaded %d scheduled jobs.", count)

            # 6. Start Ngrok if enabled
            ngrok_enabled_row = db.query(SystemConfig).filter(
                SystemConfig.key == "ngrok_enabled"
            ).first()
            if ngrok_enabled_row and ngrok_enabled_row.value == "true":
                if settings.NGROK_AUTHTOKEN:
                    from app.services.ngrok_service import start_tunnel  # noqa: PLC0415
                    url = start_tunnel(settings.PORT, settings.NGROK_AUTHTOKEN)
                    if url:
                        ngrok_row = db.query(SystemConfig).filter(
                            SystemConfig.key == "ngrok_public_url"
                        ).first()
                        if ngrok_row:
                            ngrok_row.value = url
                        else:
                            db.add(SystemConfig(key="ngrok_public_url", value=url))
                        db.commit()
                        logger.info("[STARTUP] Ngrok tunnel active: %s", url)
        else:
            from app.services.scheduler_service import start_scheduler  # noqa: PLC0415
            start_scheduler()
            logger.info("[STARTUP] First-run mode — serving onboarding wizard.")

    finally:
        db.close()

    logger.info("[STARTUP] Server ready on http://%s:%d", settings.HOST, settings.PORT)
    logger.info("[STARTUP] API docs: http://%s:%d/docs", settings.HOST, settings.PORT)

    yield  # ── Application runs here ──────────────────────────────────────────

    # ── SHUTDOWN ──────────────────────────────────────────────────────────────
    logger.info("[SHUTDOWN] Stopping services...")

    from app.services.scheduler_service import shutdown_scheduler  # noqa: PLC0415
    shutdown_scheduler()

    from app.services.ngrok_service import stop_tunnel  # noqa: PLC0415
    stop_tunnel()

    try:
        from app.hardware.gpio_controller import get_gpio_controller, reset_gpio_instance  # noqa: PLC0415
        get_gpio_controller().cleanup()
        reset_gpio_instance()
    except Exception:  # noqa: BLE001
        pass

    logger.info("[SHUTDOWN] Clean shutdown complete.")


# ── FastAPI Application ────────────────────────────────────────────────────────

app = FastAPI(
    title="Auto-Switch Relay Controller",
    description=(
        "REST API for controlling an 8-channel relay board on Raspberry Pi. "
        "Provides JWT-authenticated endpoints for relay control, scheduling, "
        "and system management."
    ),
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

templates = Jinja2Templates(directory="app/templates")

# ── Include Routers ────────────────────────────────────────────────────────────
from app.routers import auth, appliances, schedules, wizard, dashboard  # noqa: E402

app.include_router(auth.router)
app.include_router(appliances.router)
app.include_router(schedules.router)
app.include_router(wizard.router)
app.include_router(dashboard.router)


# ── Root redirect ─────────────────────────────────────────────────────────────

@app.get("/", include_in_schema=False)
async def root(request: Request):
    """
    Redirect root URL:
      - If setup is complete → /dashboard
      - Otherwise → /wizard/step1 (onboarding wizard)
    """
    db = SessionLocal()
    try:
        row = db.query(SystemConfig).filter(SystemConfig.key == "setup_complete").first()
        setup_complete = row and row.value == "true"
    finally:
        db.close()

    if setup_complete:
        return RedirectResponse(url="/dashboard", status_code=302)
    return RedirectResponse(url="/wizard/step1", status_code=302)


@app.get("/health", tags=["System"], summary="Health check")
def health_check() -> dict:
    """Simple health check endpoint for monitoring and systemd watchdog."""
    return {"status": "ok", "timestamp": time.time()}
