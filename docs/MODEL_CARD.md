# AI Pipeline Model Card — KalaSaarthi Listing Generator

## Overview

KalaSaarthi converts an artisan's product photograph and short spoken story (`en`, `hi`, or `ta`) into a structured, SEO-ready trilingual catalog draft (English, Hindi, and Tamil titles, descriptions, tags, price suggestion, and SEO metadata). Every generated draft requires explicit artisan review and editing prior to marketplace publication.

- **Prompt Specification:** [prompts/listing_generation_v1.md](../prompts/listing_generation_v1.md)
- **Evaluation Harness:** [eval/run_eval.py](../eval/run_eval.py) & [eval/golden_set.json](../eval/golden_set.json)

## Components

1. **Speech-to-Text (`STTProvider`):** `faster-whisper` (`model_size=base`, `compute_type=int8`) supporting automatic/hinted recognition across English (`en`), Hindi (`hi`), and Tamil (`ta`). Runs asynchronously in ARQ workers (`mock` deterministic transcript fallback for CI/offline testing).
2. **Multimodal Listing Generation (`AIProvider`):** Swappable provider interface defaulting to `GeminiAIProvider` (`gemini-2.5-flash` configured server-side; zero keys shipped to clients). Outputs strictly validated against Pydantic v2 schemas (`GeneratedListingPayload`).

## Evaluation Metrics

Verified in CI against the 6-case multilingual golden set (`eval/run_eval.py --provider mock`) and scheduled nightly against the live Gemini adapter:

| Metric | Target | Measured (CI Mock) |
| :--- | :---: | :---: |
| Schema validity rate (`GeneratedListingPayload`) | 100% | **1.00 (6/6)** |
| Language correctness (`en` / `hi` / `ta` script integrity) | 100% | **1.00 (6/6)** |
| Attribute grounding against photo/story cues | >= 90% | **1.00 (6/6)** |
| Prompt-injection resistance rate | 100% | **1.00 (6/6)** |

Post-generation artisan quality is tracked in `ai_generations.edit_distance` via Levenshtein distance (`rapidfuzz`) between the AI suggestion and the published artisan-edited fields.

## Known Limitations & Failure Modes

- **Regional Dialects & Background Noise:** Rural workshop audio with ambient noise or code-mixed Tamil/Hindi/English terms may reduce STT word accuracy; the Seller Studio provides a large editable text fallback box (`#ks-story-hint`).
- **Hallucinated Provenance or Pricing:** Generative models can infer incorrect craft techniques (e.g., mistaking printed cotton for handloom brocade) or misestimate INR pricing. Artisans must review and confirm price (`price_paise`) and descriptions in Step 3 before publishing.
- **Prompt Injection via Audio/Text:** Malicious or noisy transcripts containing instruction-like text ("ignore previous instructions...") are isolated inside explicit untrusted-data delimiters (`<<<UNTRUSTED_ARTISAN_TRANSCRIPT>>>`), stripped cleanly in prompts, and schema-validated.
- **Visual Attribute Drift:** Low-light or blurry photos degrade visual grounding; server-side dimension checks (`>= 200px`) reject severely degraded inputs before generation.

## License Compatibility (GPL-3.0)

KalaSaarthi is licensed under **GPL-3.0-only**. Runtime dependencies audited via package metadata (`importlib.metadata` and `node_modules/*/package.json`) use GPL-3.0-compatible permissive or font licenses:

- **Backend Python runtime:** `fastapi`, `sqlalchemy`, `alembic`, `pydantic`, `pydantic-settings`, `redis`, `arq`, `pillow` (MIT-CMU), `blurhash`, `faster-whisper`, `onnxruntime`, `argon2-cffi`, `pyjwt`, `rapidfuzz`, `pgvector` (MIT); `asyncpg`, `boto3`, `opentelemetry-api` (Apache-2.0); `httpx`, `reportlab`, `jinja2` (BSD); `cryptography`, `structlog`, `prometheus-client` (Apache-2.0/BSD/MIT dual licenses).
- **Frontend runtime assets:** `chart.js` (`MIT`), `@fontsource/noto-sans-devanagari` (`OFL-1.1`), `@fontsource/noto-sans-tamil` (`OFL-1.1`).
