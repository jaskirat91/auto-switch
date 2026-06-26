"""
gpio_controller.py — Real RPi.GPIO hardware controller + factory function.

Architecture:
  - GPIOController wraps RPi.GPIO for direct relay board control.
  - get_gpio_controller() is the factory: it auto-detects the platform
    and returns either a real GPIOController or MockGPIOController.
  - A single shared instance is stored in _gpio_instance so all routers
    share the same controller without needing to pass it around.

Relay board convention:
  Most 8-channel relay boards are ACTIVE LOW:
    GPIO.LOW  → relay coil energised → contact CLOSED → appliance ON
    GPIO.HIGH → relay coil de-energised → contact OPEN → appliance OFF

  Set RELAY_ACTIVE_LOW = True (default). For active-high boards, set False.
"""

import logging
import platform
from typing import Dict, Optional

logger = logging.getLogger(__name__)

# Active-low is the dominant convention for cheap relay modules.
# Flip this constant if your board is active-high.
RELAY_ACTIVE_LOW: bool = True


class GPIOController:
    """Real Raspberry Pi GPIO controller using RPi.GPIO (BCM mode)."""

    def __init__(self):
        import RPi.GPIO as GPIO  # noqa: N813 — only imported on Pi
        self._GPIO = GPIO
        self._state: Dict[int, bool] = {}
        self._initialized = False

    def initialize(self, channels: list[dict]) -> None:
        """
        Set up GPIO pins in BCM mode with pull-up resistors.
        channels: list of {"gpio_pin": int, "channel_number": int}
        """
        GPIO = self._GPIO
        GPIO.setmode(GPIO.BCM)
        GPIO.setwarnings(False)

        for ch in channels:
            pin = ch["gpio_pin"]
            GPIO.setup(pin, GPIO.OUT, initial=GPIO.HIGH if RELAY_ACTIVE_LOW else GPIO.LOW)
            self._state[pin] = False  # Logical state: all OFF

        self._initialized = True
        logger.info(
            "[GPIO] Initialized %d channels (BCM mode, active-%s): %s",
            len(channels),
            "low" if RELAY_ACTIVE_LOW else "high",
            [c["gpio_pin"] for c in channels],
        )

    def turn_on(self, gpio_pin: int) -> None:
        """Energise relay coil → appliance ON."""
        self._check_initialized()
        self._check_pin(gpio_pin)
        level = self._GPIO.LOW if RELAY_ACTIVE_LOW else self._GPIO.HIGH
        self._GPIO.output(gpio_pin, level)
        self._state[gpio_pin] = True
        logger.info("[GPIO] PIN %d → ON", gpio_pin)

    def turn_off(self, gpio_pin: int) -> None:
        """De-energise relay coil → appliance OFF."""
        self._check_initialized()
        self._check_pin(gpio_pin)
        level = self._GPIO.HIGH if RELAY_ACTIVE_LOW else self._GPIO.LOW
        self._GPIO.output(gpio_pin, level)
        self._state[gpio_pin] = False
        logger.info("[GPIO] PIN %d → OFF", gpio_pin)

    def get_status(self, gpio_pin: int) -> bool:
        """Return logical ON/OFF state (True = ON)."""
        self._check_initialized()
        self._check_pin(gpio_pin)
        return self._state[gpio_pin]

    def get_all_states(self) -> Dict[int, bool]:
        return dict(self._state)

    def cleanup(self) -> None:
        """Safe shutdown: turn all relays OFF then release GPIO resources."""
        for pin in list(self._state.keys()):
            try:
                self.turn_off(pin)
            except Exception:  # noqa: BLE001
                pass
        self._GPIO.cleanup()
        self._initialized = False
        logger.info("[GPIO] Cleanup complete.")

    # ── Internal helpers ──────────────────────────────────────────────────────

    def _check_initialized(self) -> None:
        if not self._initialized:
            raise RuntimeError("GPIOController.initialize() must be called before use.")

    def _check_pin(self, gpio_pin: int) -> None:
        if gpio_pin not in self._state:
            raise ValueError(f"GPIO pin {gpio_pin} is not registered.")


# ── Module-level shared instance ──────────────────────────────────────────────

_gpio_instance: Optional[object] = None


def get_gpio_controller(mock: bool = False):
    """
    Factory that returns the shared GPIO controller instance.
    Auto-detects Pi hardware; falls back to mock on non-ARM platforms.
    """
    global _gpio_instance
    if _gpio_instance is not None:
        return _gpio_instance

    machine = platform.machine().lower()
    is_pi = machine.startswith("arm") or machine.startswith("aarch")

    if mock or not is_pi:
        if not mock:
            logger.warning(
                "[GPIO] Non-Pi hardware detected (%s). Using MockGPIOController.", machine
            )
        from app.hardware.mock_gpio import MockGPIOController
        _gpio_instance = MockGPIOController()
    else:
        try:
            _gpio_instance = GPIOController()
        except ImportError:
            logger.error("[GPIO] RPi.GPIO not installed! Falling back to mock.")
            from app.hardware.mock_gpio import MockGPIOController
            _gpio_instance = MockGPIOController()

    return _gpio_instance


def reset_gpio_instance() -> None:
    """Reset the singleton (used in testing)."""
    global _gpio_instance
    _gpio_instance = None
