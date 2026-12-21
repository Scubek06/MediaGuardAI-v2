"""Rights Document Analysis Agent (Module 3a) using LangGraph + LLMGateway."""

from __future__ import annotations

import re
import uuid
from datetime import date
from pathlib import Path
from typing import Any, TypedDict

from ai_engine.document_processing.doc_extractor import (
    ClauseBoundaryChunker,
    PyMuPDFDocxTesseractExtractor,
)
from ai_engine.prompts.templates import RIGHTS_EXTRACTION_SYSTEM_PROMPT, wrap_untrusted_content
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from app.agents.checkpointer import get_graph_checkpointer
from app.core.config import Settings
from app.core.gateway.router import LLMGateway
from app.schemas.contracts import AuditFields, ClauseRecord, DocumentType, FallbackEvent


class _ExtractedClauseLLM(BaseModel):
    clause_type: str = "general_license"
    parties: list[str] = Field(default_factory=list)
    owner: str | None = None
    licence_type: str | None = None
    territory: str | None = None
    duration: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    exclusivity: str | None = None
    permitted_media: list[str] = Field(default_factory=list)
    commercial_rights: bool | None = None
    modification_rights: bool | None = None
    attribution: str | None = None
    restrictions: str | None = None
    renewal_termination: str | None = None
    source_page: int = Field(default=1, ge=1)
    text_span: str = Field(min_length=1)
    extraction_confidence: float = Field(default=0.8, ge=0.0, le=1.0)


class _ClauseExtractionOutput(BaseModel):
    document_type: DocumentType = "contract"
    clauses: list[_ExtractedClauseLLM] = Field(default_factory=list)


class RightsDocState(TypedDict, total=False):
    contract_id: str
    file_path: str
    confidential: bool
    pages: list[dict[str, Any]]
    extraction_method: str
    combined_text: str
    document_type: str
    clauses: list[dict[str, Any]]
    provider: str
    model: str
    host: str
    degraded: bool
    fallback_events: list[dict[str, Any]]


_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
_TERRITORY_RE = re.compile(
    r"(?i)\b(?:territory|territories|region)\s*[:\-]?\s*([A-Za-z0-9,\s/\-]+)"
)
_DURATION_RE = re.compile(
    r"(?i)\b(?:duration|term(?:\s+of)?)\s*[:\-]?\s*"
    r"(\d+\s+(?:day|days|week|weeks|month|months|year|years)|perpetual|in perpetuity)\b"
)
_LICENCE_TYPE_RE = re.compile(
    r"(?i)\b(non[- ]exclusive\s+licen[cs]e|exclusive\s+licen[cs]e|royalty[- ]free\s+licen[cs]e|"
    r"creative\s+commons(?:\s+[A-Z0-9\-.]+)?|work\s+for\s+hire|limited\s+licen[cs]e)\b"
)
_ATTRIBUTION_RE = re.compile(
    r"(?i)(?:^|[.;\n])\s*(?:attribution|credit)\s*[:\-]?\s*([^.;\n]{3,160})(?=[.;\n]|$)"
)
_RENEWAL_TERM_RE = re.compile(
    r"(?i)(?:^|[.;\n])\s*([^.;\n]{0,100}\b(?:auto(?:matically)?\s+renew\w*|renewal|terminat\w*)"
    r"[^.;\n]{0,120})(?=[.;\n]|$)"
)


