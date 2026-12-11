"""Swappable AIProvider interface, Gemini adapter, Mock adapter, retries & circuit breaker."""

import asyncio
import base64
import json
import random
import time
from dataclasses import dataclass
from typing import Any, Protocol

import httpx
from pydantic import ValidationError
from redis.asyncio import Redis

from app.core.config import Settings
from app.core.logging import get_logger
from app.modules.ai.prompts import build_hardened_user_prompt
from app.modules.ai.schemas import GeneratedListingPayload

logger = get_logger(__name__)


class AIProviderError(RuntimeError):
    """Raised when an AI provider fails or returns invalid structured output."""


class CircuitBreakerOpenError(AIProviderError):
    """Raised when the AI circuit breaker is open."""


@dataclass(frozen=True)
class AIProviderResult:
    """Structured AI generation output with token and latency telemetry."""

    payload: GeneratedListingPayload
    model: str
    latency_ms: int
    prompt_tokens: int
    completion_tokens: int


class AIProvider(Protocol):
    """Swappable LLM provider interface."""

    model_name: str

    async def generate_listing(
        self,
        *,
        image_bytes: bytes,
        image_mime: str,
        transcript: str,
        language_hint: str | None,
        system_prompt: str,
    ) -> AIProviderResult:
        """Generate a validated multilingual listing from image + transcript."""


class RedisCircuitBreaker:
    """Redis-backed failure counter circuit breaker for external AI calls."""

    def __init__(
        self,
        redis: Redis,
        *,
        name: str = "ai:gemini",
        failure_threshold: int = 5,
        recovery_seconds: int = 60,
    ) -> None:
        self.redis = redis
        self.failure_key = f"cb:{name}:failures"
        self.open_key = f"cb:{name}:open"
        self.failure_threshold = failure_threshold
        self.recovery_seconds = recovery_seconds

    async def ensure_closed(self) -> None:
        """Reject immediately when circuit breaker is open."""
        is_open = await self.redis.get(self.open_key)
        if is_open:
            raise CircuitBreakerOpenError("AI provider circuit breaker is temporarily open")

    async def record_success(self) -> None:
        """Reset failure count after a successful call."""
        await self.redis.delete(self.failure_key, self.open_key)

    async def record_failure(self) -> None:
        """Increment failure count and trip circuit once threshold is crossed."""
        failures = await self.redis.incr(self.failure_key)
        if failures == 1:
            await self.redis.expire(self.failure_key, self.recovery_seconds * 2)
        if failures >= self.failure_threshold:
            await self.redis.set(self.open_key, "1", ex=self.recovery_seconds)
            await self.redis.delete(self.failure_key)


class MockAIProvider:
    """Deterministic multilingual AIProvider for tests, CI evals, and offline dev."""

    def __init__(self, model_name: str = "mock-artisan-v1") -> None:
        self.model_name = model_name

    async def generate_listing(
        self,
        *,
        image_bytes: bytes,
        image_mime: str,
        transcript: str,
        language_hint: str | None,
        system_prompt: str,
    ) -> AIProviderResult:
        started = time.perf_counter()
        lower = transcript.lower()

        if any(ord(ch) in range(0x0B80, 0x0C00) for ch in transcript):
            src_lang: str = "ta"
        elif any(ord(ch) in range(0x0900, 0x0980) for ch in transcript):
            src_lang = "hi"
        elif language_hint in ("en", "hi", "ta"):
            src_lang = language_hint
        else:
            src_lang = "en"

        if "silk" in lower or "saree" in lower or "பட்டு" in transcript or "साड़ी" in transcript:
            category = "handloom"
            en_title = "Handwoven Mulberry Silk Saree"
            hi_title = "हाथ से बुनी शहतूत रेशम साड़ी"
            ta_title = "கையால் நெய்யப்பட்ட மல்பெரி பட்டுப் புடவை"
            price_paise = 650000
            tags_en = ["handloom", "silk saree", "traditional weave"]
            tags_hi = ["हैंडलूम", "रेशम साड़ी", "पारंपरिक बुनाई"]
            tags_ta = ["கைத்தறி", "பட்டுப் புடவை", "பாரம்பரிய நெசவு"]
        elif "brass" in lower or "bell" in lower or "பித்தளை" in transcript or "पीतल" in transcript:
            category = "metalcraft"
            en_title = "Handcrafted Traditional Brass Craft"
            hi_title = "हस्तनिर्मित पारंपरिक पीतल शिल्प"
            ta_title = "கையால் செய்யப்பட்ட பாரம்பரிய பித்தளை கலைப்பொருள்"
            price_paise = 180000
            tags_en = ["brass", "metalcraft", "artisan decor"]
            tags_hi = ["पीतल", "धातु शिल्प", "सजावट"]
            tags_ta = ["பித்தளை", "உலோகக் கலை", "கைவினை"]
        elif "wood" in lower or "toy" in lower or "மர" in transcript or "लकड़ी" in transcript:
            category = "woodcraft"
            en_title = "Hand-Turned Lacquered Wooden Toy"
            hi_title = "हाथ से बना लाह लकड़ी का खिलौना"
            ta_title = "கையால் செதுக்கப்பட்ட மர பொம்மை"
            price_paise = 75000
            tags_en = ["woodcraft", "wooden toy", "eco friendly"]
            tags_hi = ["लकड़ी शिल्प", "खिलौना", "हस्तशिल्प"]
            tags_ta = ["மரவேலை", "மர பொம்மை", "கைவினை"]
        else:
            category = "pottery"
            en_title = "Handmade Terracotta Clay Craft"
            hi_title = "हस्तनिर्मित पारंपरिक टेराकोटा मिट्टी शिल्प"
            ta_title = "கையால் செய்யப்பட்ட பாரம்பரிய சுடுமண் கலைப்பொருள்"
            price_paise = 45000
            tags_en = ["terracotta", "handmade pottery", "indian craft"]
            tags_hi = ["टेराकोटा", "मिट्टी शिल्प", "हस्तशिल्प"]
            tags_ta = ["சுடுமண்", "மண்பாண்டம்", "கைவினை"]

        payload = GeneratedListingPayload.model_validate(
            {
                "source_language": src_lang,
                "suggested_category_slug": category,
                "suggested_price_paise": price_paise,
                "en": {
                    "title": en_title,
                    "description": (
                        f"{en_title} made by traditional rural artisans using authentic "
                        "techniques and natural materials."
                    ),
                    "tags": tags_en,
                },
                "hi": {
                    "title": hi_title,
                    "description": (
                        f"{hi_title} पारंपरिक कारीगरों द्वारा प्रामाणिक तकनीकों और "
                        "प्राकृतिक सामग्री से तैयार किया गया है।"
                    ),
                    "tags": tags_hi,
                },
                "ta": {
                    "title": ta_title,
                    "description": (
                        f"{ta_title} பாரம்பரிய கைவினைஞர்களால் இயற்கை பொருட்களைக் கொண்டு "
                        "நேர்த்தியாக உருவாக்கப்பட்டது."
                    ),
                    "tags": tags_ta,
                },
                "seo_meta": {
                    "meta_title": f"{en_title} | KalaSaarthi",
                    "meta_description": (
                        f"Buy authentic {en_title.lower()} directly from Indian "
                        "artisans on KalaSaarthi."
                    ),
                    "keywords": [*tags_en, "indian artisan", "handmade"],
                },
            }
        )
        elapsed_ms = max(1, int((time.perf_counter() - started) * 1000))
        return AIProviderResult(
            payload=payload,
            model=self.model_name,
            latency_ms=elapsed_ms,
            prompt_tokens=120,
            completion_tokens=210,
        )


