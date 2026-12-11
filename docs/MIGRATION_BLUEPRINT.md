# Firebase-to-Production Migration Blueprint

This document maps every Firebase capability referenced in `README.md` (and standard Firebase prototype equivalents) to its production replacement in KalaSaarthi.

> **Audit Note:** As documented in [AUDIT.md](file:///C:/Users/gugha/OneDrive/Desktop/Kalasaarthi/docs/AUDIT.md), no Firebase files (`firebase.json`, `.firebaserc`, `firestore.rules`, `storage.rules`, or SDK imports) exist in `/code` at commit `7060132`. No Firebase code needs to be deleted, and any external Firebase project data can be imported via `scripts/migrate_firebase.py` (Phase 9).

## Capability Mapping Matrix

| Firebase Capability | Prototype Role (per README / BaaS pattern) | Production Replacement | Implementation Details |
| :--- | :--- | :--- | :--- |
| **Firebase Auth (Phone OTP)** | Artisan passwordless / low-friction onboarding | Custom Auth service (`backend/app/modules/auth`) + `SMSProvider` interface | 6-digit OTP stored hashed in Redis with TTL, attempt limits, lockout, and per-IP/per-phone rate limiting. `ConsoleSMSProvider` in dev; pluggable SMS provider in prod. |
| **Firebase Auth (Email + Password)** | Buyer login & registration | Custom Auth service + `argon2id` | `argon2-cffi` (`argon2id`) password hashing. Migrated Firebase users with `scrypt` hashes are verified once via Firebase-compatible scrypt verifier on first login and transparently upgraded to `argon2id`. |
| **Firebase ID Tokens / Session** | Client-held auth state | Short-lived JWT Access Token + Rotating Refresh Token | JWT (HS256/EdDSA, 15 min TTL) + opaque rotating refresh tokens stored SHA-256 hashed in PostgreSQL (`refresh_tokens`) with reuse-detection family revocation, `httpOnly; Secure; SameSite=Lax` cookies, and double-submit/header CSRF protection. |
| **Firebase Custom Claims** | Role checks | PostgreSQL `users.role` RBAC (`seller`, `buyer`, `admin`) | Checked via FastAPI dependencies (`require_role(...)`) and recorded in `audit_log`. |
| **Cloud Firestore (Products / Listings)** | Document store for catalog items & multilingual text | PostgreSQL 16 (`listings`, `categories`, `seller_profiles`) | Normalized relational tables with UUIDv7 PKs, explicit `title_en/hi/ta`, `description_en/hi/ta`, `seo_meta` JSONB, `status` (`draft`/`published`/`archived`), `version` optimistic lock, soft delete (`deleted_at`), and atomic SQL `UPDATE listings SET stock_qty = stock_qty - :qty WHERE id = :id AND stock_qty >= :qty`. |
| **Cloud Firestore (Orders & Carts)** | Order tracking documents | PostgreSQL 16 (`orders`, `order_items`, `payments`) | ACID transactions, strict order state machine, idempotent Razorpay webhooks, and atomic stock decrement. |
| **Cloud Firestore (`onSnapshot` listeners)** | Real-time inventory/order sync to UI | Server-Sent Events (SSE) backed by Redis 7 Pub/Sub (`realtime` module) | Authenticated `GET /api/v1/realtime/events` (and public catalog inventory SSE channel) with 15s heartbeats and `Last-Event-ID` event replay buffer in Redis streams/sorted sets. |
| **Firestore Security Rules** | Declarative client access control | FastAPI route dependencies + SQL ownership filters + OWASP ASVS L2 middleware | Strict server-side authorization (`seller_id == current_user.id` or `admin`), rate limiting, and audit logging. |
| **Firebase Storage** | Raw image & audio uploads | S3-compatible object storage (MinIO in dev, Cloudflare R2 / AWS S3 in prod) | Presigned PUT uploads directly from browser -> backend post-upload verification (magic bytes, size, dimensions, EXIF strip) -> responsive WebP/AVIF variants + blurhash via ARQ worker; voice clips stored as `audio/webm;codecs=opus` with lifecycle retention. |
| **Firebase Hosting** | Static SPA serving | Caddy (prod auto-TLS reverse proxy) + FastAPI Jinja2 SSR + Vite-built static assets | Buyer product pages (`/products/{slug}`) are SSR via Jinja2 for crawlable SEO (`JSON-LD`, `OpenGraph`, `hreflang`, `sitemap.xml`, `robots.txt`); Seller Studio & interactive flows use Vite-bundled ES2023 Web Components + PWA Service Worker. |
| **Client-side Gemini SDK** | Direct browser calls to Gemini | Backend AI Pipeline (`ai` module + ARQ worker) | Audio -> `faster-whisper` (`en`/`hi`/`ta`) -> `AIProvider` (Gemini adapter default) -> Pydantic JSON validation -> SSE progress stream -> artisan review/edit before publish (`ai_generations` logs edit distance). |

## Data Migration Strategy (`scripts/migrate_firebase.py`)

In Phase 9, `scripts/migrate_firebase.py` will be the **sole file** permitted to import `firebase-admin` (installed only as an optional `migration` dependency group, never in runtime containers):
1. Reads Firebase Auth users (from Firebase Admin SDK or `firebase auth:export --format=json`) including `localId`, `email`, `phoneNumber`, `passwordHash` (base64 scrypt), `salt`, and `customClaims`, plus the project's Firebase scrypt parameters (`signer_key`, `salt_separator`, `rounds`, `mem_cost`).
2. Maps UIDs deterministically to UUIDv7 (storing legacy `firebase_uid` for idempotent re-runs), preserves `scrypt` parameters in `users.legacy_password_hash` for transparent first-login verification and upgrade to `argon2id`.
3. Reads Firestore collections (`users`, `sellers`, `listings`/`products`, `categories`, `orders`) via configurable collection-name flags, transforms timestamps/references, downloads any Storage URLs (with SSRF-safe validation) into MinIO/S3, and inserts idempotently into PostgreSQL inside transactions.
4. Tested in CI/pytest against mocked/fixture Firebase export payloads to guarantee idempotency and zero data loss.
