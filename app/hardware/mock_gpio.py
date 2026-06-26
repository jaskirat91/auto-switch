"""
mock_gpio.py — Software mock for GPIO operations on non-Pi hardware.

This module provides an identical interface to GPIOController so that
the entire application can be developed and tested on macOS/Linux without
a physical Raspberry Pi or relay board.

State is stored in-memory and printed to stdout for easy debugging.
"""

import logging
from typing import Dict

logger = logging.getLogger(__name__)


class MockGPIOController:
    """
    Drop-in replacement for GPIOController that simulates relay state
    in memory. Automatically selected when MOCK_GPIO=true or when
    running on non-ARM hardware.
    """

    def __init__(self):
        self._state: Dict[int, bool] = {}  # gpio_pin -> True(ON) / False(OFF)
        self._initialized = False

    def initialize(self, channels: list[dict]) -> None:
        """
        Simulate GPIO setup.
        channels: list of {"gpio_pin": int, "channel_number": int}
        """
        for ch in channels:
            pin = ch["gpio_pin"]
            self._state[pin] = False  # All OFF by default
        self._initialized = True
        logger.info(
            "[MOCK GPIO] Initialized %d channels: %s",
            len(channels),
            [c["gpio_pin"] for c in channels],
        )

    def turn_on(self, gpio_pin: int) -> None:
        """Simulate turning ON relay on given BCM pin."""
        self._check_initialized()
        self._check_pin(gpio_pin)
        self._state[gpio_pin] = True
        logger.info("[MOCK GPIO] PIN %d → ON  ✓", gpio_pin)

    def turn_off(self, gpio_pin: int) -> None:
        """Simulate turning OFF relay on given BCM pin."""
        self._check_initialized()
        self._check_pin(gpio_pin)
        self._state[gpio_pin] = False
        logger.info("[MOCK GPIO] PIN %d → OFF ✓", gpio_pin)

    def get_status(self, gpio_pin: int) -> bool:
        """Return current simulated state (True = ON) for a pin."""
        self._check_initialized()
        self._check_pin(gpio_pin)
        return self._state[gpio_pin]

    def get_all_states(self) -> Dict[int, bool]:
        """Return a copy of the full state dict for diagnostics."""
        return dict(self._state)

    def cleanup(self) -> None:
        """Reset all channels to OFF (mirrors RPi.GPIO.cleanup behaviour)."""
        for pin in self._state:
            self._state[pin] = False
        self._initialized = False
        logger.info("[MOCK GPIO] Cleanup complete — all channels reset to OFF")

    # ── Internal helpers ──────────────────────────────────────────────────────

    def _check_initialized(self) -> None:
        if not self._initialized:
            raise RuntimeError("MockGPIOController.initialize() must be called before use.")

    def _check_pin(self, gpio_pin: int) -> None:
        if gpio_pin not in self._state:
            raise ValueError(f"GPIO pin {gpio_pin} is not registered. Did you call initialize()?")
