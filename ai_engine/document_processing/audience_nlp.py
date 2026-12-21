"""Multilingual audience preprocessing, spam/dedup, EN/TE/HI language detection & sentiment."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

_TELUGU_RE = re.compile(r"[\u0C00-\u0C7F]")
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_URL_RE = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
_SPAM_RE = re.compile(
    r"(?i)(?:subscribe\s+to\s+my\s+channel|check\s+my\s+bio|free\s+crypto|win\s+iphone|click\s+here\s+for\s+free)"
)

_ROMAN_TE_HINTS = {
    "chala",
    "bagundi",
    "superb",
    "anna",
    "garu",
    "ledu",
    "keka",
    "movie",
    "cinema",
    "mass",
    "thopu",
    "waste",
    "chetha",
    "nachindi",
    "baagundi",
}
_ROMAN_HI_HINTS = {
    "bahut",
    "accha",
    "acha",
    "bhai",
    "mast",
    "bekar",
    "bakwas",
    "badiya",
    "badhiya",
    "zabardast",
    "nahi",
    "hai",
    "kya",
    "shukriya",
}

_POSITIVE_LEXICON = {
    # English
    "great",
    "amazing",
    "awesome",
    "love",
    "loved",
    "good",
    "excellent",
    "fantastic",
    "helpful",
    "clear",
    "beautiful",
    "best",
    "brilliant",
    "nice",
    "informative",
    "impressive",
    "super",
    "superb",
    "wonderful",
    "clean",
    "inspiring",
    # Telugu (script + romanized)
    "బాగుంది",
    "సూపర్",
    "అద్భుతం",
    "నచ్చింది",
    "చాలా బాగుంది",
    "bagundi",
    "baagundi",
    "keka",
    "thopu",
    "nachindi",
    # Hindi (script + romanized)
    "अच्छा",
    "बहुत अच्छा",
    "शानदार",
    "बढ़िया",
    "पसंद",
    "मस्त",
    "accha",
    "acha",
    "badiya",
    "badhiya",
    "mast",
    "zabardast",
    "shukriya",
}

_NEGATIVE_LEXICON = {
    # English
    "bad",
    "terrible",
    "awful",
    "hate",
    "worst",
    "poor",
    "boring",
    "confusing",
    "misleading",
    "broken",
    "spam",
    "loud",
    "copyright",
    "stolen",
    "fake",
    "disappointed",
    "issue",
    "problem",
    "lag",
    "slow",
    # Telugu (script + romanized)
    "చెత్త",
    "బాలేదు",
    "నచ్చలేదు",
    "చెత్తగా",
    "waste",
    "chetha",
    "baledu",
    # Hindi (script + romanized)
    "बकवास",
    "खराब",
    "बेकार",
    "बुरा",
    "घटिया",
    "bekar",
    "bakwas",
    "kharab",
    "bura",
}


@dataclass
class NormalizedComment:
    """Unified normalized audience comment schema (FR-M4-02)."""

    external_comment_id: str
    text: str
    timestamp: datetime
    likes: int
    language: str
    sentiment: str
    sentiment_score: float
    is_spam: bool
    is_duplicate: bool
    source: str
    content_id: str
    timestamp_known: bool = False
    author_hash: str | None = None


def parse_uploaded_comments(
    raw_bytes: bytes,
    *,
    filename: str,
    content_id: str,
    source: str,
) -> list[dict[str, Any]]:
    """Parse CSV or JSON audience comment exports into raw comment dicts (FR-M4-01)."""
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    text_body = raw_bytes.decode("utf-8-sig", errors="replace")
    rows: list[dict[str, Any]] = []

    if ext == "json":
        loaded = json.loads(text_body)
        if isinstance(loaded, dict):
            loaded = loaded.get("comments") or loaded.get("items") or loaded.get("data") or []
        if not isinstance(loaded, list):
            raise ValueError("JSON upload must contain an array of comment objects.")
        for idx, item in enumerate(loaded):
            if isinstance(item, dict):
                rows.append(
                    {
                        "id": str(item.get("id") or item.get("comment_id") or f"row-{idx}"),
                        "text": str(
                            item.get("text") or item.get("comment") or item.get("body") or ""
                        ),
                        "timestamp": item.get("timestamp") or item.get("published_at"),
                        "likes": int(item.get("likes") or item.get("like_count") or 0),
                        "author": item.get("author"),
                    }
                )
        return rows

    if ext == "csv":
        reader = csv.DictReader(io.StringIO(text_body))
        for idx, row in enumerate(reader):
            norm = {str(k).strip().lower(): v for k, v in row.items() if k is not None}
            rows.append(
                {
                    "id": str(norm.get("id") or norm.get("comment_id") or f"row-{idx}"),
                    "text": str(norm.get("text") or norm.get("comment") or norm.get("body") or ""),
                    "timestamp": norm.get("timestamp")
                    or norm.get("published_at")
                    or norm.get("date"),
                    "likes": int(float(norm.get("likes") or norm.get("like_count") or 0)),
                    "author": norm.get("author"),
                }
            )
        return rows

    raise ValueError(f"Unsupported audience export format '.{ext}'. Use CSV or JSON.")


def detect_language(text: str) -> str:
    """Detect English, Telugu, Hindi, and mixed-language text (FR-M4-04)."""
    has_te_script = bool(_TELUGU_RE.search(text))
    has_hi_script = bool(_DEVANAGARI_RE.search(text))
    has_latin = bool(re.search(r"[A-Za-z]", text))

    if has_te_script and has_latin:
        return "te-en"
    if has_te_script:
        return "te"
    if has_hi_script and has_latin:
        return "hi-en"
    if has_hi_script:
        return "hi"

    tokens = set(re.findall(r"[a-zA-Z]+", text.lower()))
    if tokens & _ROMAN_TE_HINTS:
        return "te-en" if (tokens - _ROMAN_TE_HINTS) else "te"
    if tokens & _ROMAN_HI_HINTS:
        return "hi-en" if (tokens - _ROMAN_HI_HINTS) else "hi"

    try:
        from langdetect import detect

        detected = str(detect(text))
        if detected in ("te", "hi", "en"):
            return detected
        return detected
    except Exception:
        return "en"


def is_spam_comment(text: str) -> bool:
    """Identify obvious promotional or link spam (FR-M4-03)."""
    stripped = text.strip()
    if len(stripped) < 2:
        return True
    if _SPAM_RE.search(stripped):
        return True
    urls = _URL_RE.findall(stripped)
    return len(urls) >= 2


class MultilingualSentimentClassifier:
    """Local XLM-R sentiment classifier with multilingual lexicon fallback (DL-010)."""

    _pipeline: Any = None
    _load_attempted: bool = False

    def __init__(self) -> None:
        self.model_name = "cardiffnlp/twitter-xlm-roberta-base-sentiment-multilingual"
        self.using_transformer = False

    def _ensure_model(self) -> Any:
        if not MultilingualSentimentClassifier._load_attempted:
            MultilingualSentimentClassifier._load_attempted = True
            try:
                from transformers import pipeline

                MultilingualSentimentClassifier._pipeline = pipeline(
                    "sentiment-analysis",
                    model=self.model_name,
                    local_files_only=True,
                )
            except Exception:
                MultilingualSentimentClassifier._pipeline = None
        if MultilingualSentimentClassifier._pipeline is not None:
            self.using_transformer = True
        return MultilingualSentimentClassifier._pipeline

    def classify_batch(self, texts: list[str]) -> list[tuple[str, float]]:
        """Classify comments into (positive|neutral|negative, confidence)."""
        pipe = self._ensure_model()
        if pipe is not None and texts:
            try:
                outputs = pipe([t[:512] for t in texts])
                results: list[tuple[str, float]] = []
                for out in outputs:
                    label = str(out.get("label", "neutral")).lower()
                    if "pos" in label or label == "label_2":
                        mapped = "positive"
                    elif "neg" in label or label == "label_0":
                        mapped = "negative"
                    else:
                        mapped = "neutral"
                    results.append((mapped, round(float(out.get("score", 0.7)), 3)))
                return results
            except Exception:
                pass

        return [self._classify_lexicon(t) for t in texts]

    @staticmethod
    def _classify_lexicon(text: str) -> tuple[str, float]:
        low = text.lower()
        tokens = set(re.findall(r"[\w\u0900-\u097F\u0C00-\u0C7F]+", low))
        pos_hits = sum(1 for w in _POSITIVE_LEXICON if (w in tokens or (" " in w and w in low)))
        neg_hits = sum(1 for w in _NEGATIVE_LEXICON if (w in tokens or (" " in w and w in low)))

        if pos_hits > neg_hits:
            score = min(0.96, 0.65 + 0.08 * (pos_hits - neg_hits))
            return "positive", round(score, 3)
        if neg_hits > pos_hits:
            score = min(0.96, 0.65 + 0.08 * (neg_hits - pos_hits))
            return "negative", round(score, 3)
        return "neutral", 0.6


def normalize_and_preprocess_comments(
    raw_comments: list[dict[str, Any]],
    *,
    content_id: str,
    source: str,
) -> list[NormalizedComment]:
    """Normalize, deduplicate, spam-filter, detect language, and score sentiment."""
    classifier = MultilingualSentimentClassifier()
    seen_texts: set[str] = set()
    prepared: list[dict[str, Any]] = []

    for idx, raw in enumerate(raw_comments):
        text = " ".join(str(raw.get("text", "")).strip().split())
        if not text:
            continue
        norm_key = text.lower()
        is_dup = norm_key in seen_texts
        seen_texts.add(norm_key)
        spam = is_spam_comment(text)
        lang = detect_language(text)

        ts_raw = raw.get("timestamp")
        ts = datetime.now(UTC)
        known=False
        if isinstance(ts_raw, str) and ts_raw.strip():
            try:
                ts = datetime.fromisoformat(ts_raw.strip().replace("Z", "+00:00"))
                known=True
            except ValueError:
                ts = datetime.now(UTC)

        author_raw = raw.get("author")
        author_hash = (
            hashlib.sha256(str(author_raw).encode("utf-8")).hexdigest()[:16] if author_raw else None
        )
        prepared.append(
            {
                "external_comment_id": str(raw.get("id") or f"c-{idx}"),
                "text": text,
                "timestamp": ts,
                "timestamp_known":known,
                "likes": max(0, int(raw.get("likes") or 0)),
                "language": lang,
                "is_spam": spam,
                "is_duplicate": is_dup,
                "author_hash": author_hash,
            }
        )

    sentiments = classifier.classify_batch([p["text"] for p in prepared])
    out: list[NormalizedComment] = []
    for p, (sent, score) in zip(prepared, sentiments, strict=False):
        out.append(
            NormalizedComment(
                external_comment_id=p["external_comment_id"],
                text=p["text"],
                timestamp=p["timestamp"],
                timestamp_known=p["timestamp_known"],
                likes=p["likes"],
                language=p["language"],
                sentiment=sent,
                sentiment_score=score,
                is_spam=p["is_spam"],
                is_duplicate=p["is_duplicate"],
                source=source,
                content_id=content_id,
                author_hash=p["author_hash"],
            )
        )
    return out
