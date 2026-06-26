"""
ngrok_service.py — Pyngrok tunnel lifecycle management.

Provides start/stop for a public HTTPS tunnel via Ngrok.
The public URL is stored in SystemConfig so it persists across restarts
and is visible in the dashboard settings page.

Gracefully handles:
  - Missing authtoken (logs warning, skips tunnel)
  - Ngrok not installed (ImportError caught)
  - Network failures during tunnel creation
"""

import logging
from typing import Optional

logger = logging.getLogger(__name__)

_tunnel = None          # Active pyngrok tunnel object
_public_url: Optional[str] = None


def start_tunnel(port: int, authtoken: str) -> Optional[str]:
    """
    Start an Ngrok HTTPS tunnel on the given port.
    Returns the public URL or None on failure.
    """
    global _tunnel, _public_url

    if not authtoken:
        logger.warning("[NGROK] No authtoken configured. Tunnel not started.")
        return None

    try:
        from pyngrok import ngrok, conf  # noqa: PLC0415

        conf.get_default().auth_token = authtoken
        _tunnel = ngrok.connect(port, "http")
        _public_url = _tunnel.public_url

        # Prefer HTTPS URL
        if _public_url and _public_url.startswith("http://"):
            _public_url = _public_url.replace("http://", "https://", 1)

        logger.info("[NGROK] Tunnel active: %s → localhost:%d", _public_url, port)
        return _public_url

    except ImportError:
        logger.error("[NGROK] pyngrok is not installed. Run: pip install pyngrok")
        return None
    except Exception as exc:  # noqa: BLE001
        logger.error("[NGROK] Failed to start tunnel: %s", exc)
        return None


def stop_tunnel() -> None:
    """Disconnect and clean up the active Ngrok tunnel."""
    global _tunnel, _public_url

    if _tunnel is None:
        return

    try:
        from pyngrok import ngrok  # noqa: PLC0415
        ngrok.disconnect(_tunnel.public_url)
        ngrok.kill()
        logger.info("[NGROK] Tunnel stopped.")
    except Exception as exc:  # noqa: BLE001
        logger.warning("[NGROK] Error stopping tunnel: %s", exc)
    finally:
        _tunnel = None
        _public_url = None


def get_public_url() -> Optional[str]:
    """Return the current public URL, or None if tunnel is not active."""
    return _public_url


def is_running() -> bool:
    """Return True if a tunnel is currently active."""
    return _tunnel is not None
