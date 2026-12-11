# ADR-0005: AI Pipeline — faster-whisper + Swappable AIProvider (Gemini Default)

- **Status:** Accepted
- **Date:** 2026-12-11

## Context
Artisans speak product stories in English, Hindi, or Tamil alongside a product photo. Browser Web Speech API lacks reliable offline/low-end mobile Tamil & Hindi accuracy, and calling Gemini directly from browser JS leaks API keys. Additionally, `faster-whisper` models vary significantly in RAM usage on a 4 GB VM.

## Decision
1. **Server-side STT:** Run `faster-whisper` (`small` or `base` `int8` quantized on CPU, configurable via `WHISPER_MODEL_SIZE`) inside the ARQ worker with `en`/`hi`/`ta` language identification. Default `base` int8 (~250 MB RAM) or `small` int8 (~500 MB RAM) depending on VM memory profiling, keeping worker peak RSS under 1.3 GB.
2. **Swappable `AIProvider`:** Define an abstract `AIProvider` protocol (`generate_listing(image_bytes, mime_type, transcript, source_language, prompt_template) -> GeneratedListing`) with a Gemini adapter (`google-genai`) as default and a deterministic `MockAIProvider` for CI/evals/dev without API keys.
3. **Hardening & Quality:** Versioned prompts in `prompts/`, strict Pydantic JSON output validation, prompt-injection isolation (transcript wrapped in untrusted XML/data delimiters with explicit ignore-instructions system rules), timeouts, jittered retries, Redis circuit breaker, content-hash cache, per-user daily quotas, and edit-distance tracking in `ai_generations`.

## Consequences
- API keys never leave backend environment variables.
- Prompt regressions are caught deterministically in CI via `eval/` golden tests before deployment.
