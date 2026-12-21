"""Daily usage and quota tracking per provider and capability (FR-G-06)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.gateway.models import ProviderConfig
from app.models.entities import ProviderUsageLedger


@dataclass
class UsageCounters:
    """In-memory daily counters for fast pre-flight quota checks."""

    requests: int = 0
    tokens: int = 0
    audio_seconds: float = 0.0
    neurons: int = 0
    errors: int = 0


class QuotaTracker:
    """Tracks requests, tokens, audio seconds, and neurons per provider/day."""

    def __init__(self) -> None:
        self._daily: dict[tuple[date, str, str], UsageCounters] = {}

    @staticmethod
    def _today() -> date:
        return datetime.now(UTC).date()

    def get_counters(self, provider: str, capability: str) -> UsageCounters:
        """Return current UTC day usage counters."""
        key = (self._today(), provider, capability)
        counters = self._daily.get(key)
        if counters is None:
            counters = UsageCounters()
            self._daily[key] = counters
        return counters

    def is_within_quota(self, config: ProviderConfig, capability: str) -> tuple[bool, str | None]:
        """Check whether configured daily limits still have headroom before calling."""
        counters = self.get_counters(config.name, capability)
        limits = config.rate_limits
        if limits.rpd is not None and counters.requests >= limits.rpd:
            return False, f"daily request limit reached ({counters.requests}/{limits.rpd})"
        if limits.daily_tokens is not None and counters.tokens >= limits.daily_tokens:
            return False, f"daily token limit reached ({counters.tokens}/{limits.daily_tokens})"
        if (
            limits.daily_audio_seconds is not None
            and counters.audio_seconds >= limits.daily_audio_seconds
        ):
            return (
                False,
                f"daily audio seconds reached ({counters.audio_seconds}/"
                f"{limits.daily_audio_seconds})",
            )
        if limits.daily_neurons is not None and counters.neurons >= limits.daily_neurons:
            return False, f"daily neuron limit reached ({counters.neurons}/{limits.daily_neurons})"
        return True, None

    def remaining_requests(self, config: ProviderConfig, capability: str) -> int | None:
        """Estimate remaining requests for today, if rpd is configured."""
        if config.rate_limits.rpd is None:
            return None
        used = self.get_counters(config.name, capability).requests
        return max(0, config.rate_limits.rpd - used)

    def record_usage(
        self,
        *,
        provider: str,
        capability: str,
        requests: int = 1,
        tokens: int = 0,
        audio_seconds: float = 0.0,
        neurons: int = 0,
        errors: int = 0,
    ) -> UsageCounters:
        """Increment in-memory counters for today."""
        counters = self.get_counters(provider, capability)
        counters.requests += requests
        counters.tokens += tokens
        counters.audio_seconds += audio_seconds
        counters.neurons += neurons
        counters.errors += errors
        return counters

    def set_usage_override(
        self,
        *,
        provider: str,
        capability: str,
        requests: int = 0,
        tokens: int = 0,
        audio_seconds: float = 0.0,
        neurons: int = 0,
    ) -> None:
        """Explicitly set counters (used by tests such as IT-04 quota simulation)."""
        counters = self.get_counters(provider, capability)
        counters.requests = requests
        counters.tokens = tokens
        counters.audio_seconds = audio_seconds
        counters.neurons = neurons

    async def flush_to_db(
        self,
        session: AsyncSession,
        *,
        provider: str,
        capability: str,
        model: str,
    ) -> None:
        """Persist today's counters to provider_usage_ledger."""
        today = self._today()
        counters = self.get_counters(provider, capability)
        stmt = select(ProviderUsageLedger).where(
            ProviderUsageLedger.provider == provider,
            ProviderUsageLedger.capability == capability,
            ProviderUsageLedger.usage_date == today,
        )
        res = await session.execute(stmt)
        row = res.scalar_one_or_none()
        if row is None:
            row = ProviderUsageLedger(
                provider=provider,
                capability=capability,
                model=model,
                usage_date=today,
            )
            session.add(row)
        row.model = model
        row.requests_count = counters.requests
        row.tokens_used = counters.tokens
        row.audio_seconds = counters.audio_seconds
        row.neurons_used = counters.neurons
        row.errors_count = counters.errors
        await session.commit()
