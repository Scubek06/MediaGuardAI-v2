"""Prompt templates and untrusted-content isolation wrappers (FR-G-12, FR-M3-13, IT-18)."""

from ai_engine.prompts.templates import (
    AUDIENCE_SUMMARY_SYSTEM_PROMPT,
    MEDIA_PROFILE_SYSTEM_PROMPT,
    RAG_QA_SYSTEM_PROMPT,
    RIGHTS_EXTRACTION_SYSTEM_PROMPT,
    RIGHTS_VERIFICATION_SYSTEM_PROMPT,
    wrap_untrusted_content,
)

__all__ = [
    "AUDIENCE_SUMMARY_SYSTEM_PROMPT",
    "MEDIA_PROFILE_SYSTEM_PROMPT",
    "RAG_QA_SYSTEM_PROMPT",
    "RIGHTS_EXTRACTION_SYSTEM_PROMPT",
    "RIGHTS_VERIFICATION_SYSTEM_PROMPT",
    "wrap_untrusted_content",
]
