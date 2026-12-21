"""Schemas for Module 4 (Audience), Module 5 (RAG), and Module 6 (Reports)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class AudienceAnalyzeJsonRequest(BaseModel):
    """JSON request for analyzing YouTube video or inline comment list."""

    project_id: str = Field(min_length=1, max_length=36)
    title: str | None = Field(default=None, max_length=512)
    source: Literal["youtube", "csv", "json", "inline"] = "youtube"
    youtube_url_or_id: str | None = None
    asset_id: str | None = None
    period: str = Field(default="recent", min_length=1, max_length=128)
    max_results: int = Field(default=100, ge=1, le=500)
    comments: list[dict[str, Any]] = Field(default_factory=list, max_length=500)


class AudienceInsightResponse(BaseModel):
    """Full AudienceInsight response for analyze and detail endpoints."""

    content_id: str
    asset_id: str | None = None
    insight_id: str
    project_id: str
    platform: str
    external_content_id: str
    title: str | None = None
    source: str
    period: str
    dataset_size: int
    engagement: dict[str, int | float | None] | None = None
    total_comments: int = 0
    retrieved_comment_count: int = 0
    sentiment_distribution: dict[str, float] = Field(default_factory=dict)
    sentiment_counts: dict[str, int] = Field(default_factory=dict)
    sentiment_percentages: dict[str, float] = Field(default_factory=dict)
    positive_count: int = 0
    neutral_count: int = 0
    negative_count: int = 0
    positive_percentage: float = 0.0
    neutral_percentage: float = 0.0
    negative_percentage: float = 0.0
    overall_sentiment: Literal["Positive", "Negative", "Neutral", "Mixed"] = "Neutral"
    topics: list[str] = Field(default_factory=list)
    positive_themes: list[str] = Field(default_factory=list)
    negative_themes: list[str] = Field(default_factory=list)
    trending_topics: list[str] = Field(default_factory=list)
    common_questions: list[str] = Field(default_factory=list)
    audience_interests: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    aspects: list[dict[str, Any]] = Field(default_factory=list)
    trend: list[dict[str, Any]] = Field(default_factory=list)
    complaints: list[str] = Field(default_factory=list)
    suggestions: list[str] = Field(default_factory=list)
    sample_comment_ids: list[str] = Field(default_factory=list)
    language_mix: dict[str, float] = Field(default_factory=dict)
    summary: str | None = None
    limitations: str | None = None
    comments_preview: list[dict[str, Any]] = Field(default_factory=list)
    audit: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class RagChatRequest(BaseModel):
    """RAG Q&A request payload for POST /api/ai/chat (FR-M5-04..06, FR-M6-09)."""

    project_id: str = Field(min_length=1, max_length=36)
    query: str = Field(min_length=2, max_length=2000)
    top_k: int = Field(default=5, ge=1, le=20)
    source_type: str | None = Field(default=None, max_length=64)
    content_id: str | None = Field(default=None, max_length=64)
    document_type: str | None = Field(default=None, max_length=64)
    confidential: bool = False


class RagChatResponse(BaseModel):
    """Evidence-grounded RAG response with verified source citations."""

    project_id: str
    query: str
    answer: str
    insufficient_evidence: bool
    answer_source: Literal["knowledge_base", "authorized_project_list"] = "knowledge_base"
    cited_sources: list[dict[str, Any]] = Field(default_factory=list)
    recommendations: list[dict[str, Any]] = Field(default_factory=list)
    retrieval_audit: dict[str, Any] = Field(default_factory=dict)
    generation_audit: dict[str, Any] = Field(default_factory=dict)


class KBIndexRequest(BaseModel):
    """Manual KB indexing request for project documents or notes (FR-M5-01)."""

    project_id: str
    source_type: str = "project_doc"
    source_id: str
    text: str = Field(min_length=1)
    content_id: str | None = None
    document_type: str | None = None
    confidential: bool = False


class ReportGenerateRequest(BaseModel):
    """Report export request for POST /api/reports/generate (FR-M6-05..12)."""

    project_id: str
    asset_id: str | None = None
    verification_request_id: str | None = None
    insight_id: str | None = None
    report_type: Literal["rights", "audience", "combined"] = "combined"
    format: Literal["pdf", "docx"] = "pdf"
    title: str | None = None


class ReportResponse(BaseModel):
    """Stored report metadata."""

    id: str
    project_id: str
    task_id: str | None = None
    status: Literal["completed"] = "completed"
    report_type: str
    format: str
    title: str
    file_path: str
    download_url: str
    source_media_ids: list[str] = Field(default_factory=list)
    contract_ids: list[str] = Field(default_factory=list)
    rights_verification_ids: list[str] = Field(default_factory=list)
    rights_verification_request_ids: list[str] = Field(default_factory=list)
    audience_analysis_ids: list[str] = Field(default_factory=list)
    rag_source_ids: list[str] = Field(default_factory=list)
    rag_sources: list[dict[str, Any]] = Field(default_factory=list)
    task_ids: list[str] = Field(default_factory=list)
    summary_json: dict[str, Any] = Field(default_factory=dict)
    audit: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
