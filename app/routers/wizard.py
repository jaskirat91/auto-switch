"""
wizard.py — First-time onboarding wizard router.

Steps:
  GET/POST /wizard/step1  — Wi-Fi configuration (generates nmcli command)
  GET/POST /wizard/step2  — Channel count selection (1-8)
  GET/POST /wizard/step3  — Appliance naming
  GET      /wizard/step4  — Provisioning page (SSE progress stream)
  GET      /wizard/provision — SSE endpoint that performs actual provisioning

Session state is passed via signed JWT-like query params between steps
to avoid server-side session storage (keeps the app stateless).
In practice, we write to the DB at each step.
"""

import asyncio
import json
import logging
import socket
from typing import AsyncGenerator

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import ApplianceConfig, SystemConfig
from app.hardware.gpio_controller import get_gpio_controller

logger = logging.getLogger(__name__)
settings = get_settings()

router = APIRouter(prefix="/wizard", tags=["Wizard"])
templates = Jinja2Templates(directory="app/templates")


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


# ── Step 1: Wi-Fi Configuration ───────────────────────────────────────────────

@router.get("/step1", response_class=HTMLResponse)
async def wizard_step1_get(request: Request):
    return templates.TemplateResponse("wizard/step1_wifi.html", {"request": request})


@router.post("/step1")
async def wizard_step1_post(
    ssid: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
):
    _set_config(db, "wifi_ssid", ssid)
    _set_config(db, "wifi_password", password)  # Stored temporarily for nmcli command display

    # Generate nmcli command — we display it, user runs it manually (safer approach)
    nmcli_cmd = (
        f'sudo nmcli device wifi connect "{ssid}" password "{password}"'
    )
    _set_config(db, "wifi_nmcli_cmd", nmcli_cmd)
    return RedirectResponse(url="/wizard/step2", status_code=303)


# ── Step 2: Channel Count ─────────────────────────────────────────────────────

@router.get("/step2", response_class=HTMLResponse)
async def wizard_step2_get(request: Request, db: Session = Depends(get_db)):
    current_count = _get_config(db, "channel_count", "8")
    return templates.TemplateResponse(
        "wizard/step2_channels.html",
        {"request": request, "current_count": int(current_count)},
    )


@router.post("/step2")
async def wizard_step2_post(
    count: int = Form(...),
    db: Session = Depends(get_db),
):
    count = max(1, min(8, count))
    _set_config(db, "channel_count", str(count))
    return RedirectResponse(url="/wizard/step3", status_code=303)


# ── Step 3: Appliance Naming ──────────────────────────────────────────────────

@router.get("/step3", response_class=HTMLResponse)
async def wizard_step3_get(request: Request, db: Session = Depends(get_db)):
    count = int(_get_config(db, "channel_count", "8"))
    gpio_pins = settings.GPIO_PINS[:count]
    channels = [
        {"number": i + 1, "pin": gpio_pins[i], "name": f"Appliance {i + 1}"}
        for i in range(count)
    ]
    return templates.TemplateResponse(
        "wizard/step3_naming.html",
        {"request": request, "channels": channels},
    )


@router.post("/step3")
async def wizard_step3_post(request: Request, db: Session = Depends(get_db)):
    form_data = await request.form()
    count = int(_get_config(db, "channel_count", "8"))
    gpio_pins = settings.GPIO_PINS[:count]

    # Persist appliance names temporarily in system config
    names = []
    for i in range(count):
        name = form_data.get(f"name_{i+1}", f"Appliance {i+1}")
        names.append({"channel": i + 1, "pin": gpio_pins[i], "name": str(name)})

    _set_config(db, "pending_appliances", json.dumps(names))
    return RedirectResponse(url="/wizard/step4", status_code=303)


# ── Step 4: Provisioning Page ─────────────────────────────────────────────────

@router.get("/step4", response_class=HTMLResponse)
async def wizard_step4_get(request: Request, db: Session = Depends(get_db)):
    wifi_ssid = _get_config(db, "wifi_ssid", "")
    nmcli_cmd = _get_config(db, "wifi_nmcli_cmd", "")
    return templates.TemplateResponse(
        "wizard/step4_provisioning.html",
        {"request": request, "wifi_ssid": wifi_ssid, "nmcli_cmd": nmcli_cmd},
    )


# ── SSE Provisioning Stream ───────────────────────────────────────────────────

@router.get("/provision")
async def wizard_provision(db: Session = Depends(get_db)):
    """
    Server-Sent Events endpoint that performs actual provisioning steps
    and streams progress back to the browser.
    """

    async def event_stream() -> AsyncGenerator[str, None]:
        def sse(step: int, total: int, message: str, done: bool = False, url: str = "") -> str:
            data = json.dumps({
                "step": step, "total": total,
                "message": message, "done": done,
                "url": url,
            })
            return f"data: {data}\n\n"

        try:
            yield sse(1, 6, "Saving configuration to database...")
            await asyncio.sleep(0.5)

            # Step 1: Persist appliance configs
            pending_raw = _get_config(db, "pending_appliances", "[]")
            pending = json.loads(pending_raw)

            # Clear existing appliance rows
            db.query(ApplianceConfig).delete()
            db.commit()

            for idx, ap in enumerate(pending):
                db.add(ApplianceConfig(
                    channel_number=ap["channel"],
                    gpio_pin=ap["pin"],
                    name=ap["name"],
                    is_active=True,
                    current_state=False,
                ))
            db.commit()

            yield sse(2, 6, "Configuration saved ✓")
            await asyncio.sleep(0.5)

            # Step 2: Initialize GPIO
            yield sse(3, 6, "Initializing GPIO pins...")
            await asyncio.sleep(0.5)

            gpio = get_gpio_controller(mock=settings.MOCK_GPIO)
            channels = [{"gpio_pin": ap["pin"], "channel_number": ap["channel"]} for ap in pending]
            gpio.initialize(channels)

            yield sse(4, 6, f"GPIO initialized ({len(pending)} channels) ✓")
            await asyncio.sleep(0.5)

            # Step 3: Load schedules (none yet on first setup)
            yield sse(5, 6, "Starting scheduler...")
            await asyncio.sleep(0.3)

            # Step 4: Check Ngrok
            ngrok_url = ""
            ngrok_enabled = _get_config(db, "ngrok_enabled", "false") == "true"
            if ngrok_enabled and settings.NGROK_AUTHTOKEN:
                yield sse(5, 6, "Starting Ngrok tunnel...")
                from app.services.ngrok_service import start_tunnel  # noqa: PLC0415
                ngrok_url = start_tunnel(settings.PORT, settings.NGROK_AUTHTOKEN) or ""
                if ngrok_url:
                    _set_config(db, "ngrok_public_url", ngrok_url)

            # Step 5: Mark setup complete
            _set_config(db, "setup_complete", "true")

            # Get local IP
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                s.connect(("8.8.8.8", 80))
                local_ip = s.getsockname()[0]
                s.close()
            except Exception:  # noqa: BLE001
                local_ip = "127.0.0.1"

            local_url = f"http://{local_ip}:{settings.PORT}"

            yield sse(6, 6, "Setup complete! Redirecting to dashboard...", done=True, url=local_url)

        except Exception as exc:  # noqa: BLE001
            logger.error("[WIZARD] Provisioning failed: %s", exc)
            error_data = json.dumps({"error": str(exc)})
            yield f"data: {error_data}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
