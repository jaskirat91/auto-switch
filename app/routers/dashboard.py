"""
dashboard.py — Dashboard, settings, and system info router.

Endpoints:
  GET /dashboard            → Main control panel
  GET /dashboard/schedules  → Schedule manager page
  GET /dashboard/settings   → Settings page
  GET /api/system-info      → System info JSON
  POST /api/ngrok/toggle    → Enable/disable Ngrok tunnel
  POST /api/wifi/update     → Display updated nmcli command
"""

import logging
import platform
import socket
import time
from typing import Optional

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import ApplianceConfig, ScheduleJob, SystemConfig, User
from app.schemas import SystemInfoResponse, NgrokToggleRequest
from app.services.auth_service import get_current_user
from app.services import ngrok_service

logger = logging.getLogger(__name__)
settings = get_settings()

router = APIRouter(tags=["Dashboard"])
templates = Jinja2Templates(directory="app/templates")

# Track server start time for uptime calculation
_start_time = time.time()


def _get_local_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:  # noqa: BLE001
        return "127.0.0.1"


def _get_config(db: Session, key: str, default: str = "") -> str:
    row = db.query(SystemConfig).filter(SystemConfig.key == key).first()
    return row.value if row else default


def _set_config(db: Session, key: str, value: str) -> None:
    row = db.query(SystemConfig).filter(SystemConfig.key == key).first()
    if row:
        row.value = value
    else:
        db.add(SystemConfig(key=key, value=value))
    db.commit()


# ── Dashboard Pages ───────────────────────────────────────────────────────────

@router.get("/dashboard", response_class=HTMLResponse)
async def dashboard_home(request: Request, db: Session = Depends(get_db)):
    """Main control panel — relay toggle grid."""
    from app.hardware.gpio_controller import get_gpio_controller  # noqa: PLC0415
    gpio = get_gpio_controller()
    appliances = db.query(ApplianceConfig).order_by(ApplianceConfig.channel_number).all()

    # Sync live GPIO states
    appliance_data = []
    for ap in appliances:
        try:
            live = gpio.get_status(ap.gpio_pin)
            if live != ap.current_state:
                ap.current_state = live
                db.commit()
        except Exception:  # noqa: BLE001
            live = ap.current_state
        appliance_data.append(ap)

    local_ip = _get_local_ip()
    ngrok_url = ngrok_service.get_public_url() or _get_config(db, "ngrok_public_url")

    return templates.TemplateResponse(
        "dashboard/index.html",
        {
            "request": request,
            "appliances": appliance_data,
            "local_ip": local_ip,
            "ngrok_url": ngrok_url,
            "page": "dashboard",
        },
    )


@router.get("/dashboard/schedules", response_class=HTMLResponse)
async def dashboard_schedules(request: Request, db: Session = Depends(get_db)):
    """Schedule manager page."""
    schedules = db.query(ScheduleJob).order_by(ScheduleJob.id).all()
    appliances = db.query(ApplianceConfig).filter(
        ApplianceConfig.is_active == True  # noqa: E712
    ).order_by(ApplianceConfig.channel_number).all()

    return templates.TemplateResponse(
        "dashboard/schedules.html",
        {
            "request": request,
            "schedules": schedules,
            "appliances": appliances,
            "page": "schedules",
        },
    )


@router.get("/dashboard/settings", response_class=HTMLResponse)
async def dashboard_settings(request: Request, db: Session = Depends(get_db)):
    """Settings page — password, appliance names, Wi-Fi, Ngrok."""
    appliances = db.query(ApplianceConfig).order_by(ApplianceConfig.channel_number).all()
    wifi_ssid = _get_config(db, "wifi_ssid", "")
    ngrok_enabled = _get_config(db, "ngrok_enabled", "false") == "true"
    ngrok_url = ngrok_service.get_public_url() or _get_config(db, "ngrok_public_url", "")
    local_ip = _get_local_ip()
    uptime = int(time.time() - _start_time)

    return templates.TemplateResponse(
        "dashboard/settings.html",
        {
            "request": request,
            "appliances": appliances,
            "wifi_ssid": wifi_ssid,
            "ngrok_enabled": ngrok_enabled,
            "ngrok_url": ngrok_url,
            "local_ip": local_ip,
            "uptime_seconds": uptime,
            "platform": platform.platform(),
            "python_version": platform.python_version(),
            "page": "settings",
        },
    )


# ── API Endpoints ─────────────────────────────────────────────────────────────

@router.get(
    "/api/system-info",
    response_model=SystemInfoResponse,
    tags=["System"],
    summary="Get system information",
)
def get_system_info(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> SystemInfoResponse:
    """Return system diagnostics including uptime, IP, and Ngrok URL."""
    return SystemInfoResponse(
        local_ip=_get_local_ip(),
        uptime_seconds=time.time() - _start_time,
        ngrok_url=ngrok_service.get_public_url(),
        ngrok_enabled=ngrok_service.is_running(),
        setup_complete=_get_config(db, "setup_complete", "false") == "true",
        channel_count=int(_get_config(db, "channel_count", "8")),
        python_version=platform.python_version(),
        platform=platform.platform(),
    )


@router.post("/api/ngrok/toggle", tags=["System"], summary="Start or stop Ngrok tunnel")
def toggle_ngrok(
    request: NgrokToggleRequest,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> dict:
    """Enable or disable the Ngrok public tunnel at runtime."""
    if request.enabled:
        if not settings.NGROK_AUTHTOKEN:
            return {"error": "NGROK_AUTHTOKEN is not configured in .env"}
        url = ngrok_service.start_tunnel(settings.PORT, settings.NGROK_AUTHTOKEN)
        if url:
            _set_config(db, "ngrok_public_url", url)
            _set_config(db, "ngrok_enabled", "true")
            return {"enabled": True, "url": url}
        return {"error": "Failed to start Ngrok tunnel. Check logs."}
    else:
        ngrok_service.stop_tunnel()
        _set_config(db, "ngrok_enabled", "false")
        _set_config(db, "ngrok_public_url", "")
        return {"enabled": False}


@router.post("/api/wifi/update", tags=["System"], summary="Generate Wi-Fi update command")
def update_wifi(
    ssid: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> dict:
    """
    Generate and display the nmcli command to update Wi-Fi.
    Does NOT execute it directly — user copies and runs it manually.
    """
    nmcli_cmd = f'sudo nmcli device wifi connect "{ssid}" password "{password}"'
    _set_config(db, "wifi_ssid", ssid)
    _set_config(db, "wifi_nmcli_cmd", nmcli_cmd)
    return {"command": nmcli_cmd, "note": "Run this command in a terminal on the Raspberry Pi"}
