"""Speech-to-text providers using faster-whisper with en/hi/ta language ID."""

import time
from dataclasses import dataclass
from io import BytesIO
from typing import Any, Protocol

import anyio

from app.core.config import Settings

SUPPORTED_STT_LANGUAGES = frozenset({"en", "hi", "ta"})


@dataclass(frozen=True)
class TranscriptResult:
    """STT output with detected language and inference latency."""

    text: str
    language: str
    duration_ms: int


class STTProvider(Protocol):
    """Speech-to-text abstraction."""

    async def transcribe(
        self, audio_bytes: bytes, *, language_hint: str | None = None
    ) -> TranscriptResult:
        """Transcribe audio bytes and identify primary language (en, hi, ta)."""


class MockSTTProvider:
    """Deterministic STT provider for tests and CI without model weight downloads."""

    async def transcribe(
        self, audio_bytes: bytes, *, language_hint: str | None = None
    ) -> TranscriptResult:
        lang = language_hint if language_hint in SUPPORTED_STT_LANGUAGES else "en"
        samples = {
            "en": "Handmade terracotta clay oil lamp crafted in our village workshop.",
            "hi": "यह हाथ से बना मिट्टी का दीया हमारे गाँव की कार्यशाला में बनाया गया है।",
            "ta": "எங்கள் கிராமத்து பட்டறையில் கையால் செய்யப்பட்ட சுடுமண் விளக்கு இது.",
        }
        return TranscriptResult(
            text=samples[lang],
            language=lang,
            duration_ms=12,
        )


class FasterWhisperSTTProvider:
    """Local CPU faster-whisper transcription tuned for 2 vCPU / 4 GB RAM."""

    def __init__(self, *, model_size: str = "base", compute_type: str = "int8") -> None:
        self.model_size = model_size
        self.compute_type = compute_type
        self._model: Any = None

    def _get_model(self) -> Any:
        if self._model is None:
            from faster_whisper import WhisperModel

            self._model = WhisperModel(
                self.model_size,
                device="cpu",
                compute_type=self.compute_type,
                cpu_threads=2,
            )
        return self._model

    async def transcribe(
        self, audio_bytes: bytes, *, language_hint: str | None = None
    ) -> TranscriptResult:
        """Run CPU speech-to-text in a worker thread with language restriction."""

        def _run() -> TranscriptResult:
            started = time.perf_counter()
            model = self._get_model()
            lang_arg = language_hint if language_hint in SUPPORTED_STT_LANGUAGES else None
            segments, info = model.transcribe(
                BytesIO(audio_bytes),
                language=lang_arg,
                vad_filter=True,
                beam_size=1,
            )
            text = " ".join(seg.text.strip() for seg in segments if seg.text.strip()).strip()
            detected = getattr(info, "language", None) or lang_arg or "en"
            if detected not in SUPPORTED_STT_LANGUAGES:
                detected = lang_arg or "en"
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            return TranscriptResult(text=text, language=detected, duration_ms=elapsed_ms)

        return await anyio.to_thread.run_sync(_run)


def get_stt_provider(settings: Settings) -> STTProvider:
    """Build configured STT provider."""
    if settings.ai_provider == "mock" or settings.app_env == "test":
        return MockSTTProvider()
    return FasterWhisperSTTProvider(
        model_size=settings.whisper_model_size,
        compute_type=settings.whisper_compute_type,
    )