class RightsDocumentAnalysisAgent:
    """Extracts structured ClauseRecords with exact source page/span (FR-M3-01..06, FR-M3-13)."""

    def __init__(self, gateway: LLMGateway, settings: Settings) -> None:
        self.gateway = gateway
        self.settings = settings
        self.extractor = PyMuPDFDocxTesseractExtractor()
        self.chunker = ClauseBoundaryChunker()

    async def run(
        self,
        *,
        task_id: str,
        contract_id: str,
        file_path: Path,
        confidential: bool,
    ) -> RightsDocState:
        builder = StateGraph(RightsDocState)
        builder.add_node("extract_document", self._node_extract_document)
        builder.add_node("extract_clauses", self._node_extract_clauses)
        builder.add_edge(START, "extract_document")
        builder.add_edge("extract_document", "extract_clauses")
        builder.add_edge("extract_clauses", END)

        initial: RightsDocState = {
            "contract_id": contract_id,
            "file_path": str(file_path),
            "confidential": confidential,
            "fallback_events": [],
        }

        async with get_graph_checkpointer(self.settings) as checkpointer:
            compiled = builder.compile(checkpointer=checkpointer)
            raw_result = await compiled.ainvoke(
                initial,
                config={"configurable": {"thread_id": f"rights-doc-{task_id}"}},
            )
            return dict(raw_result)  # type: ignore[return-value]

    async def _node_extract_document(self, state: RightsDocState) -> dict[str, Any]:
        res = await self.extractor.extract(
            Path(state["file_path"]),
            confidential=state.get("confidential", False),
            gateway=self.gateway,
        )
        return {
            "pages": [
                {"page_number": p.page_number, "text": p.text, "method": p.method}
                for p in res.pages
            ],
            "extraction_method": res.extraction_method,
            "combined_text": res.combined_text,
            "provider": res.provider,
            "model": res.model,
            "host": res.host,
            "degraded": res.degraded,
        }

    async def _node_extract_clauses(self, state: RightsDocState) -> dict[str, Any]:
        from ai_engine.document_processing.doc_extractor import PageText

        pages = [
            PageText(
                page_number=int(p["page_number"]),
                text=str(p["text"]),
                method=str(p["method"]),
            )
            for p in state.get("pages", [])
        ]
        chunks = self.chunker.chunk(pages)
        doc_type: DocumentType = self._classify_document_heuristic(state.get("combined_text", ""))

        provider = state.get("provider", "local")
        model = state.get("model", "rule-clause-extractor")
        host = state.get("host", "localhost")
        degraded = bool(state.get("degraded", False))
        fallbacks: list[FallbackEvent] = []
        extracted_clauses: list[ClauseRecord] = []

        for chunk in chunks:
            wrapped = wrap_untrusted_content(chunk.text, source_label=f"page_{chunk.page_number}")
            prompt = (
                f"Document chunk from source page {chunk.page_number}.\n"
                "Return JSON with keys 'document_type' "
                "(licence|contract|release_form|permission_email) "
                "and 'clauses' (list of objects with clause_type, parties, owner, licence_type, "
                "territory, duration, start_date, end_date, exclusivity, permitted_media, "
                "commercial_rights, modification_rights, attribution, restrictions, "
                "renewal_termination, source_page, text_span, extraction_confidence).\n\n"
                f"{wrapped}"
            )
            try:
                res = await self.gateway.generate_json(
                    system_prompt=RIGHTS_EXTRACTION_SYSTEM_PROMPT,
                    user_prompt=prompt,
                    schema_model=_ClauseExtractionOutput,
                    confidential=state.get("confidential", False),
                )
                parsed = _ClauseExtractionOutput.model_validate(res.data)
                source = " ".join(chunk.text.split())
                if not parsed.clauses or any(
                    not item.text_span.strip() or " ".join(item.text_span.split()) not in source
                    for item in parsed.clauses
                ):
                    raise ValueError("Unverified source quotation")
                doc_type = parsed.document_type
                provider = res.provider
                model = res.model
                host = res.host
                degraded = degraded or res.degraded
                fallbacks.extend(res.fallback_events)
                audit = AuditFields(
                    provider=res.provider,
                    model=res.model,
                    host=res.host,
                    degraded=res.degraded,
                    confidence_note=res.confidence_note,
                    fallback_events=res.fallback_events,
                )
                for item in parsed.clauses:
                    extracted_clauses.append(
                        ClauseRecord(
                            clause_id=f"cl-{uuid.uuid4().hex[:8]}",
                            document_id=state["contract_id"],
                            document_type=doc_type,
                            clause_type=item.clause_type,
                            parties=item.parties,
                            owner=item.owner,
                            licence_type=item.licence_type,
                            territory=item.territory,
                            duration=item.duration,
                            start_date=item.start_date,
                            end_date=item.end_date,
                            exclusivity=item.exclusivity,
                            permitted_media=item.permitted_media,
                            commercial_rights=item.commercial_rights,
                            modification_rights=item.modification_rights,
                            attribution=item.attribution,
                            restrictions=item.restrictions,
                            renewal_termination=item.renewal_termination,
                            source_page=chunk.page_number,
                            text_span=item.text_span,
                            extraction_confidence=item.extraction_confidence,
                            review_status="extracted",
                            audit=audit,
                        )
                    )
            except Exception:
                # Deterministic offline degraded extraction preserving page + verbatim span
                degraded = True
                local_audit = AuditFields(
                    provider="local",
                    model="deterministic-clause-parser",
                    host="localhost",
                    degraded=True,
                    confidence_note="Extracted locally without hosted LLM (degraded mode).",
                    fallback_events=fallbacks,
                )
                extracted_clauses.extend(
                    self._heuristic_extract_clauses(
                        contract_id=state["contract_id"],
                        doc_type=doc_type,
                        page_number=chunk.page_number,
                        text=chunk.text,
                        audit=local_audit,
                    )
                )

        return {
            "document_type": doc_type,
            "clauses": [c.model_dump(mode="json") for c in extracted_clauses],
            "provider": provider,
            "model": model,
            "host": host,
            "degraded": degraded,
            "fallback_events": [f.model_dump(mode="json") for f in fallbacks],
        }

    @staticmethod
    def _classify_document_heuristic(text: str) -> DocumentType:
        lower = text.lower()
        if "release form" in lower or "model release" in lower or "talent release" in lower:
            return "release_form"
        if "dear " in lower and ("permission" in lower or "subject:" in lower):
            return "permission_email"
        if "licence" in lower or "license agreement" in lower or "grant of license" in lower:
            return "licence"
        return "contract"

    @staticmethod
    def _heuristic_extract_clauses(
        *,
        contract_id: str,
        doc_type: DocumentType,
        page_number: int,
        text: str,
        audit: AuditFields,
    ) -> list[ClauseRecord]:
        paragraphs = [p.strip() for p in re.split(r"\n{2,}", text) if p.strip()]
        if not paragraphs:
            paragraphs = [text.strip()] if text.strip() else []
        clauses: list[ClauseRecord] = []

        for para in paragraphs:
            low = para.lower()
            # A grantor may be a distributor. Require explicit ownership language.
            owners = re.findall(
                r"(?:^|[.;\n])\s*(?:copyright |rights? )?owner\s*:\s*([^.;\n]{1,180})(?=[.;\n]|$)",
                para,
                re.I,
            )
            owner = owners[0].strip() if len(owners) == 1 else None
            dates = []
            raw_dates = _DATE_RE.findall(para)
            invalid = False
            for raw in raw_dates:
                try:
                    dates.append(date.fromisoformat(raw))
                except ValueError:
                    invalid = True
            start_dt = end_dt = None
            if not invalid and len(dates) == 2:
                start_dt, end_dt = dates
            elif not invalid and len(dates) == 1:
                if re.search(r"\b(expir\w*|until|through|ends?|ending)\b", low):
                    end_dt = dates[0]
                elif re.search(r"\b(effective|from|starts?|beginning)\b", low):
                    start_dt = dates[0]

            territory_match = _TERRITORY_RE.search(para)
            territory = territory_match.group(1).strip(" .;\n") if territory_match else None
            if territory is None:
                if "except" in low or "exclud" in low:
                    territory = None
                elif "worldwide" in low or "global" in low:
                    territory = "Worldwide"
                elif "india" in low and "united states" not in low:
                    territory = "IN"
                elif "united states" in low or "us only" in low:
                    territory = "US"

            commercial: bool | None = None
            if re.search(
                r"\b(non[- ]?commercial|no commercial|commercial (use|rights) "
                r"(?:is |are )?(?:not permitted|not allowed|prohibited|excluded))\b",
                low,
            ):
                commercial = False
            elif "commercial use" in low or "commercial rights" in low:
                commercial = True

            modification: bool | None = None
            if (
                "no modification" in low
                or "no derivative" in low
                or "without modification" in low
                or "modification is prohibited" in low
            ):
                modification = False
            elif "right to modify" in low or "modification permitted" in low:
                modification = True

            exclusivity: str | None = None
            if "non-exclusive" in low:
                exclusivity = "non-exclusive"
            elif "exclusive" in low:
                exclusivity = "exclusive"

            permitted_media: list[str] = []
            for ch in ("youtube", "broadcast", "streaming", "social", "web", "theatrical", "print"):
                if re.search(rf"\b{ch}\b", low) and not re.search(
                    rf"\b(?:no|except|excluding|not on)\s+{ch}\b", low
                ):
                    permitted_media.append(ch)

            duration_match = _DURATION_RE.search(para)
            duration = duration_match.group(1).strip() if duration_match else None
            licence_match = _LICENCE_TYPE_RE.search(para)
            licence_type = licence_match.group(1).strip() if licence_match else None
            attribution_match = _ATTRIBUTION_RE.search(para)
            attribution = attribution_match.group(1).strip() if attribution_match else None
            renewal_match = _RENEWAL_TERM_RE.search(para)
            renewal_termination = renewal_match.group(1).strip() if renewal_match else None

            clause_type = "general"
            if end_dt or "term" in low or "expir" in low:
                clause_type = "term_and_expiry"
            elif territory:
                clause_type = "territory"
            elif commercial is not None:
                clause_type = "commercial_rights"
            elif modification is not None:
                clause_type = "modification_rights"
            elif permitted_media:
                clause_type = "permitted_media"

            clauses.append(
                ClauseRecord(
                    clause_id=f"cl-{uuid.uuid4().hex[:8]}",
                    document_id=contract_id,
                    document_type=doc_type,
                    clause_type=clause_type,
                    owner=owner,
                    licence_type=licence_type,
                    territory=territory,
                    duration=duration,
                    start_date=start_dt,
                    end_date=end_dt,
                    exclusivity=exclusivity,
                    permitted_media=permitted_media,
                    commercial_rights=commercial,
                    modification_rights=modification,
                    attribution=attribution,
                    renewal_termination=renewal_termination,
                    restrictions=(
                        para[:240]
                        if (
                            invalid
                            or len(raw_dates) > 2
                            or re.search(
                                r"\b(restrict\w*|prohibit\w*|only|except|exclud\w*|not|amend\w*)\b",
                                low,
                            )
                        )
                        else None
                    ),
                    source_page=page_number,
                    text_span=para,
                    extraction_confidence=0.72,
                    review_status="extracted",
                    audit=audit,
                )
            )
        return clauses
