"""
appliances.py — Appliance control router.

Endpoints:
  GET   /api/appliances          → List all appliances with live GPIO status
  POST  /api/appliances/{id}/toggle → Toggle relay ON/OFF
  PATCH /api/appliances/{id}     → Rename appliance or toggle active status
  GET   /api/status              → Lightweight status JSON (polled by HTMX)
"""

import logging
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.hardware.gpio_controller import get_gpio_controller
from app.models import ApplianceConfig
from app.schemas import ApplianceResponse, ApplianceUpdateRequest, ToggleResponse
from app.services.auth_service import get_current_user
from app.models import User

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/appliances", tags=["Appliances"])


@router.get(
    "",
    response_model=list[ApplianceResponse],
    summary="List all appliances",
)
def list_appliances(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> list[ApplianceResponse]:
    """Return all configured appliances with their current relay state."""
    gpio = get_gpio_controller()
    appliances = db.query(ApplianceConfig).order_by(ApplianceConfig.channel_number).all()

    result = []
    for ap in appliances:
        # Sync DB state with live GPIO state (they should match, but be safe)
        try:
            live_state = gpio.get_status(ap.gpio_pin)
            if live_state != ap.current_state:
                ap.current_state = live_state
                db.commit()
        except Exception:  # noqa: BLE001
            pass  # If GPIO not initialized yet, use DB state
        result.append(ApplianceResponse.model_validate(ap))

    return result


@router.post(
    "/{appliance_id}/toggle",
    response_model=ToggleResponse,
    summary="Toggle appliance ON/OFF",
)
def toggle_appliance(
    appliance_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> ToggleResponse:
    """Toggle the relay for the given appliance ID. Returns new state."""
    appliance = db.query(ApplianceConfig).filter(ApplianceConfig.id == appliance_id).first()
    if not appliance:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appliance not found")

    if not appliance.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This channel is disabled. Enable it in Settings first.",
        )

    gpio = get_gpio_controller()
    new_state = not appliance.current_state

    try:
        if new_state:
            gpio.turn_on(appliance.gpio_pin)
        else:
            gpio.turn_off(appliance.gpio_pin)
    except Exception as exc:
        logger.error("[APPLIANCE] GPIO error on toggle for appliance %d: %s", appliance_id, exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"GPIO error: {exc}",
        )

    appliance.current_state = new_state
    db.commit()

    state_label = "ON" if new_state else "OFF"
    logger.info("[APPLIANCE] '%s' (ch %d) → %s", appliance.name, appliance.channel_number, state_label)

    return ToggleResponse(
        id=appliance.id,
        channel_number=appliance.channel_number,
        name=appliance.name,
        current_state=new_state,
        message=f"{appliance.name} turned {state_label}",
    )


@router.patch(
    "/{appliance_id}",
    response_model=ApplianceResponse,
    summary="Update appliance name or active status",
)
def update_appliance(
    appliance_id: int,
    request: ApplianceUpdateRequest,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> ApplianceResponse:
    """Rename an appliance or toggle its active status."""
    appliance = db.query(ApplianceConfig).filter(ApplianceConfig.id == appliance_id).first()
    if not appliance:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appliance not found")

    if request.name is not None:
        appliance.name = request.name
    if request.is_active is not None:
        # If disabling, turn OFF first
        if not request.is_active and appliance.current_state:
            try:
                get_gpio_controller().turn_off(appliance.gpio_pin)
                appliance.current_state = False
            except Exception:  # noqa: BLE001
                pass
        appliance.is_active = request.is_active

    db.commit()
    db.refresh(appliance)
    return ApplianceResponse.model_validate(appliance)


# ── Lightweight status endpoint for HTMX polling ──────────────────────────────

@router.get(
    "/status",
    tags=["System"],
    summary="Get all appliance states (HTMX polling endpoint)",
)
def get_all_status(db: Session = Depends(get_db)) -> list[dict]:
    """
    Returns minimal state data for all appliances.
    This endpoint intentionally does NOT require auth so the dashboard
    can poll it without re-validating the token on every poll cycle.
    Sensitive control actions still require auth.
    """
    gpio = get_gpio_controller()
    appliances = db.query(ApplianceConfig).order_by(ApplianceConfig.channel_number).all()
    result = []
    for ap in appliances:
        try:
            live = gpio.get_status(ap.gpio_pin)
        except Exception:  # noqa: BLE001
            live = ap.current_state
        result.append({
            "id": ap.id,
            "channel_number": ap.channel_number,
            "name": ap.name,
            "current_state": live,
            "is_active": ap.is_active,
        })
    return result
