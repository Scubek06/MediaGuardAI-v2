"""Centralized Provider Router (LLMGateway) implementing FR-G-01..FR-G-14."""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import yaml
from ai_engine.embeddings.bge_m3 import PINNED_EMBEDDING_MODEL
from pydantic import BaseModel, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.gateway.adapters import (
    AdapterExecutionError,
    AdapterResponse,
    BaseProviderAdapter,
    build_default_adapters,
)
from app.core.gateway.circuit_breaker import CircuitBreaker
from app.core.gateway.models import (
    AllProvidersExhaustedError,
    CapabilityHealth,
    ConfidentialRoutingError,
    ProviderCallResult,
    ProviderConfig,
    ProviderStatusSnapshot,
    ProvidersYamlConfig,
)
from app.core.gateway.quota import QuotaTracker
from app.schemas.contracts import FallbackEvent

logger = logging.getLogger(__name__)


class LLMGateway:
    """Single point of egress for all LLM, STT, OCR, embedding, video, and YouTube API calls."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        adapters: dict[str, BaseProviderAdapter] | None = None,
        http_client: httpx.AsyncClient | None = None,
        quota_tracker: QuotaTracker | None = None,
        circuit_breaker: CircuitBreaker | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.config: ProvidersYamlConfig = self._load_config(self.settings.provider_config_path)
        self.adapters: dict[str, BaseProviderAdapter] = (
            adapters if adapters is not None else build_default_adapters(http_client=http_client)
        )
        self.quota = quota_tracker or QuotaTracker()
        self.breaker = circuit_breaker or CircuitBreaker(
            failure_threshold=self.config.settings.circuit_breaker_failure_threshold,
            cooldown_seconds=self.config.settings.circuit_breaker_cooldown_seconds,
        )
        # Admin runtime overrides per capability (FR-G-11)
        self._disabled: dict[str, set[str]] = {}
        self._forced: dict[str, str | None] = {}
        self._custom_order: dict[str, list[str]] = {}
        self._last_checked: dict[tuple[str, str], datetime] = {}

    @staticmethod
    def _load_config(config_path: Path) -> ProvidersYamlConfig:
        if not config_path.exists():
            logger.warning("Provider config not found at %s; using empty defaults", config_path)
            return ProvidersYamlConfig()
        raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
        return ProvidersYamlConfig.model_validate(raw)

    def reload_config(self) -> None:
        """Reload providers.yaml dynamically without code changes (FR-G-02)."""
        self.config = self._load_config(self.settings.provider_config_path)

    def register_adapter(self, provider_type: str, adapter: BaseProviderAdapter) -> None:
        """Register or replace an adapter (NFR-M-01)."""
        self.adapters[provider_type] = adapter

    def override_capability(
        self,
        capability: str,
        *,
        disable_providers: list[str] | None = None,
        enable_providers: list[str] | None = None,
        force_provider: str | None = None,
        clear_force: bool = False,
        order: list[str] | None = None,
        reset_circuits: bool = False,
    ) -> None:
        """Apply administrative routing overrides for a capability (FR-G-11)."""
        disabled_set = self._disabled.setdefault(capability, set())
        if disable_providers:
            disabled_set.update(disable_providers)
        if enable_providers:
            disabled_set.difference_update(enable_providers)
        if clear_force:
            self._forced.pop(capability, None)
        elif force_provider is not None:
            self._forced[capability] = force_provider
        if order is not None:
            self._custom_order[capability] = list(order)
        if reset_circuits:
            for cfg in self._raw_chain(capability):
                self.breaker.reset(capability, cfg.name)

    def _raw_chain(self, capability: str) -> list[ProviderConfig]:
        cap = self.config.capabilities.get(capability)
        return list(cap.chain) if cap else []

    def _ordered_chain(self, capability: str) -> list[ProviderConfig]:
        chain = self._raw_chain(capability)
        by_name = {c.name: c for c in chain}
        custom = self._custom_order.get(capability)
        if custom:
            ordered = [by_name[n] for n in custom if n in by_name]
            remaining = [c for c in chain if c.name not in set(custom)]
            chain = ordered + remaining

        forced_name = self._forced.get(capability)
        if forced_name and forced_name in by_name:
            forced_cfg = by_name[forced_name]
            chain = [forced_cfg] + [c for c in chain if c.name != forced_name]
        return chain

    def _is_provider_enabled(self, capability: str, cfg: ProviderConfig) -> bool:
        if not cfg.enabled:
            return False
        return cfg.name not in self._disabled.get(capability, set())

    def _is_confidential_eligible(self, cfg: ProviderConfig) -> bool:
        """Enforce DL-007 & FR-G-13 configurable privacy gate."""
        if cfg.cost_tier == "local_free":
            return bool(cfg.allows_confidential)
        return bool(cfg.allows_confidential and cfg.account_data_opt_out_verified)

    def _select_candidates(
        self,
        capability: str,
        *,
        confidential: bool,
        allow_cloud: bool = True,
    ) -> list[ProviderConfig]:
        chain = self._ordered_chain(capability)
        enabled_chain = [c for c in chain if self._is_provider_enabled(capability, c)]

        if self.settings.degraded_mode or not allow_cloud:
            enabled_chain = [c for c in enabled_chain if c.cost_tier == "local_free"]

        if confidential:
            enabled_chain = [c for c in enabled_chain if self._is_confidential_eligible(c)]
            if not enabled_chain:
                raise ConfidentialRoutingError(capability)

        if capability == "embeddings":
            # FR-G-07 & FR-M5-08: pinned model only; cross-host failover disabled until IT-07 passes
            enabled_chain = [
                c
                for c in enabled_chain
                if c.model.endswith("bge-m3")
                or c.model == self.config.embedding_policy.pinned_model
            ]
            if not self.config.embedding_policy.cross_host_embedding_failover and enabled_chain:
                # Only allow the primary configured host (plus any same-host entries)
                primary_host = enabled_chain[0].host
                enabled_chain = [c for c in enabled_chain if c.host == primary_host]

        return enabled_chain

    async def invoke(
        self,
        capability: str,
        payload: dict[str, Any],
        *,
        confidential: bool = False,
        schema_model: type[BaseModel] | None = None,
        db_session: AsyncSession | None = None,
        allow_cloud: bool = True,
    ) -> ProviderCallResult[Any]:
        """Execute a capability call through the configured failover chain."""
        candidates = self._select_candidates(
            capability, confidential=confidential, allow_cloud=allow_cloud
        )
        if not candidates:
            raise AllProvidersExhaustedError(
                capability, reasons=["No enabled providers match routing policy"]
            )

        fallback_events: list[FallbackEvent] = []
        failure_reasons: list[str] = []
        last_failed_provider: str | None = None
        last_failure_reason: str | None = None
        start_time = time.perf_counter()

        for cfg in candidates:
            adapter = self.adapters.get(cfg.provider_type)
            if adapter is None:
                failure_reasons.append(f"{cfg.name}: no adapter for type '{cfg.provider_type}'")
                continue

            if not adapter.is_configured(cfg, self.settings):
                failure_reasons.append(f"{cfg.name}: missing credentials/runtime")
                continue

            if self.breaker.is_open(capability, cfg.name):
                rem = self.breaker.cooldown_remaining(capability, cfg.name)
                failure_reasons.append(f"{cfg.name}: circuit open ({rem}s remaining)")
                continue

            within_quota, quota_reason = self.quota.is_within_quota(cfg, capability)
            if not within_quota:
                msg = quota_reason or "daily quota exhausted"
                failure_reasons.append(f"{cfg.name}: {msg}")
                last_failed_provider = cfg.name
                last_failure_reason = msg
                continue

            if last_failed_provider is not None and last_failure_reason is not None:
                fallback_events.append(
                    FallbackEvent(
                        from_provider=last_failed_provider,
                        to_provider=cfg.name,
                        reason=last_failure_reason,
                    )
                )

            max_retries = max(0, cfg.max_retries)
            attempt = 0
            provider_succeeded = False
            while attempt <= max_retries:
                attempt_start = time.perf_counter()
                try:
                    resp: AdapterResponse = await adapter.execute(cfg, self.settings, payload)
                    validated_data: Any = resp.payload
                    if schema_model is not None:
                        try:
                            validated_model = schema_model.model_validate(resp.payload)
                            validated_data = validated_model
                        except ValidationError as verr:
                            # FR-G-03: Schema validation failure is a failover trigger
                            raise AdapterExecutionError(
                                f"{cfg.name} output failed {schema_model.__name__} "
                                f"schema ({verr.error_count()} errors)",
                                retryable=False,
                            ) from verr

                    latency_ms = round((time.perf_counter() - attempt_start) * 1000.0, 2)
                    self.breaker.record_success(capability, cfg.name)
                    self._last_checked[(capability, cfg.name)] = datetime.now(UTC)
                    self.quota.record_usage(
                        provider=cfg.name,
                        capability=capability,
                        requests=1,
                        tokens=resp.tokens_used,
                        audio_seconds=resp.audio_seconds,
                        neurons=resp.neurons_used,
                    )
                    if db_session is not None:
                        await self.quota.flush_to_db(
                            db_session,
                            provider=cfg.name,
                            capability=capability,
                            model=resp.model_override or cfg.model,
                        )

                    is_degraded = bool(
                        resp.degraded
                        or self.settings.degraded_mode
                        or cfg.cost_tier == "local_free"
                    )
                    provider_succeeded = True
                    return ProviderCallResult(
                        data=validated_data,
                        provider=cfg.name,
                        model=resp.model_override or cfg.model,
                        host=cfg.host,
                        degraded=is_degraded,
                        confidence_note=resp.confidence_note,
                        fallback_events=fallback_events,
                        tokens_used=resp.tokens_used,
                        audio_seconds=resp.audio_seconds,
                        neurons_used=resp.neurons_used,
                        latency_ms=latency_ms,
                    )
                except AdapterExecutionError as exc:
                    self._last_checked[(capability, cfg.name)] = datetime.now(UTC)
                    if exc.unconfigured:
                        failure_reasons.append(f"{cfg.name}: {exc.message}")
                        last_failed_provider = cfg.name
                        last_failure_reason = exc.message
                        break

                    if exc.retryable and attempt < max_retries:
                        delay = self.config.settings.default_retry_backoff_seconds * (2**attempt)
                        elapsed = time.perf_counter() - start_time
                        # Honor NFR-P-03 (<10s failover switch budget)
                        if elapsed + delay < self.config.settings.failover_budget_seconds:
                            await asyncio.sleep(min(delay, 2.0))
                            attempt += 1
                            continue

                    self.quota.record_usage(
                        provider=cfg.name,
                        capability=capability,
                        requests=0,
                        errors=1,
                    )
                    self.breaker.record_failure(
                        capability,
                        cfg.name,
                        exc.message,
                        immediate_open=exc.quota_exceeded,
                    )
                    failure_reasons.append(f"{cfg.name}: {exc.message}")
                    last_failed_provider = cfg.name
                    last_failure_reason = exc.message
                    break

            if provider_succeeded:
                break

        raise AllProvidersExhaustedError(capability, reasons=failure_reasons)

    async def generate_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema_model: type[BaseModel] | None = None,
        confidential: bool = False,
        image_paths: list[Path] | None = None,
        db_session: AsyncSession | None = None,
    ) -> ProviderCallResult[Any]:
        """Invoke text_generation capability expecting structured JSON."""
        return await self.invoke(
            "text_generation",
            {
                "system_prompt": system_prompt,
                "user_prompt": user_prompt,
                "expect_json": True,
                "image_paths": image_paths or [],
            },
            confidential=confidential,
            schema_model=schema_model,
            db_session=db_session,
        )

    async def generate_text(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        confidential: bool = False,
        db_session: AsyncSession | None = None,
    ) -> ProviderCallResult[str]:
        """Invoke text_generation capability expecting text."""
        return await self.invoke(
            "text_generation",
            {
                "system_prompt": system_prompt,
                "user_prompt": user_prompt,
                "expect_json": False,
            },
            confidential=confidential,
            db_session=db_session,
        )

    async def transcribe(
        self,
        *,
        audio_path: Path,
        confidential: bool = False,
        db_session: AsyncSession | None = None,
    ) -> ProviderCallResult[dict[str, Any]]:
        """Invoke speech_to_text capability with failover chain."""
        return await self.invoke(
            "speech_to_text",
            {"audio_path": str(audio_path)},
            confidential=confidential,
            db_session=db_session,
        )

    async def embed(
        self,
        *,
        texts: list[str],
        confidential: bool = False,
        db_session: AsyncSession | None = None,
    ) -> ProviderCallResult[dict[str, Any]]:
        """Invoke embeddings capability enforcing pinned BGE-M3 policy (FR-M5-01..08)."""
        result = await self.invoke(
            "embeddings",
            {"texts": texts},
            confidential=confidential,
            db_session=db_session,
        )
        data = result.data
        if isinstance(data, dict) and data.get("embedding_model") != PINNED_EMBEDDING_MODEL:
            raise ValueError(
                f"Embedding model mismatch: expected {PINNED_EMBEDDING_MODEL}, "
                f"got {data.get('embedding_model')}"
            )
        return result

    async def ocr(
        self,
        *,
        file_path: Path,
        confidential: bool = False,
        db_session: AsyncSession | None = None,
    ) -> ProviderCallResult[dict[str, Any]]:
        """Invoke document_ocr capability (local-first; cloud only if non-confidential)."""
        return await self.invoke(
            "document_ocr",
            {"file_path": str(file_path)},
            confidential=confidential,
            db_session=db_session,
        )

    async def fetch_youtube(
        self,
        *,
        video_id: str,
        action: str = "comments",
        max_results: int = 100,
        db_session: AsyncSession | None = None,
    ) -> ProviderCallResult[dict[str, Any]]:
        """Invoke audience_data YouTube adapter through LLMGateway."""
        return await self.invoke(
            "audience_data",
            {"video_id": video_id, "action": action, "max_results": max_results},
            confidential=False,
            db_session=db_session,
        )

    async def probe_all_providers(self) -> list[dict[str, Any]]:
        """Run minimal health probes across configured providers (IT-01)."""
        results: list[dict[str, Any]] = []
        for cap_name, cap_cfg in self.config.capabilities.items():
            for cfg in cap_cfg.chain:
                adapter = self.adapters.get(cfg.provider_type)
                if adapter is None:
                    ok, detail = False, f"No adapter for {cfg.provider_type}"
                else:
                    ok, detail = await adapter.probe(cfg, self.settings)
                self._last_checked[(cap_name, cfg.name)] = datetime.now(UTC)
                results.append(
                    {
                        "capability": cap_name,
                        "provider": cfg.name,
                        "model": cfg.model,
                        "host": cfg.host,
                        "healthy": ok,
                        "detail": detail,
                    }
                )
        return results

    def get_health_summary(self) -> list[CapabilityHealth]:
        """Return live provider status & remaining quota estimates for dashboard/API."""
        summaries: list[CapabilityHealth] = []
        for cap_name in self.config.capabilities:
            chain = self._ordered_chain(cap_name)
            forced_name = self._forced.get(cap_name)
            snapshots: list[ProviderStatusSnapshot] = []
            active_provider: str | None = None
            cap_degraded = False

            for cfg in chain:
                adapter = self.adapters.get(cfg.provider_type)
                configured = adapter.is_configured(cfg, self.settings) if adapter else False
                enabled = self._is_provider_enabled(cap_name, cfg)
                circuit_open = self.breaker.is_open(cap_name, cfg.name)
                counters = self.quota.get_counters(cfg.name, cap_name)
                within_quota, _ = self.quota.is_within_quota(cfg, cap_name)

                if (
                    active_provider is None
                    and enabled
                    and configured
                    and not circuit_open
                    and within_quota
                    and (not self.settings.degraded_mode or cfg.cost_tier == "local_free")
                ):
                    active_provider = cfg.name
                    if cfg.cost_tier == "local_free" or self.settings.degraded_mode:
                        cap_degraded = True

                snapshots.append(
                    ProviderStatusSnapshot(
                        name=cfg.name,
                        capability=cap_name,
                        model=cfg.model,
                        host=cfg.host,
                        enabled=enabled,
                        configured=configured,
                        allows_confidential=cfg.allows_confidential,
                        cost_tier=cfg.cost_tier,
                        circuit_open=circuit_open,
                        cooldown_remaining_seconds=self.breaker.cooldown_remaining(
                            cap_name, cfg.name
                        ),
                        forced=(forced_name == cfg.name),
                        requests_today=counters.requests,
                        tokens_today=counters.tokens,
                        audio_seconds_today=counters.audio_seconds,
                        neurons_today=counters.neurons,
                        remaining_requests_estimate=self.quota.remaining_requests(cfg, cap_name),
                        last_error=self.breaker.last_error(cap_name, cfg.name),
                        last_checked_at=self._last_checked.get((cap_name, cfg.name)),
                    )
                )
            summaries.append(
                CapabilityHealth(
                    capability=cap_name,
                    active_provider=active_provider,
                    degraded=cap_degraded,
                    providers=snapshots,
                )
            )
        return summaries
