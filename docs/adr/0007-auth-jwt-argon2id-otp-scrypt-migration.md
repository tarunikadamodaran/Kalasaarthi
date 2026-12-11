# ADR-0007: Authentication — JWT + Rotating Refresh Cookies, Argon2id, OTP, and Legacy Firebase Scrypt Upgrade

- **Status:** Accepted
- **Date:** 2026-12-11

## Context
Sellers are traditional artisans who benefit from passwordless phone OTP login, while buyers use email + password (and migrated Firebase users may carry Firebase-modified scrypt password hashes). Sessions must satisfy OWASP ASVS L2.

## Decision
- **Tokens:** 15-minute signed JWT access tokens + 30-day opaque rotating refresh tokens stored as SHA-256 hashes in PostgreSQL (`refresh_tokens`) with token-family tracking. Reuse of a revoked refresh token immediately revokes the entire token family.
- **Transport & CSRF:** Tokens delivered in `httpOnly; Secure; SameSite=Lax` cookies (with `Secure` configurable to `false` only for plain-HTTP local dev via explicit setting) alongside a readable CSRF cookie + `X-CSRF-Token` header requirement on all unsafe HTTP methods (`POST`, `PUT`, `PATCH`, `DELETE`).
- **Passwords:** `argon2id` via `argon2-cffi` for all new passwords. Legacy migrated Firebase users store `legacy_password_hash` + `legacy_password_salt`; on first valid login verified against Firebase's modified scrypt algorithm, the password is immediately rehashed to `argon2id` and legacy fields cleared.
- **OTP:** 6-digit OTP via `SMSProvider` interface (`ConsoleSMSProvider` in dev), hashed in Redis with 5-minute TTL, max 5 attempts, per-IP/per-phone sliding-window rate limits, and temporary lockout.

## Consequences
- Eliminates token theft via XSS (`localStorage` never holds JWTs/refresh tokens).
- Seamless password migration for any imported Firebase users without forced password resets.
