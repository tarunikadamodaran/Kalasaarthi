# ADR-0003: Replace Firebase Stack With PostgreSQL 16, Redis 7, and S3-Compatible Storage

- **Status:** Accepted
- **Date:** 2026-12-11

## Context
`README.md` specifies Firebase Auth, Cloud Firestore, and implicit media storage for the prototype. Production requirements prohibit Firebase everywhere except a one-off migration script and require ACID inventory guarantees, rich multilingual search, server-rendered SEO pages, and single-VM deployability (2 vCPU / 4 GB RAM).

## Decision
- **Primary Database:** PostgreSQL 16 (`pg_trgm`, `unaccent`, and `pgvector` in the search phase) with UUIDv7 primary keys, optimistic locking (`listings.version`), soft deletes, and atomic SQL stock decrements.
- **Cache, Rate Limiting, Pub/Sub & Queue:** Redis 7 (with separate logical DBs or key prefixes and persistence tuned so cache eviction never drops ARQ job payloads).
- **Object Storage:** MinIO in local development and Cloudflare R2 / AWS S3 in production via standard `boto3` / `aioboto3` S3 APIs with presigned direct PUT uploads.

## Consequences
- Zero vendor lock-in to Firebase/GCP BaaS.
- Inventory overselling is prevented at the database transaction level.
- Single-VM memory footprint stays within ~3.5 GB by tuning Postgres/Redis/MinIO limits in Compose.
