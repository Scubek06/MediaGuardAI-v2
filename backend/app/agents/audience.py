"""Audience Intelligence Agent (Module 4) using LangGraph + hybrid local NLP + LLM summary."""

from __future__ import annotations

import asyncio
import re
from collections import Counter, defaultdict
from typing import Any, TypedDict

from ai_engine.document_processing.audience_nlp import (
    NormalizedComment,
    normalize_and_preprocess_comments,
)
from ai_engine.prompts.templates import AUDIENCE_SUMMARY_SYSTEM_PROMPT, wrap_untrusted_content
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from app.agents.checkpointer import get_graph_checkpointer
from app.core.config import Settings
from app.core.gateway.router import LLMGateway

_AUDIENCE_NARRATIVE_TIMEOUT_SECONDS = 45.0


def recurring_topics(comments: list[dict[str, Any]]) -> dict[str, Any]:
    """Count independent mentions and describe whole-comment sentiment conservatively."""
    vocabulary = {
        "music": ("music", "songs?", "soundtrack", "संगीत", "పాట"),
        "audio": ("sound", "audio", "volume", "आवाज़", "ఆడియో"),
        "visuals": ("visuals?", "cinematography", "artwork", "poster"),
        "subtitles": ("captions?", "subtitles?"),
        "story": ("story", "plot", "script", "कहानी", "కథ"),
        "pacing": ("pacing", "pace", "length"),
        "editing": ("editing", "cuts?"),
        "acting": ("acting", "performances?"),
    }
    aspects = []
    positive = []
    negative = []
    actions = []
    for topic, words in vocabulary.items():
        pattern = re.compile(r"(?<!\w)(?:" + "|".join(words) + r")(?!\w)", re.I)
        rows = [c for c in comments if pattern.search(c["text"])]
        if len(rows) < 2:
            continue
        counts = Counter(c["sentiment"] for c in rows)
        label = next(iter(counts)) if len(counts) == 1 else "mixed"
        aspects.append(
            dict(
                aspect=topic,
                sentiment=label,
                mention_count=len(rows),
                comment_ids=[str(c["external_comment_id"]) for c in rows[:8]],
            )
        )
        if counts["negative"] >= 2:
            negative.append(f"{counts['negative']} negative comments mention {topic}.")
            actions.append(f"Review the {topic} feedback and test a revision with viewers.")
        if counts["positive"] >= 2:
            positive.append(f"{counts['positive']} positive comments mention {topic}.")
            actions.append(f"Ask viewers which elements of the {topic} to retain.")
    aspects.sort(key=lambda row: -row["mention_count"])
    interests = [
        f"Viewers respond positively to {a['aspect']} ({a['mention_count']} mentions)."
        for a in aspects
        if a["sentiment"] == "positive"
    ]
    question_re = re.compile(
        r"(\?$|^(?:how|when|where|what|why|who|can you|could you|will you|is there|are there)\b)",
        re.I,
    )
    questions = [
        str(c["text"]).strip()[:200]
        for c in comments
        if question_re.search(str(c["text"]).strip())
    ][:6]
    return dict(
        topics=[a["aspect"] for a in aspects],
        aspects=aspects,
        positive_themes=positive,
        negative_themes=negative,
        common_questions=questions,
        audience_interests=interests,
        complaints=negative,
        suggestions=actions,
        recommendations=actions,
        trending_topics=[],
    )


