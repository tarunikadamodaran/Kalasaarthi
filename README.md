# KalaSaarthi

AI-powered multilingual craft marketplace connecting Indian traditional artisans with buyers. Artisans snap a photo and record a voice story in **English**, **Hindi**, or **Tamil**; KalaSaarthi transcribes the audio with `faster-whisper`, synthesizes an SEO-optimized trilingual listing via a swappable `AIProvider` (Google Gemini by default) for artisan review and edit, and publishes crawlable Jinja2 SSR product pages with live inventory SSE updates.

> Licensed under **GPL-3.0-only** ([LICENSE.txt](LICENSE.txt)).

---

## Architecture

```mermaid
flowchart LR
    Artisan["Artisan Mobile PWA<br/>(Vanilla ES2023 + IndexedDB Queue)"]
    Buyer["Buyer Browser / Crawlers<br/>(Jinja2 SSR + JSON-LD + OpenGraph)"]
    Caddy["Caddy Auto-TLS / Headers"]
    API["FastAPI (Async Python 3.12)<br/>Auth, Listings, Orders, SSE, SSR"]
    Worker["ARQ Background Worker<br/>Media Variants, faster-whisper, Gemini"]
    PG[("PostgreSQL 16<br/>pg_trgm + unaccent + pgvector")]
    Redis[("Redis 7<br/>Cache, Rate Limits, Streams, Queue")]
    S3[("S3 / MinIO / R2<br/>WebP + AVIF Variants & Voice Clips")]
    Prom["Prometheus & Grafana<br/>metrics, traces, alerts"]

    Artisan -->|"HTTP/2 + SSE"| Caddy
    Buyer -->|"SSR HTML + Cart API"| Caddy
    Caddy --> API
    Artisan -->|"Presigned PUT (Media)"| S3
    API --> PG
    API --> Redis
    API --> S3
    Redis --> Worker
    Worker --> PG
    Worker --> S3
    Prom --> API
```

For full technical design specs and decision history, see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/AUDIT.md](docs/AUDIT.md), [docs/MIGRATION_BLUEPRINT.md](docs/MIGRATION_BLUEPRINT.md), and [docs/adr/](docs/adr/).

---

## Quickstart (5 Commands or Fewer)

Prerequisites: Docker & Docker Compose v2, `make` (or `docker compose`), `uv`, and Node.js 22.

```bash
git clone https://github.com/tarunikadamodaran/Kalasaarthi.git && cd Kalasaarthi
make up
make migrate
make test
```

- **SSR Marketplace & SEO Product Catalog:** `http://localhost:8000/` (`/?lang=en|hi|ta`)
- **Artisan Studio & Cart PWA:** `http://localhost:8000/app`
- **Interactive OpenAPI Docs:** `http://localhost:8000/docs`
- **Health & Prometheus Metrics:** `http://localhost:8000/healthz`, `/readyz`, `/metrics`

All environment variables are documented in [.env.example](.env.example).

---

## Screenshots

| SSR Marketplace (`/?lang=en`) | Artisan Mobile Studio (`/app`) |
| :---: | :---: |
| ![SSR Marketplace Home](docs/screenshots/marketplace-ssr.png) | ![Seller Studio Mobile PWA](docs/screenshots/seller-studio.png) |

---

## Measured Benchmarks & Quality Metrics

Measured with [scripts/benchmark_listing.py](scripts/benchmark_listing.py) across **10 measured iterations** (2 warmup runs excluded) on the local Docker Compose stack (PostgreSQL 16, Redis 7, MinIO S3, Uvicorn API) executing the complete seller flow (OTP/media presign -> direct S3 PUT -> Pillow EXIF-strip/WebP+AVIF/BlurHash confirmation -> `MockAIProvider` generation -> artisan accept -> atomic publish -> Jinja2 SSR product render):

| Metric | Measured Latency |
| :--- | :---: |
| End-to-end listing creation **p50** | **440.45 ms** |
| End-to-end listing creation **p95** | **478.36 ms** |
| End-to-end range (**min / max**) | **423.11 ms / 478.36 ms** |
| Media presign + PUT + variant processing (p50) | **258.96 ms** |
| AI listing generation harness (p50, `MockAIProvider`) | **74.91 ms** |
| Accept + publish + Jinja2 SSR render (p50) | **106.28 ms** |

> [!NOTE]
> Live production latency with `AI_PROVIDER=gemini` (`gemini-2.5-flash`) and `faster-whisper` (`base` `int8` CPU inference) includes external API RTT and speech transcription time (budgeted in [prompts/listing_generation_v1.md](prompts/listing_generation_v1.md) and [docs/SLOs.md](docs/SLOs.md) at `< 5 s` p95 for async AI job completion). For AI accuracy, safety limits, and failure modes, see [docs/MODEL_CARD.md](docs/MODEL_CARD.md).

---

## Repository Layout

```text
backend/     FastAPI async API, ARQ workers, SQLAlchemy 2.0 + Alembic migrations, pytest suite
frontend/    Vite Vanilla ES2023 Web Components, CSS3 tokens, i18n (en/hi/ta), PWA, Vitest + Playwright
infra/       Docker Compose (dev & prod with Caddy), Prometheus alerts, Grafana dashboards, k6 load tests
prompts/     Versioned system prompts with prompt-injection delimiter contracts
eval/        Golden dataset & automated AI evaluation harness (schema, language, grounding, injection)
scripts/     Postgres backup/restore scripts, listing benchmark, one-off Firebase migration tool
docs/        Audit, Architecture, ADRs, Migration Blueprint, SLOs, Runbook, Model Card, Screenshots
```

---

## Security & Compliance

- Zero Firebase runtime dependencies (`scripts/migrate_firebase.py` is the isolated one-off migration CLI).
- OWASP ASVS L2 transport/header controls: short-lived JWTs + hashed rotating refresh tokens with reuse detection, HMAC CSRF double-submit cookies, `argon2id` passwords, SSRF validation on outbound fetches, magic-byte & EXIF-strip media hardening, nonce-based strict CSP on SSR HTML.
- DPDP Act 2023 consent timestamps, user JSON export (`/api/v1/users/me/export`), and soft-delete + anonymization (`/api/v1/users/me`).

See [SECURITY.md](SECURITY.md), [SECURITY_NOTES.md](SECURITY_NOTES.md), and [CONTRIBUTING.md](CONTRIBUTING.md).
