"""Typed configuration, result, and error models for LLMGateway."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.core.exceptions import AppError
from app.schemas.contracts import FallbackEvent

CostTier = Literal[
    "local_free",
    "recurring_free_allowance",
    "expiring_signup_credit",
    "paid",
]


class RateLimitsConfig(BaseModel):
    """Configured provider quota/rate limits from providers.yaml."""

    rpm: int | None = None
    rpd: int | None = None
    daily_tokens: int | None = None
    daily_audio_seconds: float | None = None
    daily_neurons: int | None = None
    daily_units: int | None = None
    max_file_mb: int | None = None


class ProviderConfig(BaseModel):
    """Single provider entry inside a capability failover chain."""

    name: str
    provider_type: str
    host: str
    model: str
    base_url: str | None = None
    enabled: bool = True
    env_key: str | None = None
    allows_confidential: bool = False
    account_data_opt_out_verified: bool = False
    cost_tier: CostTier = "recurring_free_allowance"
    terms_verified_at: str | None = None
    timeout_seconds: float = 25.0
    max_retries: int = 2
    rate_limits: RateLimitsConfig = Field(default_factory=RateLimitsConfig)


class CapabilityChainConfig(BaseModel):
    """Failover chain definition for a single capability."""

    chain: list[ProviderConfig] = Field(default_factory=list)


class GatewaySettingsConfig(BaseModel):
    """Global router settings."""

    default_timeout_seconds: float = 25.0
    default_max_retries: int = 2
    default_retry_backoff_seconds: float = 0.5
    circuit_breaker_failure_threshold: int = 3
    circuit_breaker_cooldown_seconds: int = 300
    failover_budget_seconds: float = 10.0


class EmbeddingPolicyConfig(BaseModel):
    """Pinned embedding model & cross-host parity gate settings (FR-M5-01..08)."""

    pinned_model: str = "BAAI/bge-m3"
    embedding_dimension: int = 1024
    max_input_tokens: int = 512
    max_input_chars: int = 2048
    l2_normalize: bool = True
    cross_host_embedding_failover: bool = False
    parity_threshold: float = 0.99


class ProvidersYamlConfig(BaseModel):
    """Top-level schema for backend/config/providers.yaml."""

    settings: GatewaySettingsConfig = Field(default_factory=GatewaySettingsConfig)
    embedding_policy: EmbeddingPolicyConfig = Field(default_factory=EmbeddingPolicyConfig)
    capabilities: dict[str, CapabilityChainConfig] = Field(default_factory=dict)


class ProviderCallResult[ResultT](BaseModel):
    """Standardized output envelope returned by LLMGateway for every call."""

    data: ResultT
    provider: str
    model: str
    host: str
    degraded: bool = False
    confidence_note: str | None = None
    fallback_events: list[FallbackEvent] = Field(default_factory=list)
    tokens_used: int = 0
    audio_seconds: float = 0.0
    neurons_used: int = 0
    latency_ms: float = 0.0


class ProviderStatusSnapshot(BaseModel):
    """Live provider status & quota estimate for health and admin endpoints."""

    name: str
    capability: str
    model: str
    host: str
    enabled: bool
    configured: bool
    allows_confidential: bool
    cost_tier: CostTier
    circuit_open: bool
    cooldown_remaining_seconds: float = 0.0
    forced: bool = False
    requests_today: int = 0
    tokens_today: int = 0
    audio_seconds_today: float = 0.0
    neurons_today: int = 0
    remaining_requests_estimate: int | None = None
    last_error: str | None = None
    last_checked_at: datetime | None = None


class CapabilityHealth(BaseModel):
    """Health summary for a single capability chain."""

    capability: str
    active_provider: str | None = None
    degraded: bool = False
    providers: list[ProviderStatusSnapshot] = Field(default_factory=list)


class AllProvidersExhaustedError(AppError):
    """Raised when every eligible provider in a chain fails or is exhausted (FR-G-10)."""

    def __init__(
        self,
        capability: str,
        *,
        reasons: list[str] | None = None,
    ) -> None:
        super().__init__(
            message=(
                f"All providers for capability '{capability}' are currently unavailable or "
                "exhausted. Job paused for automatic recovery when a provider becomes available."
            ),
            error_code="PROVIDERS_EXHAUSTED",
            status_code=503,
            details={"capability": capability, "reasons": reasons or []},
        )


class ConfidentialRoutingError(AppError):
    """Raised when confidential=true has no eligible non-training/local provider (FR-G-13)."""

    def __init__(self, capability: str) -> None:
        super().__init__(
            message=(
                f"No confidential-safe provider is available for capability '{capability}'. "
                "Enable a local component or verify provider data-opt-out terms."
            ),
            error_code="CONFIDENTIAL_ROUTING_BLOCKED",
            status_code=503,
            details={"capability": capability},
        )
