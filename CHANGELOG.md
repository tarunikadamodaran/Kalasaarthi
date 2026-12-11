# Changelog

All notable changes to KalaSaarthi will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-12-11

### Added
- **Phase 0 (Audit & Architecture):** Complete repository audit ([docs/AUDIT.md](docs/AUDIT.md)), architecture blueprint ([docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)), Firebase migration plan ([docs/MIGRATION_BLUEPRINT.md](docs/MIGRATION_BLUEPRINT.md)), security audit ([SECURITY_NOTES.md](SECURITY_NOTES.md)), and ADRs `0001`–`0008`.
- **Phase 1 (Foundations):** FastAPI async core, SQLAlchemy 2.0 + UUIDv7 models, Alembic initial migration, Docker Compose dev/prod stacks (`2 vCPU / 4 GB`), CI workflow, Makefile, `.env.example`.
- **Phase 2 (Auth, Users, DPDP):** Short-lived JWTs + SHA-256 rotating refresh tokens with reuse detection, CSRF double-submit cookies, `argon2id` + Firebase modified-scrypt verifier upgrade on login, phone OTP via `SMSProvider`, Redis rate limits & lockouts, RBAC (`seller`/`buyer`/`admin`), and DPDP export/delete endpoints.
- **Phase 3 (Media & Listings):** S3/MinIO presigned direct uploads, magic-byte + pixel dimension verification, Pillow EXIF stripping, responsive WebP/AVIF variants + BlurHash, voice clip retention cleanup cron, optimistic-locked multilingual listings, and atomic SQL stock decrement.
- **Phase 4 (AI Pipeline):** Async ARQ + `faster-whisper` (`en`/`hi`/`ta`) + swappable `AIProvider` (Gemini adapter with retries, jitter, circuit breaker, quotas, content cache), prompt-injection delimiter isolation, `rapidfuzz` edit-distance telemetry, SSE progress streaming, and CI/nightly `eval/run_eval.py` harness.
- **Phase 5 (Realtime & Search):** Authenticated & catalog Redis Stream/PubSub SSE endpoints with `Last-Event-ID` resume, plus PostgreSQL FTS + `pg_trgm` + `unaccent` + `pgvector` HNSW hybrid search with keyset pagination, facets, and ONNX/deterministic embeddings.
- **Phase 6 (Frontend Rebuild):** Crawl-ready Jinja2 SSR marketplace/product pages (JSON-LD `Product`, OpenGraph, `hreflang`, `sitemap.xml`, `robots.txt`), Vite Vanilla ES2023 + JSDoc Web Components, `en`/`hi`/`ta` i18n, self-hosted Noto Sans Tamil/Devanagari fonts, tree-shaken Chart.js analytics, PWA offline IndexedDB draft queue, WCAG 2.2 AA `axe-core` tests.
- **Phase 7 (Commerce & Payments):** Redis shopping cart, atomic checkout, strict order state machine, Indian 6-digit PIN validation & zone estimation, Razorpay test-mode signature & idempotent webhooks, ReportLab PDF invoices.
- **Phase 8 (Security, Observability & E2E):** SSRF outbound guard, HSTS & security headers, ARQ queue-depth metrics, Prometheus alert rules, Grafana provisioning & dashboard, k6 SLO script & `docs/SLOs.md`, Postgres backup/restore scripts & `docs/RUNBOOK.md`, and Playwright E2E suite.
- **Phase 9 (Migration, Benchmarks & Docs):** Isolated one-off `scripts/migrate_firebase.py` + migration integration tests, `scripts/benchmark_listing.py` with measured p50/p95 latencies, rewritten `README.md` with Mermaid architecture & screenshots, `CONTRIBUTING.md`, `SECURITY.md`, and `docs/MODEL_CARD.md`.
