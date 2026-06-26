"""
schemas.py — Pydantic request/response schemas for all API endpoints.

Keeping schemas separate from ORM models (models.py) follows the
principle of separating DB concerns from API contracts.
"""

from datetime import datetime
from typing import Literal, Optional
from pydantic import BaseModel, Field, field_validator


# ── Auth Schemas ──────────────────────────────────────────────────────────────

class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=6, max_length=128)


# ── Appliance Schemas ─────────────────────────────────────────────────────────

class ApplianceResponse(BaseModel):
    id: int
    channel_number: int
    gpio_pin: int
    name: str
    is_active: bool
    current_state: bool  # True = ON

    model_config = {"from_attributes": True}


class ApplianceUpdateRequest(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=128)
    is_active: Optional[bool] = None


class ToggleResponse(BaseModel):
    id: int
    channel_number: int
    name: str
    current_state: bool
    message: str


# ── Schedule Schemas ──────────────────────────────────────────────────────────

class ScheduleCreateRequest(BaseModel):
    appliance_id: int
    label: str = Field(..., min_length=1, max_length=128)
    action: Literal["ON", "OFF"]
    trigger_type: Literal["cron", "interval"]
    cron_expression: Optional[str] = Field(
        None,
        description='Cron string e.g. "0 8 * * 1-5" (weekdays at 08:00)',
        examples=["0 8 * * *"],
    )
    interval_seconds: Optional[int] = Field(
        None,
        ge=10,
        description="Interval in seconds (minimum 10s)",
    )

    @field_validator("cron_expression", "interval_seconds", mode="before")
    @classmethod
    def validate_trigger_pair(cls, v, info):
        # Cross-field validation handled in router
        return v


class ScheduleResponse(BaseModel):
    id: int
    appliance_id: int
    appliance_name: str
    label: str
    action: str
    trigger_type: str
    cron_expression: Optional[str]
    interval_seconds: Optional[int]
    is_enabled: bool
    created_at: datetime
    last_run_at: Optional[datetime]

    model_config = {"from_attributes": True}


class ScheduleToggleRequest(BaseModel):
    is_enabled: bool


# ── Wizard Schemas ────────────────────────────────────────────────────────────

class WifiConfigRequest(BaseModel):
    ssid: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=8, max_length=64)


class ChannelCountRequest(BaseModel):
    count: int = Field(..., ge=1, le=8)


class ApplianceNameItem(BaseModel):
    channel: int = Field(..., ge=1, le=8)
    name: str = Field(..., min_length=1, max_length=128)


class ApplianceNamingRequest(BaseModel):
    appliances: list[ApplianceNameItem]


# ── System Info Schemas ───────────────────────────────────────────────────────

class SystemInfoResponse(BaseModel):
    local_ip: str
    uptime_seconds: float
    ngrok_url: Optional[str]
    ngrok_enabled: bool
    setup_complete: bool
    channel_count: int
    python_version: str
    platform: str


class NgrokToggleRequest(BaseModel):
    enabled: bool


class WifiUpdateRequest(BaseModel):
    ssid: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=8, max_length=64)