def representative_sample(comments: list[dict[str, Any]], limit: int = 40) -> list[dict[str, Any]]:
    """Systematic midpoint sampling across sentiment, language and popularity strata."""
    if len(comments) <= limit:
        return comments
    ordered = sorted(
        comments,
        key=lambda c: (
            c["sentiment"],
            c["language"],
            int(c.get("likes") or 0),
            str(c["external_comment_id"]),
        ),
    )
    return [ordered[(2 * i + 1) * len(ordered) // (2 * limit)] for i in range(limit)]


class _AudienceSummaryLLM(BaseModel):
    topics: list[str]
    aspects: list[dict[str, Any]]
    complaints: list[str]
    suggestions: list[str]
    summary: str = Field(min_length=1)
    sample_comment_ids: list[str]
    positive_themes: list[str]
    negative_themes: list[str]
    trending_topics: list[str]
    common_questions: list[str]
    audience_interests: list[str]
    recommendations: list[str]


class AudienceSummaryGenerationError(RuntimeError):
    """Raised when a provider cannot return a valid audience report."""


class AudienceWorkflowState(TypedDict, total=False):
    content_id: str
    source: str
    period: str
    raw_comments: list[dict[str, Any]]
    normalized_comments: list[dict[str, Any]]
    dataset_size: int
    sentiment_distribution: dict[str, float]
    language_mix: dict[str, float]
    trend: list[dict[str, Any]]
    topics: list[str]
    aspects: list[dict[str, Any]]
    complaints: list[str]
    suggestions: list[str]
    sample_comment_ids: list[str]
    positive_themes: list[str]
    negative_themes: list[str]
    trending_topics: list[str]
    common_questions: list[str]
    audience_interests: list[str]
    recommendations: list[str]
    summary: str
    limitations: str
    provider: str
    model: str
    host: str
    degraded: bool
    fallback_events: list[dict[str, Any]]


class AudienceIntelligenceAgent:
    """Runs hybrid local comment sentiment + batched LLM topic/aspect summarization."""

    def __init__(self, gateway: LLMGateway, settings: Settings) -> None:
        self.gateway = gateway
        self.settings = settings

    async def run(
        self,
        *,
        task_id: str,
        content_id: str,
        source: str,
        period: str,
        raw_comments: list[dict[str, Any]],
        batch_size: int = 40,
    ) -> AudienceWorkflowState:
        builder = StateGraph(AudienceWorkflowState)
        builder.add_node("preprocess_and_score", self._node_preprocess_and_score)
        builder.add_node("summarize_insights", self._node_summarize)
        builder.add_edge(START, "preprocess_and_score")
        builder.add_edge("preprocess_and_score", "summarize_insights")
        builder.add_edge("summarize_insights", END)

        initial: AudienceWorkflowState = {
            "content_id": content_id,
            "source": source,
            "period": period,
            "raw_comments": raw_comments,
            "fallback_events": [],
        }

        async with get_graph_checkpointer(self.settings) as checkpointer:
            compiled = builder.compile(checkpointer=checkpointer)
            raw_result = await compiled.ainvoke(
                initial,
                config={"configurable": {"thread_id": f"audience-{task_id}"}},
            )
            return dict(raw_result)  # type: ignore[return-value]

    async def _node_preprocess_and_score(self, state: AudienceWorkflowState) -> dict[str, Any]:
        normalized: list[NormalizedComment] = await asyncio.to_thread(
            normalize_and_preprocess_comments,
            state.get("raw_comments", []),
            content_id=state["content_id"],
            source=state["source"],
        )
        valid = [c for c in normalized if not c.is_spam and not c.is_duplicate]
        total_valid = len(valid)

        sent_counts = Counter(c.sentiment for c in valid)
        lang_counts = Counter(c.language for c in valid)
        sentiment_dist = (
            {
                k: round((sent_counts.get(k, 0) / total_valid) * 100.0, 2)
                for k in ("positive", "neutral", "negative")
            }
            if total_valid > 0
            else {"positive": 0.0, "neutral": 0.0, "negative": 0.0}
        )
        language_mix = (
            {lang: round((cnt / total_valid) * 100.0, 2) for lang, cnt in lang_counts.items()}
            if total_valid > 0
            else {}
        )

        # Daily trend aggregation derived strictly from collected timestamps (FR-M4-10)
        by_day: dict[str, Counter[str]] = defaultdict(Counter)
        for c in valid:
            if not c.timestamp_known:
                continue
            day_key = c.timestamp.date().isoformat()
            by_day[day_key][c.sentiment] += 1
        trend = [
            {
                "date": day,
                "positive": counts.get("positive", 0),
                "neutral": counts.get("neutral", 0),
                "negative": counts.get("negative", 0),
            }
            for day, counts in sorted(by_day.items())
        ]

        return {
            "normalized_comments": [
                {
                    "external_comment_id": c.external_comment_id,
                    "text": c.text,
                    "timestamp": c.timestamp.isoformat(),
                    "likes": c.likes,
                    "language": c.language,
                    "sentiment": c.sentiment,
                    "sentiment_score": c.sentiment_score,
                    "is_spam": c.is_spam,
                    "is_duplicate": c.is_duplicate,
                    "source": c.source,
                    "content_id": c.content_id,
                    "author_hash": c.author_hash,
                }
                for c in normalized
            ],
            "dataset_size": total_valid,
            "sentiment_distribution": sentiment_dist,
            "language_mix": language_mix,
            "trend": trend,
        }

    async def _node_summarize(self, state: AudienceWorkflowState) -> dict[str, Any]:
        valid_comments = [
            c
            for c in state.get("normalized_comments", [])
            if not c.get("is_spam") and not c.get("is_duplicate")
        ]
        if not valid_comments:
            return {
                "topics": [],
                "aspects": [],
                "complaints": [],
                "suggestions": [],
                "sample_comment_ids": [],
                "positive_themes": [],
                "negative_themes": [],
                "trending_topics": [],
                "common_questions": [],
                "audience_interests": [],
                "recommendations": [],
                "summary": "No non-spam comments were available for analysis.",
                "limitations": "Empty dataset after spam and duplicate filtering.",
                "provider": "local",
                "model": "xlm-r-local",
                "host": "localhost",
                "degraded": True,
            }

        # Batch sample up to 40 representative comments per FR-M4-06
        sample_batch = representative_sample(valid_comments)
        sample_ids = [str(c["external_comment_id"]) for c in sample_batch[:8]]
        formatted_comments = "\n".join(
            f"[{c['external_comment_id']} | {c['language']} | {c['sentiment']}] {c['text'][:220]}"
            for c in sample_batch
        )

        wrapped = wrap_untrusted_content(formatted_comments, source_label="audience_comments")
        prompt = (
            f"Sentiment distribution (%): {state.get('sentiment_distribution')}\n"
            f"Language mix (%): {state.get('language_mix')}\n"
            f"Dataset size (valid comments): {state.get('dataset_size')}\n"
            "Return JSON with keys: 'topics' (list[str]), "
            "'aspects' (list[{aspect, sentiment, mention_count}]), "
            "'complaints' (list[str]), 'suggestions' (list[str]), 'summary' (str), "
            "'sample_comment_ids' (list[str] chosen strictly from the provided IDs), "
            "'positive_themes', 'negative_themes', 'trending_topics', 'common_questions', "
            "'audience_interests', and 'recommendations' (each list[str]). "
            "Return every key, using an empty list when there is no evidence for a category. "
            "Do not invent comment counts or percentages; sentiment metrics are computed "
            "separately from classified comments.\n\n"
            f"{wrapped}"
        )

        if getattr(self.settings, "degraded_mode", False):
            themes = recurring_topics(valid_comments)
            return {
                **themes,
                "summary": f"Scored {len(valid_comments)} valid comments locally. "
                f"Recurring topics: {', '.join(themes['topics']) or 'none detected'}.",
                "sample_comment_ids": sample_ids,
                "limitations": "Local keyword analysis. Sentiment applies to whole comments. "
                "Topic mentions may be incidental. Verify suggestions against the comments.",
                "provider": "local",
                "model": "local-sentiment",
                "host": "localhost",
                "degraded": True,
            }
        try:
            res = await asyncio.wait_for(
                self.gateway.generate_json(
                    system_prompt=AUDIENCE_SUMMARY_SYSTEM_PROMPT,
                    user_prompt=prompt,
                    schema_model=_AudienceSummaryLLM,
                    confidential=False,
                ),
                timeout=_AUDIENCE_NARRATIVE_TIMEOUT_SECONDS,
            )
            parsed = _AudienceSummaryLLM.model_validate(res.data)
            valid_id_set = {str(c["external_comment_id"]) for c in sample_batch}
            grounded_ids = [cid for cid in parsed.sample_comment_ids if cid in valid_id_set]
            return {
                "topics": parsed.topics,
                "aspects": parsed.aspects,
                "complaints": parsed.complaints,
                "suggestions": parsed.suggestions,
                "positive_themes": parsed.positive_themes,
                "negative_themes": parsed.negative_themes,
                "trending_topics": parsed.trending_topics,
                "common_questions": parsed.common_questions,
                "audience_interests": parsed.audience_interests,
                "recommendations": parsed.recommendations,
                "sample_comment_ids": grounded_ids or sample_ids,
                "summary": parsed.summary,
                "limitations": (
                    "Multilingual sentiment models may misread sarcasm or regional idioms. "
                    f"Summary uses {len(sample_batch)} of {len(valid_comments)} valid comments "
                    "sampled across sentiment, language and likes. "
                    "Percentages use all valid comments."
                ),
                "provider": res.provider,
                "model": res.model,
                "host": res.host,
                "degraded": res.degraded,
                "fallback_events": [f.model_dump(mode="json") for f in res.fallback_events],
            }
        except Exception as exc:
            raise AudienceSummaryGenerationError(
                "Audience narrative generation failed validation or provider execution."
            ) from exc
