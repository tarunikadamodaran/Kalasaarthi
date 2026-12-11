# KalaSaarthi System Architecture

## 1. Overview & Design Goals

KalaSaarthi is a production-grade, multilingual (`en`, `hi`, `ta`) AI marketplace for traditional artisans. Artisans capture a product photo and record a voice story in English, Hindi, or Tamil; the backend asynchronously transcribes the audio, generates an SEO-optimized, attribute-grounded listing in the artisan's language plus translations into the other two languages, streams live progress via SSE, and lets the artisan review and edit before publishing. Buyers browse crawlable, server-rendered product pages with live inventory updates, search (full-text + fuzzy + semantic), and checkout via Razorpay.

### Constraints & Targets
- **Single-VM Budget:** Runs completely under Docker Compose on a 2 vCPU / 4 GB RAM VM.
- **Tech Stack:** Python 3.12 (FastAPI, Pydantic v2, SQLAlchemy 2.0 async, Alembic, ARQ), PostgreSQL 16 (`pg_trgm`, `unaccent`, `pgvector`), Redis 7, MinIO/R2/S3, Vanilla JavaScript ES2023 (JSDoc + `tsc --checkJs`, Vite), HTML5 + Jinja2 SSR, Modern CSS3.
- **Zero Firebase Runtime Dependency:** Only `scripts/migrate_firebase.py` may reference `firebase-admin` as a one-off migration script.
- **Security & Compliance:** OWASP ASVS L2, nonce-based strict CSP, DPDP Act 2023 export/deletion/consent, no secrets in repo or browser.

---

## 2. High-Level System Diagram

```mermaid
flowchart LR
    subgraph Clients
        Seller["Seller PWA<br/>(ES2023 + Web Components + IDB Queue)"]
        Buyer["Buyer Browser / Search Crawlers<br/>(Jinja2 SSR + Progressive ES2023)"]
    end

    Caddy["Caddy Reverse Proxy<br/>(Auto-TLS, HSTS, Security Headers)"]

    subgraph App["FastAPI Application (Python 3.12)"]
        API["REST API (/api/v1/*)"]
        SSR["Jinja2 SSR (/products/*, /sitemap.xml)"]
        SSE["SSE Gateway (/api/v1/realtime/events)"]
        Metrics["/metrics, /healthz, /readyz"]
    end

    subgraph Worker["ARQ Async Workers"]
        STT["faster-whisper STT (en/hi/ta)"]
        LLM["AIProvider (Gemini default)"]
        MediaProc["Media Processor (EXIF strip, WebP/AVIF, blurhash)"]
        Embed["ONNX Runtime Embeddings"]
    end

    PG[("PostgreSQL 16<br/>pg_trgm + unaccent + pgvector")]
    Redis[("Redis 7<br/>Cache, Rate Limit, ARQ Queue, Pub/Sub")]
    S3[("MinIO / Cloudflare R2<br/>Photos & Opus Voice Clips")]
    Gemini["External LLM API (Gemini)"]
    SMS["SMSProvider (Console / Prod)"]
    Razorpay["Razorpay API & Webhooks"]

    Seller --> Caddy
    Buyer --> Caddy
    Caddy --> API
    Caddy --> SSR
    Caddy --> SSE

    API --> PG
    API --> Redis
    API --> S3
    API --> SMS
    API --> Razorpay
    SSR --> PG
    SSE --> Redis

    Redis --> Worker
    Worker --> PG
    Worker --> S3
    Worker --> Redis
    LLM --> Gemini
```

---

## 3. Repository Layout

```text
Kalasaarthi/
├── backend/
│   ├── app/
│   │   ├── core/           # config, logging (structlog), security, telemetry, db, redis
│   │   ├── modules/
│   │   │   ├── auth/       # JWT + rotating refresh cookies, OTP, argon2id, scrypt migration
│   │   │   ├── users/      # user accounts, DPDP export/delete/consent
│   │   │   ├── sellers/    # seller_profiles, analytics, verification
│   │   │   ├── listings/   # multilingual listings, drafts, stock decrement, SSR routes
│   │   │   ├── media/      # presigned URLs, magic-byte validation, EXIF strip, variants
│   │   │   ├── ai/         # STT (faster-whisper), AIProvider, prompt loader, quotas, circuit breaker
│   │   │   ├── search/     # FTS + pg_trgm + unaccent + pgvector ONNX semantic search
│   │   │   ├── orders/     # cart, checkout, state machine, invoice PDFs, PIN validation
│   │   │   ├── payments/   # Razorpay test-mode orders & idempotent webhook verifier
│   │   │   ├── notifications/ # SMSProvider + in-app/email hooks
│   │   │   ├── admin/      # moderation, audit_log viewer
│   │   │   ├── realtime/   # Redis pub/sub -> authenticated SSE with Last-Event-ID
│   │   │   └── health/     # /healthz, /readyz, /metrics
│   │   ├── templates/      # Jinja2 SSR templates (product pages, catalog, legal)
│   │   └── workers/        # ARQ worker entrypoint & background tasks
│   ├── alembic/            # Async SQLAlchemy migrations
│   ├── tests/              # pytest unit & integration tests (85%+ coverage gate)
│   └── pyproject.toml      # uv, ruff, mypy --strict, pytest
├── frontend/
│   ├── src/
│   │   ├── js/
│   │   │   ├── api/        # client.js (AbortController, single-flight 401 refresh, errors)
│   │   │   ├── state/      # store.js (observable pub-sub)
│   │   │   ├── router/     # History API router
│   │   │   ├── components/ # Web Components (voice recorder, 3-step wizard, charts)
│   │   │   ├── i18n/       # en.json, hi.json, ta.json, Intl & plural runtime
│   │   │   └── pwa/        # service worker + IndexedDB offline draft queue
│   │   ├── css/            # @layer design tokens, logical properties, dark mode, fonts
│   │   └── fonts/          # Self-hosted subsetted Noto Sans Tamil & Devanagari
│   ├── tests/              # Vitest unit tests (80%+ coverage gate) & Playwright e2e
│   ├── package.json
│   └── vite.config.js
├── prompts/                # Versioned AI prompt templates & schemas (v1, ...)
├── eval/                   # Golden dataset & evaluation harness (CI mock + nightly real)
├── infra/                  # Dockerfiles, compose files, Caddy, Prometheus, Grafana, alerts, k6
├── scripts/                # migrate_firebase.py, backup/restore, font subsetting, benchmarks
└── docs/                   # AUDIT.md, ARCHITECTURE.md, MIGRATION_BLUEPRINT.md, adr/, runbooks
```

