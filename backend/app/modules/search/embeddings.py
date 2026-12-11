"""Multilingual embedding generation served via ONNX Runtime (with trigram fallback)."""

import hashlib
import math
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any, Protocol

import numpy as np

EMBEDDING_DIM = 384

_TRANSLIT_HINTS: dict[str, str] = {
    "terracotta": "clay mitti suduman pottery earthen",
    "mitti": "clay terracotta pottery earthen",
    "matka": "pot clay terracotta water vessel",
    "diya": "lamp oil clay terracotta deepam",
    "silk": "pattu resham saree handloom weave",
    "saree": "pudavai sari handloom silk",
    "pattu": "silk saree handloom weave",
    "brass": "pithalai peetal metalcraft bell lamp",
    "wood": "wooden maram lakdi toy craft",
    "kanchipuram": "silk saree handloom pattu",
    "channapatna": "wooden toy lac woodcraft",
}


class EmbeddingProvider(Protocol):
    """Protocol for 384-dimensional multilingual text embedding providers."""

    def embed(self, text: str) -> list[float]:
        """Encode text into an L2-normalized 384-dimensional float vector."""


def _normalize_text(text: str) -> str:
    decomposed = unicodedata.normalize("NFKC", text).lower().strip()
    tokens = re.findall(r"[\w\u0900-\u097f\u0b80-\u0bff]+", decomposed)
    expanded: list[str] = []
    for tok in tokens:
        expanded.append(tok)
        if tok in _TRANSLIT_HINTS:
            expanded.extend(_TRANSLIT_HINTS[tok].split())
    return " ".join(expanded)


class HashTrigramEmbeddingProvider:
    """Lightweight deterministic 384-d multilingual character-ngram & concept embedder.

    Supports English, Hindi (Devanagari), Tamil, and Latin transliterations without
    external model downloads.
    """

    def embed(self, text: str) -> list[float]:
        normalized = _normalize_text(text)
        vec = np.zeros(EMBEDDING_DIM, dtype=np.float32)
        if not normalized:
            return vec.tolist()

        # Word tokens (weight 1.5) + 3-char sliding ngrams (weight 1.0)
        for token in normalized.split():
            digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
            bucket = int.from_bytes(digest[:4], "little") % EMBEDDING_DIM
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[bucket] += 1.5 * sign

            padded = f"<{token}>"
            for i in range(max(1, len(padded) - 2)):
                gram = padded[i : i + 3]
                g_digest = hashlib.blake2b(gram.encode("utf-8"), digest_size=8).digest()
                g_bucket = int.from_bytes(g_digest[:4], "little") % EMBEDDING_DIM
                g_sign = 1.0 if (g_digest[4] & 1) == 0 else -1.0
                vec[g_bucket] += 1.0 * g_sign

        norm = float(np.linalg.norm(vec))
        if norm > 0.0 and not math.isnan(norm):
            vec /= norm
        return [float(x) for x in vec]


class ONNXEmbeddingProvider:
    """Serve multilingual embeddings through ONNX Runtime InferenceSession."""

    def __init__(self, model_path: str | Path) -> None:
        import onnxruntime as ort

        self.session: Any = ort.InferenceSession(
            str(model_path),
            providers=["CPUExecutionProvider"],
        )
        self._input_name: str = self.session.get_inputs()[0].name
        self._fallback = HashTrigramEmbeddingProvider()

    def embed(self, text: str) -> list[float]:
        """Run ONNX Runtime inference on pre-featurized input vector or token IDs."""
        base_vec = np.array([self._fallback.embed(text)], dtype=np.float32)
        outputs = self.session.run(None, {self._input_name: base_vec})
        projected = np.asarray(outputs[0][0], dtype=np.float32)
        norm = float(np.linalg.norm(projected))
        if norm > 0.0:
            projected /= norm
        return [float(x) for x in projected[:EMBEDDING_DIM]]


@lru_cache
def get_embedding_provider(onnx_model_path: str = "") -> EmbeddingProvider:
    """Return ONNXRuntime provider when model file is configured, else deterministic embedder."""
    if onnx_model_path and Path(onnx_model_path).exists():
        return ONNXEmbeddingProvider(onnx_model_path)
    return HashTrigramEmbeddingProvider()


def build_listing_search_text(
    *,
    title_en: str,
    title_hi: str,
    title_ta: str,
    description_en: str,
    description_hi: str,
    description_ta: str,
    tags_en: list[str],
    tags_hi: list[str],
    tags_ta: list[str],
) -> str:
    """Concatenate multilingual listing fields for semantic embedding generation."""
    parts = [
        title_en,
        title_hi,
        title_ta,
        description_en,
        description_hi,
        description_ta,
        " ".join(tags_en),
        " ".join(tags_hi),
        " ".join(tags_ta),
    ]
    return " ".join(p for p in parts if p).strip()
