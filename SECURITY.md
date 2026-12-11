# Security Policy

## Reporting a Vulnerability

Please **do not** open public GitHub issues for security vulnerabilities. Report sensitive security findings privately to the repository maintainers with:

- Affected component, endpoint, or file path
- Steps to reproduce or proof-of-concept request
- Potential impact (data exposure, authentication bypass, injection, SSRF, etc.)

We aim to acknowledge reports within 48 hours and publish remediation details alongside a release advisory once a fix is verified.

## Security Architecture Summary (OWASP ASVS L2 Alignment)

- **Authentication & Session Management**: Short-lived HMAC/JWT access tokens + SHA-256 hashed rotating refresh tokens with family reuse detection stored in `httpOnly`, `SameSite=Lax`, `Secure` (prod) cookies with double-submit HMAC CSRF protection (`ks_csrf` / `X-CSRF-Token`).
- **Password & Legacy Migration Safety**: New accounts hash passwords with `argon2id`; migrated Firebase modified `scrypt` hashes are verified once on login and transparently upgraded to `argon2id`.
- **Abuse Controls**: Per-IP and per-account Redis rate limiting and temporary lockouts on authentication/OTP endpoints.
- **Upload & Media Hardening**: Presigned S3 uploads verified server-side by magic bytes, pixel dimensions (`200x200`–`8000x8000`), full Pillow re-encoding to strip EXIF metadata, and strict MIME allowlists.
- **SSRF & Transport Hardening**: Outbound fetches (e.g., migration imports) validate DNS resolution against private/loopback/link-local IP ranges via `app.core.net.validate_outbound_url` with redirects disabled. Nonce-based strict CSP, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`, `Permissions-Policy`, and HSTS in production.
- **Automated Scanning in CI**: `gitleaks`, `pip-audit`, `npm audit`, and `Trivy` (`CRITICAL`/`HIGH`) container image scans gate release builds.

For repository git history secret-audit records, see [SECURITY_NOTES.md](SECURITY_NOTES.md).

## DPDP Act 2023 Data Rights

Users can inspect consent timestamps, export personal data via `GET /api/v1/users/me/export`, or erase and anonymize their account via `DELETE /api/v1/users/me`. Voice clips follow an automated retention lifecycle controlled by `VOICE_CLIP_RETENTION_DAYS`.