---

## 4. Core Flows & Architectural Decisions

### 4.1 Authentication & RBAC
- **Buyers:** Email + password hashed with `argon2id`. Migrated Firebase users with `scrypt` hashes are verified once via Firebase-compatible scrypt (`backend/app/modules/auth/scrypt_legacy.py`) and transparently upgraded to `argon2id` in PostgreSQL.
- **Artisans (Sellers):** Phone number + 6-digit OTP via `SMSProvider` (`ConsoleSMSProvider` in dev, pluggable provider in prod).
- **Session Mechanics:** Short-lived JWT access token (`15m`) + rotating opaque refresh token stored SHA-256 hashed in PostgreSQL (`refresh_tokens` with token family ID for reuse detection). Delivered via `httpOnly; Secure; SameSite=Lax` cookies plus CSRF double-submit token header (`X-CSRF-Token`) on state-mutating endpoints.
- **Abuse Protection:** Per-IP and per-account Redis sliding-window rate limits and progressive lockout after consecutive failures.

### 4.2 Data Model & Concurrency
- All primary keys use **UUIDv7** (time-ordered, index-friendly).
- Soft delete (`deleted_at`) and audit timestamps (`created_at`, `updated_at`) across core entities.
- `listings` stores `status` (`draft | published | archived`), optimistic concurrency `version`, canonical `source_language` (`en | hi | ta`), and per-language fields (`title_en/hi/ta`, `description_en/hi/ta`, `tags_en/hi/ta`, `seo_meta` JSONB).
- Inventory updates execute atomically in SQL (`WHERE stock_qty >= :qty`) inside order checkout transactions to prevent overselling.

### 4.3 Media Pipeline
- Direct browser-to-S3/MinIO upload via short-lived presigned PUT URLs (scoped by size & content type).
- Backend confirmation validates magic bytes, file size, and image dimensions (`Pillow`), strips EXIF metadata, generates responsive WebP/AVIF variants (`320w`, `640w`, `1200w`) + `blurhash`, and stores voice clips as `audio/webm;codecs=opus` subject to a configurable retention TTL.

### 4.4 AI Listing Pipeline
1. Seller uploads photo + voice clip (`en`/`hi`/`ta`) -> backend creates `ai_generations` row (`pending`) and enqueues ARQ job.
2. ARQ worker runs `faster-whisper` (`small`/`base` int8 CPU model sized for 2 vCPU / 4 GB RAM) to produce transcript + detected language.
3. Worker constructs a hardened prompt from versioned `prompts/` (delimiting transcript strictly as untrusted user data) and calls `AIProvider` (Gemini adapter default) with image + transcript.
4. Output is validated against a strict Pydantic schema (title, description, tags, category, SEO metadata in source language + translations into the other two languages).
5. Reliability controls: per-request timeouts, exponential backoff with jitter, Redis-backed circuit breaker, idempotency keys, SHA-256 `(image_hash, transcript_hash, prompt_version)` content cache, and per-seller daily quotas.
6. Progress (`queued -> transcribing -> generating -> completed/failed`) streams via SSE.
7. Artisan reviews and edits fields in the UI before publishing; Levenshtein/normalized edit distance is logged back to `ai_generations`.

### 4.5 Search & Realtime
- **Realtime:** Redis Pub/Sub topics (`catalog:inventory`, `jobs:{job_id}`, `orders:{user_id}`) bridged to SSE with 15s keepalive heartbeats and `Last-Event-ID` catch-up from a bounded Redis stream/buffer.
- **Search:** PostgreSQL `tsvector` + `unaccent` + `pg_trgm` trigram similarity across `en`/`hi`/`ta` and Latin transliterations, with faceted filters, keyset pagination, and Redis query caching. Phase 5 adds `pgvector` semantic similarity using a lightweight quantized multilingual ONNX embedding model.

### 4.6 Memory Budget Allocation (2 vCPU / 4 GB VM)
| Service | Memory Limit | Notes |
| :--- | ---: | :--- |
| PostgreSQL 16 | 768 MB | `shared_buffers=256MB`, `effective_cache_size=512MB` |
| Redis 7 | 192 MB | `maxmemory 160mb`, `allkeys-lru` for cache (separate DB/noeviction or AOF for ARQ queue) |
| MinIO (dev; R2 in prod) | 256 MB | Local S3-compatible object store |
| FastAPI API (2 workers) | 512 MB | Async uvicorn workers |
| ARQ Worker (STT + ONNX + Media) | 1,280 MB | `faster-whisper` int8 (`base`/`small`), single concurrency slot for heavy ML jobs |
| Caddy + Prometheus + Grafana (prod profile) | 512 MB | Retention tuned for single-node VM |
| **Total Peak Envelope** | **~3.5 GB** | Leaves ~500 MB OS/page-cache headroom on 4 GB VM |
