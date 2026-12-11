<div align="center">

# KalaSaarthi

**AI-Powered Multilingual Marketplace for Indian Traditional Artisans**

Artisans capture a craft photograph and speak a short story in **English**, **Hindi**, or **Tamil**. KalaSaarthi transcribes the voice clip with `faster-whisper`, generates structured, SEO-ready trilingual listings through a swappable `AIProvider` (Google Gemini by default) for artisan review, and publishes crawlable server-rendered product pages with real-time SSE inventory updates.

[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-Async-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![PostgreSQL 16](https://img.shields.io/badge/PostgreSQL-16%20+%20pgvector-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Redis 7](https://img.shields.io/badge/Redis-7%20+%20ARQ-DC382D?style=for-the-badge&logo=redis&logoColor=white)](https://redis.io/)
[![JavaScript ES2023](https://img.shields.io/badge/JavaScript-ES2023%20%2B%20JSDoc-F7DF1E?style=for-the-badge&logo=javascript&logoColor=black)](https://developer.mozilla.org/)
[![License: GPL-3.0](https://img.shields.io/badge/License-GPL--3.0--only-9A3412?style=for-the-badge)](LICENSE.txt)

</div>

---

## Tech Stack

<table width="100%">
  <tr>
    <td width="50%" valign="top">
      <h3>⚙️ Backend &amp; Data Persistence</h3>
      <p>
        <img src="https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI" />
        <img src="https://img.shields.io/badge/SQLAlchemy_2.0-D71F00?style=flat-square&logo=sqlalchemy&logoColor=white" alt="SQLAlchemy 2.0" />
        <img src="https://img.shields.io/badge/Pydantic_v2-E92063?style=flat-square&logo=pydantic&logoColor=white" alt="Pydantic v2" />
        <img src="https://img.shields.io/badge/PostgreSQL_16-4169E1?style=flat-square&logo=postgresql&logoColor=white" alt="PostgreSQL 16" />
        <img src="https://img.shields.io/badge/Alembic-6BA539?style=flat-square" alt="Alembic" />
      </p>
      <ul>
        <li><strong>Runtime:</strong> Async Python 3.12 managed with <code>uv</code>, strictly checked via <code>ruff</code> &amp; <code>mypy --strict</code></li>
        <li><strong>Database:</strong> PostgreSQL 16 + <code>pg_trgm</code> + <code>unaccent</code> + <code>pgvector</code> HNSW indexes &amp; UUIDv7 keys</li>
        <li><strong>Correctness:</strong> Optimistic row versioning on edits &amp; atomic SQL stock decrement</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <h3>🧠 AI &amp; Vernacular Speech Pipeline</h3>
      <p>
        <img src="https://img.shields.io/badge/Google_Gemini-4285F4?style=flat-square&logo=googlegemini&logoColor=white" alt="Gemini" />
        <img src="https://img.shields.io/badge/faster--whisper-10A37F?style=flat-square" alt="faster-whisper" />
        <img src="https://img.shields.io/badge/ONNX_Runtime-005CED?style=flat-square&logo=onnx&logoColor=white" alt="ONNX Runtime" />
        <img src="https://img.shields.io/badge/ARQ_Workers-DC382D?style=flat-square" alt="ARQ" />
      </p>
      <ul>
        <li><strong>STT:</strong> <code>faster-whisper</code> (<code>base</code> / <code>int8</code>) across English, Hindi, and Tamil with language ID</li>
        <li><strong>Resilience:</strong> Swappable <code>AIProvider</code>, retries with jitter, Redis circuit breaker, daily quotas &amp; cache</li>
        <li><strong>Safety &amp; Eval:</strong> Untrusted transcript delimiter isolation, Levenshtein edit telemetry &amp; golden CI evals</li>
      </ul>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>🎨 Frontend, SSR &amp; Offline PWA</h3>
      <p>
        <img src="https://img.shields.io/badge/Vite-646CFF?style=flat-square&logo=vite&logoColor=white" alt="Vite" />
        <img src="https://img.shields.io/badge/ES2023_Web_Components-F7DF1E?style=flat-square&logo=javascript&logoColor=black" alt="ES2023" />
        <img src="https://img.shields.io/badge/Jinja2_SSR-B41717?style=flat-square&logo=jinja&logoColor=white" alt="Jinja2" />
        <img src="https://img.shields.io/badge/CSS3_Tokens-1572B6?style=flat-square&logo=css3&logoColor=white" alt="CSS3" />
        <img src="https://img.shields.io/badge/Chart.js-FF6384?style=flat-square&logo=chartdotjs&logoColor=white" alt="Chart.js" />
      </p>
      <ul>
        <li><strong>Crawlable Buyer SSR:</strong> Jinja2 product pages with JSON-LD <code>Product</code>, OpenGraph, <code>hreflang</code> &amp; sitemaps</li>
        <li><strong>Low-Literacy Seller UX:</strong> 3-step voice/icon wizard, IndexedDB offline sync queue &amp; service worker</li>
        <li><strong>Typography &amp; Type Safety:</strong> Self-hosted Noto Sans Devanagari/Tamil, zero frameworks, JSDoc + <code>tsc --checkJs</code></li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <h3>🛒 Media, Commerce &amp; Realtime</h3>
      <p>
        <img src="https://img.shields.io/badge/MinIO_%2F_S3_%2F_R2-C72E49?style=flat-square&logo=minio&logoColor=white" alt="S3 / MinIO" />
        <img src="https://img.shields.io/badge/Pillow_WebP_%2F_AVIF-3776AB?style=flat-square" alt="Pillow" />
        <img src="https://img.shields.io/badge/Razorpay_Test_Mode-0C2451?style=flat-square&logo=razorpay&logoColor=white" alt="Razorpay" />
        <img src="https://img.shields.io/badge/Server--Sent_Events-DC382D?style=flat-square" alt="SSE" />
      </p>
      <ul>
        <li><strong>Media Pipeline:</strong> Presigned direct PUTs, magic-byte &amp; dimension checks, EXIF strip, WebP/AVIF &amp; BlurHash</li>
        <li><strong>Commerce:</strong> Redis cart, strict order state machine, 6-digit Indian PIN validation &amp; ReportLab PDF invoices</li>
        <li><strong>Realtime:</strong> Authenticated &amp; catalog SSE streams over Redis Streams with <code>Last-Event-ID</code> resume</li>
      </ul>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>🔐 Security &amp; DPDP Compliance</h3>
      <p>
        <img src="https://img.shields.io/badge/Argon2id-2F4F4F?style=flat-square" alt="Argon2id" />
        <img src="https://img.shields.io/badge/JWT_%2B_HMAC_CSRF-000000?style=flat-square&logo=jsonwebtokens&logoColor=white" alt="JWT" />
        <img src="https://img.shields.io/badge/OWASP_ASVS_L2-000000?style=flat-square&logo=owasp&logoColor=white" alt="OWASP ASVS" />
        <img src="https://img.shields.io/badge/DPDP_Act_2023-138808?style=flat-square" alt="DPDP Act 2023" />
      </p>
      <ul>
        <li><strong>Auth:</strong> Phone OTP for sellers, Email + <code>argon2id</code> for buyers, rotating hashed refresh tokens &amp; reuse detection</li>
        <li><strong>Hardening:</strong> Nonce strict CSP, SSRF DNS/IP validation, Redis rate limits &amp; lockouts, <code>eslint-plugin-no-unsanitized</code></li>
        <li><strong>Privacy:</strong> Explicit consent timestamps, full JSON export, soft-delete anonymization &amp; voice clip retention</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <h3>📦 DevOps, Testing &amp; Observability</h3>
      <p>
        <img src="https://img.shields.io/badge/Docker_Compose-2496ED?style=flat-square&logo=docker&logoColor=white" alt="Docker" />
        <img src="https://img.shields.io/badge/Caddy_Auto--TLS-1F88C0?style=flat-square&logo=caddy&logoColor=white" alt="Caddy" />
        <img src="https://img.shields.io/badge/Prometheus_%26_Grafana-E6522C?style=flat-square&logo=prometheus&logoColor=white" alt="Prometheus" />
        <img src="https://img.shields.io/badge/Playwright_%2B_Vitest_%2B_pytest-45BA4B?style=flat-square&logo=playwright&logoColor=white" alt="Testing" />
      </p>
      <ul>
        <li><strong>Deployment:</strong> Multi-stage non-root images sized to fit one 2 vCPU / 4 GB VM with Caddy auto-TLS</li>
        <li><strong>Telemetry:</strong> <code>structlog</code> JSON logs, OpenTelemetry traces, Prometheus metrics, Grafana dashboards &amp; alerts</li>
        <li><strong>CI Gates:</strong> <code>pytest</code>, <code>vitest</code>, <code>axe-core</code> WCAG 2.2 AA, Playwright E2E, k6, <code>gitleaks</code>, <code>pip-audit</code>, <code>npm audit</code> &amp; Trivy</li>
      </ul>
    </td>
  </tr>
</table>

---

## System Architecture

```mermaid
flowchart LR
    Artisan["Artisan Mobile PWA<br/>(ES2023 + IndexedDB Queue)"]
    Buyer["Buyer Browser / Search Crawlers<br/>(Jinja2 SSR + JSON-LD + OpenGraph)"]
    Caddy["Caddy Auto-TLS & Security Headers"]
    API["FastAPI (Async Python 3.12)<br/>Auth, Catalog, Cart, SSE, SSR"]
    Worker["ARQ Worker<br/>Media Variants, faster-whisper, Gemini"]
    PG[("PostgreSQL 16<br/>pg_trgm + unaccent + pgvector")]
    Redis[("Redis 7<br/>Cache, Rate Limits, Streams, Queue")]
    S3[("S3 / MinIO / R2<br/>WebP + AVIF Variants & Voice Clips")]
    Prom["Prometheus & Grafana<br/>Metrics, Traces & Alerts"]

    Artisan -->|"HTTPS + SSE"| Caddy
    Buyer -->|"SSR HTML + Checkout API"| Caddy
    Caddy --> API
    Artisan -->|"Presigned PUT (Direct Upload)"| S3
    API --> PG
    API --> Redis
    API --> S3
    Redis --> Worker
    Worker --> PG
    Worker --> S3
    Prom --> API
```

---

## Live UI Showcase

| Crawlable Buyer Marketplace (`/?lang=en`) | Artisan 3-Step Mobile Studio (`/app`) |
| :---: | :---: |
| ![SSR Marketplace Home](docs/screenshots/marketplace-ssr.png) | ![Seller Studio Mobile PWA](docs/screenshots/seller-studio.png) |

---

## Quickstart (4 Commands)

**Prerequisites:** Docker & Docker Compose v2, `make` (or invoke `docker compose` directly), `uv`, and Node.js 22.

```bash
git clone https://github.com/tarunikadamodaran/Kalasaarthi.git && cd Kalasaarthi
make up
make migrate
make test
```

| Service / Surface | Local Endpoint | Notes |
| :--- | :--- | :--- |
| **SSR Marketplace** | `http://localhost:8000/?lang=en` | Supports `en`, `hi`, `ta` with `hreflang` &amp; JSON-LD |
| **Seller Studio & Cart PWA** | `http://localhost:8000/app` | Offline-capable Web Component workspace |
| **OpenAPI / Swagger** | `http://localhost:8000/docs` | Typed request/response contracts |
| **Observability & Probes** | `http://localhost:8000/healthz` | Also `/readyz` and `/metrics` |

All configuration variables are documented in [.env.example](.env.example).

---

## Measured Performance & Quality Gates

End-to-end listing creation latency was benchmarked with [scripts/benchmark_listing.py](scripts/benchmark_listing.py) across **10 measured iterations** (2 warmup runs excluded) on the local Docker stack (PostgreSQL 16, Redis 7, MinIO S3, Uvicorn API) running the full seller flow (media presign -> direct S3 PUT -> Pillow EXIF-strip/WebP+AVIF/BlurHash confirmation -> `MockAIProvider` generation -> artisan accept -> atomic publish -> Jinja2 SSR product render):

| Benchmark / Gate | Scope | Measured Result |
| :--- | :--- | :---: |
| **E2E Listing Creation Latency (p50 / p95)** | 10 runs, local Compose + `MockAIProvider` | **440.45 ms** / **478.36 ms** (`min 423.11 ms`) |
| **Media Upload & Variant Pipeline (p50)** | Presign + PUT + EXIF strip + WebP/AVIF + BlurHash | **258.96 ms** |
| **Accept, Publish & SSR Render (p50)** | DB commit + search cache invalidation + Jinja2 render | **106.28 ms** |
| **AI Golden Evaluation (`eval/run_eval.py`)** | 6 multilingual & prompt-injection cases (`mock`) | **1.00** schema / lang / grounding / safety |
| **Backend Test Suite & Coverage (`pytest`)** | 34 integration/unit tests (Postgres + Redis + MinIO) | **34/34 passed** · **88.31%** coverage |
| **Frontend Suite & Bundle (`vitest` + `vite`)** | 16 unit + `axe-core` WCAG 2.2 AA tests | **16/16 passed** · **61.90 kB** gzipped JS |
| **End-to-End Browser Flow (`playwright`)** | Live Chromium: OTP -> upload -> AI -> publish -> cart PIN | **1/1 passed** (0 page errors) |
| **Dependency Vulnerability Audits** | `pip-audit` + `npm audit --audit-level=high` | **0 known vulnerabilities** |

> [!NOTE]
> Production deployments with `AI_PROVIDER=gemini` (`gemini-2.5-flash`) and `faster-whisper` (`base`, `int8` CPU) add external LLM API RTT and speech transcription duration; asynchronous AI job SLOs and alerts are tracked in [docs/SLOs.md](docs/SLOs.md) and [infra/prometheus/alerts.yml](infra/prometheus/alerts.yml).

---

## Repository Structure & Documentation

```text
backend/     FastAPI async API, SQLAlchemy 2.0 + Alembic migrations, ARQ workers, pytest suite
frontend/    Vite Vanilla ES2023 Web Components, CSS3 design tokens, i18n catalogs, Vitest & Playwright
infra/       Docker Compose (dev & prod with Caddy), Prometheus alerts, Grafana dashboards, k6 scripts
prompts/     Versioned prompt templates with prompt-injection delimiter contracts
eval/        Multilingual golden dataset & automated quality/safety evaluation harness
scripts/     Postgres backup/restore, end-to-end benchmark, isolated Firebase migration CLI
docs/        Audit, Architecture, Migration Blueprint, Model Card, ADRs, SLOs, Runbook & Screenshots
```

- **Architecture & Decisions:** [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · [docs/AUDIT.md](docs/AUDIT.md) · [docs/adr/](docs/adr/)
- **AI Governance & Migration:** [docs/MODEL_CARD.md](docs/MODEL_CARD.md) · [docs/MIGRATION_BLUEPRINT.md](docs/MIGRATION_BLUEPRINT.md) · [scripts/migrate_firebase.py](scripts/migrate_firebase.py)
- **Operations & Contributing:** [docs/RUNBOOK.md](docs/RUNBOOK.md) · [docs/SLOs.md](docs/SLOs.md) · [CONTRIBUTING.md](CONTRIBUTING.md)
- **Security & Releases:** [SECURITY.md](SECURITY.md) · [SECURITY_NOTES.md](SECURITY_NOTES.md) · [CHANGELOG.md](CHANGELOG.md)

---

## License

Copyright (C) KalaSaarthi Contributors. Licensed under **GNU General Public License v3.0 only** ([LICENSE.txt](LICENSE.txt)).
