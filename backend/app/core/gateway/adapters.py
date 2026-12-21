"""Provider adapters for LLMGateway (NFR-M-01: new provider = adapter + config entry)."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import mimetypes
import re
import shutil
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
from ai_engine.embeddings.bge_m3 import (
    PINNED_EMBEDDING_MODEL,
    deterministic_lexical_projection,
    l2_normalize,
    truncate_for_embedding,
)

from app.core.config import Settings
from app.core.gateway.models import ProviderConfig

logger = logging.getLogger(__name__)

_JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)


class AdapterExecutionError(Exception):
    """Base error raised by a provider adapter."""

    def __init__(
        self,
        message: str,
        *,
        retryable: bool = False,
        status_code: int | None = None,
        quota_exceeded: bool = False,
        unconfigured: bool = False,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.retryable = retryable
        self.status_code = status_code
        self.quota_exceeded = quota_exceeded
        self.unconfigured = unconfigured


@dataclass
class AdapterResponse:
    """Raw output produced by an adapter before schema validation."""

    payload: Any
    tokens_used: int = 0
    audio_seconds: float = 0.0
    neurons_used: int = 0
    degraded: bool = False
    model_override: str | None = None
    confidence_note: str | None = None
    extra_metadata: dict[str, Any] = field(default_factory=dict)


def extract_json_payload(raw_text: str) -> Any:
    """Parse JSON from a model response, stripping markdown code fences if present."""
    stripped = raw_text.strip()
    match = _JSON_BLOCK_RE.search(stripped)
    if match:
        stripped = match.group(1).strip()
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        start_obj = stripped.find("{")
        end_obj = stripped.rfind("}")
        if start_obj != -1 and end_obj > start_obj:
            return json.loads(stripped[start_obj : end_obj + 1])
        start_arr = stripped.find("[")
        end_arr = stripped.rfind("]")
        if start_arr != -1 and end_arr > start_arr:
            return json.loads(stripped[start_arr : end_arr + 1])
        raise


def resolve_api_key(config: ProviderConfig, settings: Settings) -> str | None:
    """Resolve provider API key from typed Settings without hardcoding secrets."""
    if not config.env_key:
        return None
    attr_name = config.env_key.lower()
    value = getattr(settings, attr_name, None)
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _raise_for_http_error(provider: str, response: httpx.Response) -> None:
    """Classify HTTP errors into retryable vs quota vs fatal adapter errors."""
    code = response.status_code
    body_preview = response.text[:300]
    if code == 429:
        raise AdapterExecutionError(
            f"{provider} rate limit / quota exceeded (HTTP 429): {body_preview}",
            retryable=False,
            status_code=429,
            quota_exceeded=True,
        )
    if 500 <= code < 600:
        raise AdapterExecutionError(
            f"{provider} server error (HTTP {code}): {body_preview}",
            retryable=True,
            status_code=code,
        )
    if code in (401, 403):
        raise AdapterExecutionError(
            f"{provider} authentication or permission denied (HTTP {code}): {body_preview}",
            retryable=False,
            status_code=code,
        )
    raise AdapterExecutionError(
        f"{provider} request failed (HTTP {code}): {body_preview}",
        retryable=False,
        status_code=code,
    )


class BaseProviderAdapter(ABC):
    """Abstract adapter interface for all capability providers."""

    def __init__(self, http_client: httpx.AsyncClient | None = None) -> None:
        self._http_client = http_client

    def is_configured(self, config: ProviderConfig, settings: Settings) -> bool:
        """Return True if required credentials or local runtimes are available."""
        if config.env_key is None:
            return True
        return resolve_api_key(config, settings) is not None

    @abstractmethod
    async def execute(
        self,
        config: ProviderConfig,
        settings: Settings,
        payload: dict[str, Any],
    ) -> AdapterResponse:
        """Execute a capability request against this provider."""

    async def probe(self, config: ProviderConfig, settings: Settings) -> tuple[bool, str]:
        """Minimal health probe for IT-01."""
        if not self.is_configured(config, settings):
            return False, f"Missing credential {config.env_key}"
        return True, f"Configured ({config.model})"


class GeminiTextAdapter(BaseProviderAdapter):
    """Google Gemini API text & JSON generation adapter."""

    async def execute(
        self,
        config: ProviderConfig,
        settings: Settings,
        payload: dict[str, Any],
    ) -> AdapterResponse:
        api_key = resolve_api_key(config, settings)
        if not api_key:
            raise AdapterExecutionError("GEMINI_API_KEY is not configured", unconfigured=True)

        system_prompt = str(payload.get("system_prompt", ""))
        user_prompt = str(payload.get("user_prompt", ""))
        expect_json = bool(payload.get("expect_json", False))

        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{config.model}:generateContent?key={api_key}"
        )
        body: dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {"temperature": float(payload.get("temperature", 0.1))},
        }
        if system_prompt:
            body["systemInstruction"] = {"parts": [{"text": system_prompt}]}
        if expect_json:
            body["generationConfig"]["responseMimeType"] = "application/json"

        images: list[Path] = payload.get("image_paths", [])
        for img_path in images[:4]:
            if isinstance(img_path, Path) and img_path.exists():
                mime = mimetypes.guess_type(img_path.name)[0] or "image/jpeg"
                b64 = base64.b64encode(img_path.read_bytes()).decode("ascii")
                body["contents"][0]["parts"].append({"inlineData": {"mimeType": mime, "data": b64}})

        client = self._http_client or httpx.AsyncClient(timeout=config.timeout_seconds)
        close_after = self._http_client is None
        try:
            resp = await client.post(url, json=body, timeout=config.timeout_seconds)
            if resp.status_code >= 400:
                _raise_for_http_error(config.name, resp)
            data = resp.json()
            candidates = data.get("candidates") or []
            if not candidates:
                raise AdapterExecutionError("Gemini returned empty candidates", retryable=True)
            text = "".join(
                part.get("text", "") for part in candidates[0].get("content", {}).get("parts", [])
            )
            usage = data.get("usageMetadata", {})
            tokens = int(usage.get("totalTokenCount", 0))
            parsed = extract_json_payload(text) if expect_json else text
            return AdapterResponse(payload=parsed, tokens_used=tokens)
        except httpx.TimeoutException as exc:
            raise AdapterExecutionError(f"Gemini request timed out: {exc}", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise AdapterExecutionError(f"Gemini network error: {exc}", retryable=True) from exc
        finally:
            if close_after:
                await client.aclose()


class OpenAICompatibleTextAdapter(BaseProviderAdapter):
    """Adapter for Groq, OpenRouter, Mistral, and NVIDIA NIM chat completions."""

    async def execute(
        self,
        config: ProviderConfig,
        settings: Settings,
        payload: dict[str, Any],
    ) -> AdapterResponse:
        api_key = resolve_api_key(config, settings)
        if not api_key:
            raise AdapterExecutionError(f"{config.env_key} is not configured", unconfigured=True)
        if not config.base_url:
            raise AdapterExecutionError(f"{config.name} missing base_url in providers.yaml")

        system_prompt = str(payload.get("system_prompt", ""))
        user_prompt = str(payload.get("user_prompt", ""))
        expect_json = bool(payload.get("expect_json", False))

        messages: list[dict[str, str]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": user_prompt})

        req_body: dict[str, Any] = {
            "model": config.model,
            "messages": messages,
            "temperature": float(payload.get("temperature", 0.1)),
        }
        if expect_json and config.name in ("groq", "mistral", "openrouter"):
            req_body["response_format"] = {"type": "json_object"}

        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        url = f"{config.base_url.rstrip('/')}/chat/completions"

        client = self._http_client or httpx.AsyncClient(timeout=config.timeout_seconds)
        close_after = self._http_client is None
        try:
            resp = await client.post(
                url, json=req_body, headers=headers, timeout=config.timeout_seconds
            )
            if resp.status_code >= 400:
                _raise_for_http_error(config.name, resp)
            data = resp.json()
            text = data["choices"][0]["message"]["content"]
            tokens = int(data.get("usage", {}).get("total_tokens", 0))
            parsed = extract_json_payload(text) if expect_json else text
            return AdapterResponse(payload=parsed, tokens_used=tokens)
        except httpx.TimeoutException as exc:
            raise AdapterExecutionError(f"{config.name} timed out: {exc}", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise AdapterExecutionError(
                f"{config.name} network error: {exc}", retryable=True
            ) from exc
        finally:
            if close_after:
                await client.aclose()


class CloudflareTextAdapter(BaseProviderAdapter):
    """Cloudflare Workers AI LLM text generation adapter."""

    def is_configured(self, config: ProviderConfig, settings: Settings) -> bool:
        return bool(settings.cloudflare_account_id and settings.cloudflare_api_token)

    async def execute(
        self,
        config: ProviderConfig,
        settings: Settings,
        payload: dict[str, Any],
    ) -> AdapterResponse:
        if not self.is_configured(config, settings):
            raise AdapterExecutionError("Cloudflare credentials not configured", unconfigured=True)

        url = (
            f"https://api.cloudflare.com/client/v4/accounts/"
            f"{settings.cloudflare_account_id}/ai/run/{config.model}"
        )
        headers = {"Authorization": f"Bearer {settings.cloudflare_api_token}"}
        messages = []
        if payload.get("system_prompt"):
            messages.append({"role": "system", "content": str(payload["system_prompt"])})
        messages.append({"role": "user", "content": str(payload.get("user_prompt", ""))})

        client = self._http_client or httpx.AsyncClient(timeout=config.timeout_seconds)
        close_after = self._http_client is None
        try:
            resp = await client.post(
                url,
                json={"messages": messages},
                headers=headers,
                timeout=config.timeout_seconds,
            )
            if resp.status_code >= 400:
                _raise_for_http_error(config.name, resp)
            data = resp.json()
            text = data.get("result", {}).get("response", "")
            expect_json = bool(payload.get("expect_json", False))
            parsed = extract_json_payload(text) if expect_json else text
            return AdapterResponse(payload=parsed, neurons_used=50)
        except httpx.TimeoutException as exc:
            raise AdapterExecutionError(f"Cloudflare AI timed out: {exc}", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise AdapterExecutionError(
                f"Cloudflare AI network error: {exc}", retryable=True
            ) from exc
        finally:
            if close_after:
                await client.aclose()


class OllamaTextAdapter(BaseProviderAdapter):
    """Local Ollama adapter for offline/confidential text generation."""

    async def probe(self, config: ProviderConfig, settings: Settings) -> tuple[bool, str]:
        client = self._http_client or httpx.AsyncClient(timeout=3.0)
        close_after = self._http_client is None
        try:
            resp = await client.get(f"{settings.ollama_base_url.rstrip('/')}/api/tags")
            if resp.status_code == 200:
                return True, f"Ollama reachable ({config.model})"
            return False, f"Ollama returned HTTP {resp.status_code}"
        except httpx.HTTPError:
            return False, f"Ollama daemon not reachable at {settings.ollama_base_url}"
        finally:
            if close_after:
                await client.aclose()

    async def execute(
        self,
        config: ProviderConfig,
        settings: Settings,
        payload: dict[str, Any],
    ) -> AdapterResponse:
        url = f"{settings.ollama_base_url.rstrip('/')}/api/chat"
        messages = []
        if payload.get("system_prompt"):
            messages.append({"role": "system", "content": str(payload["system_prompt"])})
        messages.append({"role": "user", "content": str(payload.get("user_prompt", ""))})

        req_body: dict[str, Any] = {
            "model": config.model,
            "messages": messages,
            "stream": False,
        }
        if payload.get("expect_json"):
            req_body["format"] = "json"

        client = self._http_client or httpx.AsyncClient(timeout=config.timeout_seconds)
        close_after = self._http_client is None
        try:
            resp = await client.post(url, json=req_body, timeout=config.timeout_seconds)
            if resp.status_code >= 400:
                _raise_for_http_error(config.name, resp)
            data = resp.json()
            text = data.get("message", {}).get("content", "")
            parsed = extract_json_payload(text) if payload.get("expect_json") else text
            return AdapterResponse(
                payload=parsed,
                degraded=True,
                confidence_note="Generated locally via Ollama degraded fallback.",
            )
        except httpx.TimeoutException as exc:
            raise AdapterExecutionError(f"Ollama timed out: {exc}", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise AdapterExecutionError(
                f"Ollama unavailable at {settings.ollama_base_url}: {exc}",
                unconfigured=True,
            ) from exc
        finally:
            if close_after:
                await client.aclose()


class GroqSTTAdapter(BaseProviderAdapter):
    """Groq Whisper speech-to-text adapter."""

    async def execute(
        self,
        config: ProviderConfig,
        settings: Settings,
        payload: dict[str, Any],
    ) -> AdapterResponse:
        api_key = resolve_api_key(config, settings)
        if not api_key:
            raise AdapterExecutionError("GROQ_API_KEY is not configured", unconfigured=True)
        audio_path = Path(str(payload["audio_path"]))
        if not audio_path.exists():
            raise AdapterExecutionError(f"Audio chunk not found: {audio_path}")

        url = "https://api.groq.com/openai/v1/audio/transcriptions"
        headers = {"Authorization": f"Bearer {api_key}"}

        client = self._http_client or httpx.AsyncClient(timeout=config.timeout_seconds)
        close_after = self._http_client is None
        try:
            with audio_path.open("rb") as fh:
                files = {"file": (audio_path.name, fh, "audio/wav")}
                data = {
                    "model": config.model,
                    "response_format": "verbose_json",
                }
                resp = await client.post(
                    url, headers=headers, files=files, data=data, timeout=config.timeout_seconds
                )
            if resp.status_code >= 400:
                _raise_for_http_error(config.name, resp)
            body = resp.json()
            segments = [
                {
                    "start": float(seg.get("start", 0.0)),
                    "end": float(seg.get("end", 0.0)),
                    "text": str(seg.get("text", "")).strip(),
                }
                for seg in body.get("segments", [])
                if str(seg.get("text", "")).strip()
            ]
            if not segments and body.get("text"):
                segments = [
                    {"start": 0.0, "end": float(body.get("duration", 0.0)), "text": body["text"]}
                ]
            duration = float(body.get("duration", 0.0))
            return AdapterResponse(
                payload={"segments": segments, "language": body.get("language", "en")},
                audio_seconds=duration,
            )
        except httpx.TimeoutException as exc:
            raise AdapterExecutionError(f"Groq STT timed out: {exc}", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise AdapterExecutionError(f"Groq STT network error: {exc}", retryable=True) from exc
        finally:
            if close_after:
                await client.aclose()


class DeepgramSTTAdapter(BaseProviderAdapter):
    """Deepgram Nova-3 speech-to-text adapter (expiring signup credit)."""

    async def execute(
        self,
        config: ProviderConfig,
        settings: Settings,
        payload: dict[str, Any],
    ) -> AdapterResponse:
        api_key = resolve_api_key(config, settings)
        if not api_key:
            raise AdapterExecutionError("DEEPGRAM_API_KEY is not configured", unconfigured=True)
        audio_path = Path(str(payload["audio_path"]))
        if not audio_path.exists():
            raise AdapterExecutionError(f"Audio chunk not found: {audio_path}")

        url = f"https://api.deepgram.com/v1/listen?model={config.model}&smart_format=true&utterances=true"
        headers = {"Authorization": f"Token {api_key}", "Content-Type": "audio/wav"}
        client = self._http_client or httpx.AsyncClient(timeout=config.timeout_seconds)
        close_after = self._http_client is None
        try:
            resp = await client.post(
                url,
                headers=headers,
                content=audio_path.read_bytes(),
                timeout=config.timeout_seconds,
            )
            if resp.status_code >= 400:
                _raise_for_http_error(config.name, resp)
            body = resp.json()
            utterances = body.get("results", {}).get("utterances", [])
            segments = [
                {
                    "start": float(u.get("start", 0.0)),
                    "end": float(u.get("end", 0.0)),
                    "text": str(u.get("transcript", "")).strip(),
                }
                for u in utterances
                if str(u.get("transcript", "")).strip()
            ]
            duration = float(body.get("metadata", {}).get("duration", 0.0))
            return AdapterResponse(
                payload={"segments": segments, "language": "en"},
                audio_seconds=duration,
            )
        except httpx.TimeoutException as exc:
            raise AdapterExecutionError(f"Deepgram timed out: {exc}", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise AdapterExecutionError(f"Deepgram network error: {exc}", retryable=True) from exc
        finally:
            if close_after:
                await client.aclose()


class AssemblyAISTTAdapter(BaseProviderAdapter):
    """AssemblyAI speech-to-text adapter (expiring signup credit)."""

    async def execute(
        self,
        config: ProviderConfig,
        settings: Settings,
        payload: dict[str, Any],
    ) -> AdapterResponse:
        api_key = resolve_api_key(config, settings)
        if not api_key:
            raise AdapterExecutionError("ASSEMBLYAI_API_KEY is not configured", unconfigured=True)
        audio_path = Path(str(payload["audio_path"]))
        if not audio_path.exists():
            raise AdapterExecutionError(f"Audio chunk not found: {audio_path}")

        headers = {"authorization": api_key}
        client = self._http_client or httpx.AsyncClient(timeout=config.timeout_seconds)
        close_after = self._http_client is None
        try:
            up_resp = await client.post(
                "https://api.assemblyai.com/v2/upload",
                headers=headers,
                content=audio_path.read_bytes(),
                timeout=config.timeout_seconds,
            )
            if up_resp.status_code >= 400:
                _raise_for_http_error(config.name, up_resp)
            upload_url = up_resp.json()["upload_url"]
            tr_resp = await client.post(
                "https://api.assemblyai.com/v2/transcript",
                headers=headers,
                json={"audio_url": upload_url},
                timeout=config.timeout_seconds,
            )
            if tr_resp.status_code >= 400:
                _raise_for_http_error(config.name, tr_resp)
            transcript_id = tr_resp.json()["id"]
            deadline = time.monotonic() + config.timeout_seconds
            while time.monotonic() < deadline:
                poll = await client.get(
                    f"https://api.assemblyai.com/v2/transcript/{transcript_id}",
                    headers=headers,
                    timeout=10.0,
                )
                if poll.status_code >= 400:
                    _raise_for_http_error(config.name, poll)
                status_data = poll.json()
                if status_data.get("status") == "completed":
                    text = str(status_data.get("text") or "").strip()
                    duration = float(status_data.get("audio_duration") or 0.0)
                    segments = [{"start": 0.0, "end": duration, "text": text}] if text else []
                    return AdapterResponse(
                        payload={"segments": segments, "language": "en"},
                        audio_seconds=duration,
                    )
                if status_data.get("status") == "error":
                    raise AdapterExecutionError(
                        f"AssemblyAI error: {status_data.get('error')}", retryable=False
                    )
                await asyncio.sleep(1.0)
            raise AdapterExecutionError("AssemblyAI transcription poll timed out", retryable=True)
        except httpx.TimeoutException as exc:
            raise AdapterExecutionError(f"AssemblyAI timed out: {exc}", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise AdapterExecutionError(f"AssemblyAI network error: {exc}", retryable=True) from exc
        finally:
            if close_after:
                await client.aclose()


class LocalFasterWhisperAdapter(BaseProviderAdapter):
    """Local offline faster-whisper STT fallback (lazy-loaded & memory-safe)."""

    _model_instance: Any = None

    async def execute(
        self,
        config: ProviderConfig,
        settings: Settings,
        payload: dict[str, Any],
    ) -> AdapterResponse:
        audio_path = Path(str(payload["audio_path"]))
        if not audio_path.exists():
            raise AdapterExecutionError(f"Audio file not found: {audio_path}")

        def _transcribe() -> tuple[list[dict[str, Any]], float, str]:
            try:
                from faster_whisper import WhisperModel
            except ImportError as exc:
                raise AdapterExecutionError(
                    f"faster-whisper not installed: {exc}", unconfigured=True
                ) from exc

            if LocalFasterWhisperAdapter._model_instance is None:
                LocalFasterWhisperAdapter._model_instance = WhisperModel(
                    "base", device="cpu", compute_type="int8", local_files_only=True
                )
            model = LocalFasterWhisperAdapter._model_instance
            segs, info = model.transcribe(str(audio_path), beam_size=1)
            out_segments = [
                {
                    "start": round(float(s.start), 2),
                    "end": round(float(s.end), 2),
                    "text": s.text.strip(),
                }
                for s in segs
                if s.text.strip()
            ]
            return (
                out_segments,
                float(getattr(info, "duration", 0.0)),
                str(getattr(info, "language", "en")),
            )

        try:
            segments, duration, lang = await asyncio.to_thread(_transcribe)
            return AdapterResponse(
                payload={"segments": segments, "language": lang},
                audio_seconds=duration,
                degraded=True,
                confidence_note="Transcribed locally using faster-whisper int8 degraded mode.",
            )
        except AdapterExecutionError:
            raise
        except Exception as exc:
            raise AdapterExecutionError(
                f"Local faster-whisper transcription failed: {exc}", unconfigured=True
            ) from exc


class CloudflareBgeM3Adapter(BaseProviderAdapter):
    """Cloudflare Workers AI @cf/baai/bge-m3 embedding adapter."""

    def is_configured(self, config: ProviderConfig, settings: Settings) -> bool:
        return bool(settings.cloudflare_account_id and settings.cloudflare_api_token)

    async def execute(
        self,
        config: ProviderConfig,
        settings: Settings,
        payload: dict[str, Any],
    ) -> AdapterResponse:
        if not self.is_configured(config, settings):
            raise AdapterExecutionError(
                "Cloudflare embedding credentials not configured", unconfigured=True
            )
        texts = [truncate_for_embedding(str(t)) for t in payload.get("texts", [])]
        if not texts:
            return AdapterResponse(payload={"vectors": []})

        url = (
            f"https://api.cloudflare.com/client/v4/accounts/"
            f"{settings.cloudflare_account_id}/ai/run/{config.model}"
        )
        headers = {"Authorization": f"Bearer {settings.cloudflare_api_token}"}

        client = self._http_client or httpx.AsyncClient(timeout=config.timeout_seconds)
        close_after = self._http_client is None
        try:
            resp = await client.post(
                url,
                json={"text": texts},
                headers=headers,
                timeout=config.timeout_seconds,
            )
            if resp.status_code >= 400:
                _raise_for_http_error(config.name, resp)
            raw_vectors = resp.json().get("result", {}).get("data", [])
            vectors = [l2_normalize(v) for v in raw_vectors]
            tokens_est = sum(max(1, len(t) // 4) for t in texts)
            neurons_est = max(1, int(tokens_est * 1075 / 1_000_000) + 1)
            return AdapterResponse(
                payload={
                    "vectors": vectors,
                    "embedding_model": PINNED_EMBEDDING_MODEL,
                    "embedding_host": config.host,
                },
                neurons_used=neurons_est,
            )
        except httpx.TimeoutException as exc:
            raise AdapterExecutionError(
                f"Cloudflare embed timed out: {exc}", retryable=True
            ) from exc
        except httpx.HTTPError as exc:
            raise AdapterExecutionError(
                f"Cloudflare embed network error: {exc}", retryable=True
            ) from exc
        finally:
            if close_after:
                await client.aclose()


class LocalBgeM3Adapter(BaseProviderAdapter):
    """Local BGE-M3 embedding adapter with app-level truncation & L2 normalization."""

    _st_model: Any = None
    _st_load_attempted: bool = False

    async def execute(
        self,
        config: ProviderConfig,
        settings: Settings,
        payload: dict[str, Any],
    ) -> AdapterResponse:
        texts = [truncate_for_embedding(str(t)) for t in payload.get("texts", [])]
        if not texts:
            return AdapterResponse(
                payload={
                    "vectors": [],
                    "embedding_model": PINNED_EMBEDDING_MODEL,
                    "embedding_host": config.host,
                }
            )

        def _embed_local() -> tuple[list[list[float]], bool]:
            if not LocalBgeM3Adapter._st_load_attempted:
                LocalBgeM3Adapter._st_load_attempted = True
                try:
                    from sentence_transformers import SentenceTransformer

                    LocalBgeM3Adapter._st_model = SentenceTransformer(
                        PINNED_EMBEDDING_MODEL, local_files_only=True
                    )
                except Exception:
                    LocalBgeM3Adapter._st_model = None

            if LocalBgeM3Adapter._st_model is not None:
                raw = LocalBgeM3Adapter._st_model.encode(texts, normalize_embeddings=False)
                return [l2_normalize(vec.tolist()) for vec in raw], False

            return [deterministic_lexical_projection(t) for t in texts], True

        vectors, used_degraded = await asyncio.to_thread(_embed_local)
        return AdapterResponse(
            payload={
                "vectors": vectors,
                "embedding_model": PINNED_EMBEDDING_MODEL,
                "lexical_fallback": used_degraded,
                "embedding_host": config.host,
            },
            degraded=used_degraded,
            confidence_note=(
                "Local lexical-projection fallback (BAAI/bge-m3 weights not cached)."
                if used_degraded
                else "Local SentenceTransformer BAAI/bge-m3."
            ),
        )


class LocalTesseractOCRAdapter(BaseProviderAdapter):
    """Local Tesseract OCR adapter for images and scanned PDF pages."""

    async def probe(self, config: ProviderConfig, settings: Settings) -> tuple[bool, str]:
        if shutil.which("tesseract"):
            return True, "tesseract binary available"
        return False, "tesseract binary not found on PATH"

    async def execute(
        self,
        config: ProviderConfig,
        settings: Settings,
        payload: dict[str, Any],
    ) -> AdapterResponse:
        file_path = Path(str(payload["file_path"]))
        if not file_path.exists():
            raise AdapterExecutionError(f"OCR file not found: {file_path}")

        def _run_ocr() -> str:
            try:
                import pytesseract
                from PIL import Image
            except ImportError as exc:
                raise AdapterExecutionError(
                    f"pytesseract/Pillow missing: {exc}", unconfigured=True
                ) from exc
            if not shutil.which("tesseract"):
                raise AdapterExecutionError(
                    "tesseract binary is not installed on PATH", unconfigured=True
                )
            with Image.open(file_path) as img:
                return str(pytesseract.image_to_string(img, lang="eng")).strip()

        text = await asyncio.to_thread(_run_ocr)
        return AdapterResponse(
            payload={"text": text},
            degraded=False,
            confidence_note="Extracted locally via Tesseract OCR.",
        )


class RapidOCRAdapter(BaseProviderAdapter):
    """Run packaged ONNX recognition locally without sharing the document."""

    async def probe(self, config: ProviderConfig, settings: Settings) -> tuple[bool, str]:
        from importlib.util import find_spec

        ready = all(find_spec(mod) is not None for mod in ("rapidocr", "onnxruntime"))
        return ready, "Local RapidOCR" if ready else "RapidOCR dependencies missing"

    async def execute(
        self, config: ProviderConfig, settings: Settings, payload: dict[str, Any]
    ) -> AdapterResponse:
        from ai_engine.document_processing.video_ocr import recognize_local

        try:
            text = await asyncio.to_thread(recognize_local, Path(payload["file_path"]))
        except Exception as exc:
            raise AdapterExecutionError("Local ONNX OCR unavailable.", unconfigured=True) from exc
        return AdapterResponse(payload={"text": text}, confidence_note="Local RapidOCR recognition")


class MistralOCRAdapter(BaseProviderAdapter):
    """Optional Mistral OCR adapter (non-confidential documents only)."""

    async def execute(
        self,
        config: ProviderConfig,
        settings: Settings,
        payload: dict[str, Any],
    ) -> AdapterResponse:
        api_key = resolve_api_key(config, settings)
        if not api_key:
            raise AdapterExecutionError("MISTRAL_API_KEY is not configured", unconfigured=True)
        file_path = Path(str(payload["file_path"]))
        b64 = base64.b64encode(file_path.read_bytes()).decode("ascii")
        mime = mimetypes.guess_type(file_path.name)[0] or "application/pdf"
        headers = {"Authorization": f"Bearer {api_key}"}
        body = {
            "model": config.model,
            "document": {"type": "document_url", "document_url": f"data:{mime};base64,{b64}"},
        }
        client = self._http_client or httpx.AsyncClient(timeout=config.timeout_seconds)
        close_after = self._http_client is None
        try:
            resp = await client.post(
                "https://api.mistral.ai/v1/ocr",
                headers=headers,
                json=body,
                timeout=config.timeout_seconds,
            )
            if resp.status_code >= 400:
                _raise_for_http_error(config.name, resp)
            data = resp.json()
            pages = data.get("pages", [])
            combined = "\n".join(str(p.get("markdown", "")) for p in pages)
            return AdapterResponse(payload={"text": combined}, tokens_used=len(combined) // 4)
        except httpx.TimeoutException as exc:
            raise AdapterExecutionError(f"Mistral OCR timed out: {exc}", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise AdapterExecutionError(
                f"Mistral OCR network error: {exc}", retryable=True
            ) from exc
        finally:
            if close_after:
                await client.aclose()


class GeminiVideoAdapter(BaseProviderAdapter):
    """Gemini multimodal video/image understanding adapter."""

    async def execute(
        self,
        config: ProviderConfig,
        settings: Settings,
        payload: dict[str, Any],
    ) -> AdapterResponse:
        api_key = resolve_api_key(config, settings)
        if not api_key:
            raise AdapterExecutionError("GEMINI_API_KEY is not configured", unconfigured=True)
        # Delegate through Gemini API with sampled frames or source URL + structured prompt
        delegate = GeminiTextAdapter(http_client=self._http_client)
        return await delegate.execute(config, settings, payload)


class YouTubeDataAdapter(BaseProviderAdapter):
    """YouTube Data API v3 adapter for video metadata and comments (FR-M4-01, FR-M4-09)."""

    MAX_COMMENT_RESULTS = 500
    MAX_COMMENT_PAGES = 5
    MAX_COMMENT_FETCH_SECONDS = 45.0

    async def execute(
        self,
        config: ProviderConfig,
        settings: Settings,
        payload: dict[str, Any],
    ) -> AdapterResponse:
        api_key = resolve_api_key(config, settings)
        if not api_key:
            raise AdapterExecutionError("YOUTUBE_API_KEY is not configured", unconfigured=True)

        video_id = str(payload["video_id"])
        action = str(payload.get("action", "comments"))
        if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
            raise AdapterExecutionError("YouTube video ID must contain 11 valid characters.")
        max_results = max(1, min(int(payload.get("max_results", 100)), self.MAX_COMMENT_RESULTS))

        client = self._http_client or httpx.AsyncClient(timeout=config.timeout_seconds)
        close_after = self._http_client is None
        try:
            if action == "metadata":
                resp = await client.get(
                    "https://www.googleapis.com/youtube/v3/videos",
                    params={
                        "part": "snippet,contentDetails,statistics,status",
                        "id": video_id,
                        "key": api_key,
                    },
                    timeout=config.timeout_seconds,
                )
                body = self._parse_response(resp, video_id)
                items = body.get("items", [])
                if not items:
                    raise AdapterExecutionError(
                        "YouTube video was not found or is private.",
                        status_code=404,
                    )
                return AdapterResponse(payload=items[0])

            comments: list[dict[str, Any]] = []
            page_token: str | None = None
            deadline = time.monotonic() + self.MAX_COMMENT_FETCH_SECONDS
            for _ in range(self.MAX_COMMENT_PAGES):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise AdapterExecutionError(
                        "YouTube comment retrieval exceeded its time budget.",
                        retryable=False,
                        status_code=504,
                    )
                params: dict[str, Any] = {
                    "part": "snippet",
                    "videoId": video_id,
                    "maxResults": min(100, max_results - len(comments)),
                    "textFormat": "plainText",
                    "key": api_key,
                }
                if page_token:
                    params["pageToken"] = page_token
                resp = await client.get(
                    "https://www.googleapis.com/youtube/v3/commentThreads",
                    params=params,
                    timeout=min(config.timeout_seconds, remaining),
                )
                body = self._parse_response(resp, video_id)
                items = body.get("items", [])
                if not isinstance(items, list):
                    raise AdapterExecutionError("YouTube returned an invalid comment response.")
                for item in items:
                    if not isinstance(item, dict):
                        continue
                    top = item.get("snippet", {}).get("topLevelComment", {})
                    snip = top.get("snippet", {})
                    if not isinstance(snip, dict):
                        continue
                    comments.append(
                        {
                            "id": str(top.get("id", item.get("id", ""))),
                            "text": str(snip.get("textDisplay", "")),
                            "timestamp": snip.get("publishedAt"),
                            "likes": int(snip.get("likeCount", 0)),
                            "author": snip.get("authorDisplayName", "anonymous"),
                        }
                    )
                    if len(comments) >= max_results:
                        break
                page_token = body.get("nextPageToken")
                if len(comments) >= max_results or not page_token:
                    break
            return AdapterResponse(
                payload={
                    "comments": comments,
                    "video_id": video_id,
                    "retrieved_count": len(comments),
                    "truncated": bool(page_token),
                }
            )
        except httpx.TimeoutException as exc:
            raise AdapterExecutionError(
                "YouTube Data API request timed out.", retryable=True, status_code=504
            ) from exc
        except httpx.HTTPError as exc:
            raise AdapterExecutionError("YouTube Data API network error.", retryable=True) from exc
        finally:
            if close_after:
                await client.aclose()

    @staticmethod
    def _parse_response(response: httpx.Response, video_id: str) -> dict[str, Any]:
        try:
            body = response.json()
        except ValueError as exc:
            raise AdapterExecutionError(
                "YouTube Data API returned malformed JSON.", retryable=True
            ) from exc
        if not isinstance(body, dict):
            raise AdapterExecutionError("YouTube Data API returned an invalid response.")

        error_body = body.get("error")
        errors = error_body.get("errors", []) if isinstance(error_body, dict) else []
        reason = errors[0].get("reason", "") if errors and isinstance(errors[0], dict) else ""
        if response.status_code >= 400:
            if reason == "commentsDisabled":
                raise AdapterExecutionError(
                    "Comments are disabled for this YouTube video.", status_code=403
                )
            if reason in {"quotaExceeded", "dailyLimitExceeded"}:
                raise AdapterExecutionError(
                    "YouTube Data API quota is exhausted.",
                    status_code=429,
                    quota_exceeded=True,
                )
            if reason in {"keyInvalid", "accessNotConfigured", "ipRefererBlocked"}:
                raise AdapterExecutionError(
                    "YouTube API key is invalid or the YouTube Data API is not enabled.",
                    status_code=401,
                )
            if response.status_code == 404 or reason in {"videoNotFound", "notFound"}:
                raise AdapterExecutionError(
                    "YouTube video was not found or is private.", status_code=404
                )
            if response.status_code >= 500:
                raise AdapterExecutionError(
                    "YouTube Data API returned a server error.",
                    retryable=True,
                    status_code=response.status_code,
                )
            raise AdapterExecutionError(
                "YouTube Data API rejected the request. Check the video visibility and API key.",
                status_code=response.status_code,
            )
        return body


def build_default_adapters(
    http_client: httpx.AsyncClient | None = None,
) -> dict[str, BaseProviderAdapter]:
    """Instantiate adapter registry keyed by provider_type from providers.yaml."""
    return {
        "gemini": GeminiVideoAdapter(http_client=http_client),
        "gemini_text": GeminiTextAdapter(http_client=http_client),
        "openai_compatible": OpenAICompatibleTextAdapter(http_client=http_client),
        "cloudflare_llm": CloudflareTextAdapter(http_client=http_client),
        "local_ollama": OllamaTextAdapter(http_client=http_client),
        "groq_stt": GroqSTTAdapter(http_client=http_client),
        "deepgram_stt": DeepgramSTTAdapter(http_client=http_client),
        "assemblyai_stt": AssemblyAISTTAdapter(http_client=http_client),
        "local_faster_whisper": LocalFasterWhisperAdapter(http_client=http_client),
        "cloudflare_embed": CloudflareBgeM3Adapter(http_client=http_client),
        "local_bge_m3": LocalBgeM3Adapter(http_client=http_client),
        "local_rapidocr": RapidOCRAdapter(http_client=http_client),
        "local_tesseract": LocalTesseractOCRAdapter(http_client=http_client),
        "mistral_ocr": MistralOCRAdapter(http_client=http_client),
        "gemini_ocr": GeminiTextAdapter(http_client=http_client),
        "youtube_api": YouTubeDataAdapter(http_client=http_client),
    }
