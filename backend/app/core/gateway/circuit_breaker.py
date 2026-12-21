"""Circuit breaker state machine per (capability, provider) (FR-G-05)."""

from __future__ import annotations

import time
from dataclasses import dataclass


@dataclass
class _BreakerState:
    consecutive_failures: int = 0
    open_until: float = 0.0
    last_error: str | None = None


class CircuitBreaker:
    """Tracks provider failures and skips failing providers during cooldown."""

    def __init__(self, *, failure_threshold: int = 3, cooldown_seconds: int = 300) -> None:
        self.failure_threshold = max(1, failure_threshold)
        self.cooldown_seconds = max(1, cooldown_seconds)
        self._states: dict[tuple[str, str], _BreakerState] = {}

    def _get(self, capability: str, provider_name: str) -> _BreakerState:
        key = (capability, provider_name)
        state = self._states.get(key)
        if state is None:
            state = _BreakerState()
            self._states[key] = state
        return state

    def is_open(self, capability: str, provider_name: str) -> bool:
        """Return True if the circuit is currently open and cooldown has not elapsed."""
        state = self._get(capability, provider_name)
        if state.open_until <= 0.0:
            return False
        now = time.monotonic()
        if now >= state.open_until:
            # Cooldown elapsed -> allow half-open probe
            state.open_until = 0.0
            state.consecutive_failures = max(0, self.failure_threshold - 1)
            return False
        return True

    def cooldown_remaining(self, capability: str, provider_name: str) -> float:
        """Remaining seconds before a tripped circuit breaker allows probing."""
        state = self._get(capability, provider_name)
        if state.open_until <= 0.0:
            return 0.0
        remaining = state.open_until - time.monotonic()
        return max(0.0, round(remaining, 2))

    def record_success(self, capability: str, provider_name: str) -> None:
        """Reset failure count and close the circuit."""
        state = self._get(capability, provider_name)
        state.consecutive_failures = 0
        state.open_until = 0.0
        state.last_error = None

    def record_failure(
        self,
        capability: str,
        provider_name: str,
        reason: str,
        *,
        immediate_open: bool = False,
    ) -> bool:
        """Record a failure and return True if the circuit just tripped open."""
        state = self._get(capability, provider_name)
        state.consecutive_failures += 1
        state.last_error = reason
        if immediate_open or state.consecutive_failures >= self.failure_threshold:
            state.open_until = time.monotonic() + self.cooldown_seconds
            return True
        return False

    def reset(self, capability: str, provider_name: str) -> None:
        """Manually reset a circuit breaker (used by admin override)."""
        self._states[(capability, provider_name)] = _BreakerState()

    def last_error(self, capability: str, provider_name: str) -> str | None:
        """Return the last recorded error for diagnostics."""
        return self._get(capability, provider_name).last_error
