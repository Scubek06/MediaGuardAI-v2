"""Rights Verification Agent (Module 3b) comparing MediaAssetInventory vs ClauseRecords."""

from __future__ import annotations

import uuid
from datetime import date
from itertools import product
from typing import Any, Literal, TypedDict

from ai_engine.prompts.templates import RIGHTS_VERIFICATION_SYSTEM_PROMPT, wrap_untrusted_content
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from app.agents.checkpointer import get_graph_checkpointer
from app.agents.coverage import assess
from app.core.config import Settings
from app.core.gateway.router import LLMGateway
from app.schemas.contracts import (
    AuditFields,
    FlagEvidence,
    FlagType,
    OverallVerificationStatus,
    VerificationFlag,
)


class _LLMFlagCheck(BaseModel):
    additional_flags: list[dict[str, Any]] = Field(default_factory=list)
    summary_explanation: str = ""


class VerificationWorkflowState(TypedDict, total=False):
    request_id: str
    asset_id: str
    detected_assets: list[dict[str, Any]]
    clauses: list[dict[str, Any]]
    element_clauses: dict[str, list[str]]
    inventory_complete: bool
    territories: list[str]
    platforms: list[str]
    publication_date: str | None
    commercial: bool | None
    modification_planned: bool | None
    distribution_channels: list[str]
    flags: list[dict[str, Any]]
    overall_status: str
    explanation: str
    confidence: float
    provider: str
    model: str
    host: str
    degraded: bool
    fallback_events: list[dict[str, Any]]


