"""
config.py — Application settings loaded from environment variables / .env file.
All configurable values live here; no magic strings scattered in modules.
"""

import secrets
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # ── Server ──────────────────────────────────────────────────────────────
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    DEBUG: bool = False

    # ── Security ─────────────────────────────────────────────────────────────
    SECRET_KEY: str = secrets.token_hex(32)  # Override in .env on production
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440  # 24 hours

    # ── Database ─────────────────────────────────────────────────────────────
    DATABASE_URL: str = "sqlite:///./data/auto_switch.db"

    # ── Hardware ─────────────────────────────────────────────────────────────
    # Set MOCK_GPIO=true when developing on non-Pi hardware
    MOCK_GPIO: bool = False

    # BCM pin numbers for relay channels 1-8
    GPIO_PINS: list[int] = [17, 18, 27, 22, 23, 24, 25, 4]

    # ── Ngrok ────────────────────────────────────────────────────────────────
    NGROK_AUTHTOKEN: str = ""        # Set in .env to enable public tunnel
    NGROK_ENABLED: bool = False      # Toggle at runtime via settings page

    # ── Default Admin Credentials ────────────────────────────────────────────
    DEFAULT_ADMIN_USERNAME: str = "admin"
    DEFAULT_ADMIN_PASSWORD: str = "123456"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache()
def get_settings() -> Settings:
    """Return cached singleton Settings instance."""
    return Settings()