class GeminiAIProvider:
    """Google Gemini multimodal structured-JSON adapter over REST API."""

    def __init__(
        self,
        *,
        api_key: str,
        model_name: str = "gemini-2.5-flash",
        timeout_seconds: int = 30,
        max_retries: int = 3,
    ) -> None:
        if not api_key:
            raise AIProviderError("GEMINI_API_KEY is required when AI_PROVIDER=gemini")
        self.api_key = api_key
        self.model_name = model_name
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries

    async def generate_listing(
        self,
        *,
        image_bytes: bytes,
        image_mime: str,
        transcript: str,
        language_hint: str | None,
        system_prompt: str,
    ) -> AIProviderResult:
        """Call Gemini generateContent with retries, jitter, and Pydantic validation."""
        endpoint = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model_name}:generateContent"
        )
        user_prompt = build_hardened_user_prompt(
            transcript=transcript,
            language_hint=language_hint,
        )
        body: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {
                            "inlineData": {
                                "mimeType": image_mime,
                                "data": base64.b64encode(image_bytes).decode("ascii"),
                            }
                        },
                        {"text": user_prompt},
                    ],
                }
            ],
            "generationConfig": {
                "temperature": 0.2,
                "responseMimeType": "application/json",
                "responseJsonSchema": GeneratedListingPayload.model_json_schema(),
            },
        }

        last_exc: Exception | None = None
        started = time.perf_counter()

        async with httpx.AsyncClient(timeout=httpx.Timeout(self.timeout_seconds)) as http:
            for attempt in range(self.max_retries):
                try:
                    resp = await http.post(
                        endpoint,
                        headers={
                            "Content-Type": "application/json",
                            "x-goog-api-key": self.api_key,
                        },
                        json=body,
                    )
                    if resp.status_code in (429, 500, 502, 503, 504):
                        raise AIProviderError(f"Transient Gemini HTTP {resp.status_code}")
                    resp.raise_for_status()
                    data = resp.json()
                    raw_text = data["candidates"][0]["content"]["parts"][0]["text"]
                    parsed = GeneratedListingPayload.model_validate_json(raw_text)
                    usage = data.get("usageMetadata", {})
                    elapsed_ms = int((time.perf_counter() - started) * 1000)
                    return AIProviderResult(
                        payload=parsed,
                        model=self.model_name,
                        latency_ms=elapsed_ms,
                        prompt_tokens=int(usage.get("promptTokenCount", 0)),
                        completion_tokens=int(usage.get("candidatesTokenCount", 0)),
                    )
                except (
                    httpx.HTTPError,
                    KeyError,
                    IndexError,
                    json.JSONDecodeError,
                    ValidationError,
                    AIProviderError,
                ) as exc:
                    last_exc = exc
                    if attempt < self.max_retries - 1:
                        backoff = (0.5 * (2**attempt)) + random.uniform(0.05, 0.35)  # noqa: S311
                        await asyncio.sleep(backoff)

        raise AIProviderError(
            f"Gemini generation failed after {self.max_retries} attempts: {last_exc}"
        )


def get_ai_provider(settings: Settings) -> AIProvider:
    """Instantiate configured AIProvider adapter."""
    if settings.ai_provider == "gemini":
        return GeminiAIProvider(
            api_key=settings.gemini_api_key,
            model_name=settings.gemini_model,
            timeout_seconds=settings.ai_request_timeout_seconds,
        )
    return MockAIProvider()