class RightsVerificationAgent:
    """Compares detected media assets against confirmed contract clauses (FR-M3-07..14)."""

    def __init__(self, gateway: LLMGateway, settings: Settings) -> None:
        self.gateway = gateway
        self.settings = settings

    async def run(
        self,
        *,
        task_id: str,
        request_id: str,
        asset_id: str,
        detected_assets: list[dict[str, Any]],
        clauses: list[dict[str, Any]],
        territories: list[str],
        platforms: list[str],
        publication_date: date | None,
        commercial: bool | None,
        modification_planned: bool | None,
        distribution_channels: list[str],
        element_clauses: dict[str, list[str]],
        inventory_complete: bool,
        confidential: bool = False,
    ) -> VerificationWorkflowState:
        builder = StateGraph(VerificationWorkflowState)
        builder.add_node("rule_verification", self._node_rule_verification)
        builder.add_node("llm_review", self._node_llm_review)
        builder.add_edge(START, "rule_verification")
        builder.add_edge("rule_verification", "llm_review")
        builder.add_edge("llm_review", END)

        initial: VerificationWorkflowState = {
            "request_id": request_id,
            "asset_id": asset_id,
            "detected_assets": detected_assets,
            "clauses": clauses,
            "element_clauses": element_clauses,
            "inventory_complete": inventory_complete,
            "territories": territories,
            "platforms": platforms,
            "publication_date": publication_date.isoformat() if publication_date else None,
            "commercial": commercial,
            "modification_planned": modification_planned,
            "distribution_channels": distribution_channels,
            "fallback_events": [],
        }

        async with get_graph_checkpointer(self.settings) as checkpointer:
            compiled = builder.compile(checkpointer=checkpointer)
            raw_result = await compiled.ainvoke(
                initial,
                config={"configurable": {"thread_id": f"verify-{task_id}"}},
            )
            return dict(raw_result)  # type: ignore[return-value]

    async def _node_rule_verification(self, state: VerificationWorkflowState) -> dict[str, Any]:
        assets = state.get("detected_assets", [])
        clauses = state.get("clauses", [])
        pub_raw = state.get("publication_date")
        pub_date = date.fromisoformat(pub_raw) if pub_raw else None
        req_territories = [t.strip() for t in state.get("territories", []) if t.strip()]
        req_channels = [
            c.strip()
            for c in (state.get("distribution_channels", []) + state.get("platforms", []))
            if c.strip()
        ]
        commercial = bool(state.get("commercial", False))
        mod_planned = bool(state.get("modification_planned", False))

        local_audit = AuditFields(
            provider="local",
            model="deterministic-rights-verifier",
            host="localhost",
            degraded=False,
            confidence_note="Rule-based verification against confirmed clauses.",
        )

        flags: list[VerificationFlag] = []

        approved = {
            c["clause_id"]: c
            for c in clauses
            if c.get("review_status") in {"confirmed", "corrected"}
        }
        links = state.get("element_clauses", {})
        missing = []
        if not assets or not state.get("inventory_complete"):
            missing.append("complete media inventory")
        if not pub_date:
            missing.append("publication date")
        if not req_territories:
            missing.append("territories")
        if state.get("commercial") is None or state.get("modification_planned") is None:
            missing.append("commercial use and planned modifications")
        if not req_channels:
            missing.append("distribution channels")
        if missing:
            flags.append(
                self._make_flag(
                    state["request_id"],
                    state["asset_id"],
                    [],
                    "insufficient_evidence",
                    "high",
                    FlagEvidence(),
                    "Confirm " + ", ".join(missing) + " before release.",
                    local_audit,
                )
            )

        for item in assets:
            item_id = item["asset_id"]
            timestamp = item.get("timestamp_range")
            grants = [approved[c] for c in links.get(item_id, []) if c in approved]
            if not grants:
                flags.append(
                    self._make_flag(
                        state["request_id"],
                        item_id,
                        [],
                        "insufficient_evidence",
                        "high",
                        FlagEvidence(media_timestamp=timestamp),
                        "No approved grant linked to this element. Review ownership and usage.",
                        local_audit,
                    )
                )
                continue
            if not pub_date:
                continue
            owners = {(c.get("owner") or "").strip().casefold() for c in grants}
            grouped: dict[tuple[str, FlagType, str], list[str]] = {}
            for territory, channel in product(
                dict.fromkeys(req_territories), dict.fromkeys(req_channels)
            ):
                checks = [
                    (c, assess(c, pub_date, territory, channel, commercial, mod_planned))
                    for c in grants
                ]
                covered = any(reason is None for _, reason in checks)
                for clause, reason in checks:
                    if reason is None:
                        if len(owners) <= 1:
                            continue
                        reason = ("ambiguous", "Confirm ownership across linked grants.")
                    elif covered and reason[0] == "usage_restriction":
                        reason = ("ambiguous", "Conflicting grants. " + reason[1])
                    elif covered and reason[0] not in {"ambiguous", "exclusivity_conflict"}:
                        continue
                    key = (clause["clause_id"], *reason)
                    grouped.setdefault(key, []).append(f"{territory} / {channel}")
            for (cid, kind, message), uses in grouped.items():
                clause = approved[cid]
                flags.append(
                    self._make_flag(
                        state["request_id"],
                        item_id,
                        [cid],
                        kind,
                        "critical" if kind == "expired" else "high",
                        FlagEvidence(
                            document_id=clause["document_id"],
                            page=clause.get("source_page"),
                            span=clause.get("text_span"),
                            media_timestamp=timestamp,
                        ),
                        message + " Review: " + "; ".join(uses),
                        local_audit,
                    )
                )

        overall = self._determine_overall_status(flags)
        for f in flags:
            f.overall_status = overall

        return {
            "flags": [f.model_dump(mode="json") for f in flags],
            "overall_status": overall,
            "explanation": self._overall_explanation(overall, len(flags)),
            "confidence": 0.85,
            "provider": "local",
            "model": "deterministic-rights-verifier",
            "host": "localhost",
            "degraded": False,
        }

    async def _node_llm_review(self, state: VerificationWorkflowState) -> dict[str, Any]:
        """Optionally enrich explanation via LLMGateway while keeping disclaimers."""
        prompt = wrap_untrusted_content(
            f"Overall rule status: {state.get('overall_status')}\n"
            f"Flags count: {len(state.get('flags', []))}\n"
            f"Flags: {state.get('flags', [])[:5]}",
            source_label="verification_summary",
        )
        try:
            res = await self.gateway.generate_json(
                system_prompt=RIGHTS_VERIFICATION_SYSTEM_PROMPT,
                user_prompt=(
                    "Review these preliminary flags and return JSON with 'additional_flags' ([]) "
                    "and 'summary_explanation' (non-legal decision support summary).\n\n"
                    f"{prompt}"
                ),
                schema_model=_LLMFlagCheck,
                confidential=True,  # Enforce confidential-safe routing for contract verification
            )
            parsed: _LLMFlagCheck = res.data
            explanation = parsed.summary_explanation or state.get("explanation", "")
            if "not legal advice" not in explanation.lower():
                explanation = (
                    f"{explanation} (Decision support for human review only, not legal advice.)"
                )
            return {
                "explanation": explanation,
                "provider": res.provider,
                "model": res.model,
                "host": res.host,
                "degraded": res.degraded,
                "fallback_events": [f.model_dump(mode="json") for f in res.fallback_events],
            }
        except Exception:
            return {}

    @staticmethod
    def _make_flag(
        request_id: str,
        asset_id: str,
        clause_ids: list[str],
        flag_type: FlagType,
        severity: Literal["low", "medium", "high", "critical"],
        evidence: FlagEvidence,
        explanation: str,
        audit: AuditFields,
    ) -> VerificationFlag:
        return VerificationFlag(
            flag_id=f"flg-{uuid.uuid4().hex[:8]}",
            request_id=request_id,
            asset_id=asset_id,
            clause_ids=clause_ids,
            flag_type=flag_type,
            severity=severity,
            evidence=evidence,
            explanation=explanation,
            status="open",
            audit=audit,
        )

    @staticmethod
    def _determine_overall_status(flags: list[VerificationFlag]) -> OverallVerificationStatus:
        types = {f.flag_type for f in flags}
        if "expired" in types:
            return "Expired licence"
        if types & {"territory_mismatch", "media_not_permitted", "usage_restriction"}:
            return "Restricted"
        if "no_rights_found" in types or "insufficient_evidence" in types:
            return "Missing information"
        if "exclusivity_conflict" in types or "ambiguous" in types:
            return "Potential conflict"
        if flags:
            return "Pending review"
        return "Clear based on available records"

    @staticmethod
    def _overall_explanation(status: OverallVerificationStatus, flag_count: int) -> str:
        if status == "Clear based on available records":
            return (
                "No conflicts were detected in the confirmed clauses for the specified "
                "intended use. Clear based on available records — decision support for "
                "human review only, not legal advice or a legal guarantee."
            )
        return (
            f"Verification completed with overall status '{status}' and {flag_count} flag(s) "
            "requiring human review. Findings are decision support only, not legal advice."
        )
