"""
models.py — SQLAlchemy ORM models for all persistent data.

Tables:
  users            — Admin credentials
  appliance_configs — Channel definitions, names, and live state
  schedule_jobs    — Automated relay actions (cron / interval)
  system_configs   — Key-value store for wizard state, Wi-Fi SSID, etc.
"""

from datetime import datetime
from sqlalchemy import (
    Boolean, Column, DateTime, ForeignKey,
    Integer, String, Text, func,
)
from sqlalchemy.orm import relationship

from app.database import Base


class User(Base):
    """Single admin user with bcrypt-hashed password."""
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(64), unique=True, nullable=False, index=True)
    hashed_password = Column(String(256), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())


class ApplianceConfig(Base):
    """
    One row per relay channel (max 8).
    channel_number: 1-based logical channel (1–8).
    gpio_pin: BCM pin number on the Pi.
    current_state: True = ON, False = OFF.
    """
    __tablename__ = "appliance_configs"

    id = Column(Integer, primary_key=True, index=True)
    channel_number = Column(Integer, unique=True, nullable=False)
    gpio_pin = Column(Integer, unique=True, nullable=False)
    name = Column(String(128), nullable=False, default="Appliance")
    is_active = Column(Boolean, default=True, nullable=False)
    current_state = Column(Boolean, default=False, nullable=False)  # OFF by default
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    # Relationship back to schedules
    schedules = relationship("ScheduleJob", back_populates="appliance", cascade="all, delete-orphan")


class ScheduleJob(Base):
    """
    APScheduler job persisted in SQLite.
    Supports two trigger modes:
      - cron:     cron_expression = "0 8 * * *" (daily at 8 AM)
      - interval: interval_seconds = 3600 (every hour)
    """
    __tablename__ = "schedule_jobs"

    id = Column(Integer, primary_key=True, index=True)
    appliance_id = Column(Integer, ForeignKey("appliance_configs.id", ondelete="CASCADE"), nullable=False)
    label = Column(String(128), nullable=False, default="Schedule")
    action = Column(String(8), nullable=False)          # "ON" or "OFF"
    trigger_type = Column(String(16), nullable=False)   # "cron" or "interval"
    cron_expression = Column(String(64), nullable=True)  # e.g. "0 8 * * 1-5"
    interval_seconds = Column(Integer, nullable=True)    # e.g. 3600
    is_enabled = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    last_run_at = Column(DateTime(timezone=True), nullable=True)

    appliance = relationship("ApplianceConfig", back_populates="schedules")

    @property
    def job_id(self) -> str:
        """Unique APScheduler job identifier."""
        return f"schedule_{self.id}"


class SystemConfig(Base):
    """
    Flexible key-value store for system-wide settings.
    Keys used by the application:
      setup_complete    — "true" / "false"
      wifi_ssid         — Last configured SSID
      ngrok_enabled     — "true" / "false"
      ngrok_public_url  — Current active Ngrok URL
      channel_count     — Number of active channels (1-8)
    """
    __tablename__ = "system_configs"

    id = Column(Integer, primary_key=True, index=True)
    key = Column(String(64), unique=True, nullable=False, index=True)
    value = Column(Text, nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
