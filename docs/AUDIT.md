# KalaSaarthi Repository Audit (Phase 0)

**Audit Date:** 2026-12-11  
**Repository:** `https://github.com/tarunikadamodaran/Kalasaarthi.git`  
**Audited Commit:** `706013231957808325370b52cdba33ce1d719373` (`main`, `origin/main`)  
**Previous Commit:** `fc2ee4298150fc075b43427153b4e6a65625d2e1` (`Initial commit`)

---

## 1. Executive Summary

An exhaustive inspection of the repository working tree, `/code`, `/img`, and full git history (`fc2ee42`, `7060132`) reveals that **the prototype application source code referenced in `README.md` was never committed to this repository**.

Specifically:
- `/code` contains only a 10-line placeholder HTML document (`code/index.html`) titled `"My Project"`.
- `/img` contains only a 1-line placeholder text file (`img/images.txt`) containing `"List of  images"`.
- `README.md` describes an AI-powered artisan marketplace using Google Gemini API, Firebase Auth, Firestore, Tailwind CSS, and Chart.js, and embeds external `github.com/user-attachments/assets/...` screenshot URLs, along with an unmeasured `< 1 Minute` listing creation claim.
- No Firebase configuration (`firebase.json`, `.firebaserc`, `firestore.rules`, `firestore.indexes.json`, `storage.rules`), no JavaScript, no Python, no Gemini prompts, no i18n catalogs, and no audio/voice capture code exist anywhere in the repository or its git history.

Accordingly, upgrading KalaSaarthi to production requires building the full target architecture from a clean foundation while preserving all user-facing capabilities documented in `README.md` and ensuring full compatibility for any external Firebase dataset via `scripts/migrate_firebase.py`.

---

## 2. File Inventory

| Path | Size (bytes) | Lines | Status / Contents |
| :--- | ---: | ---: | :--- |
| `LICENSE.txt` | 35,823 | 674 | GNU General Public License v3.0 (GPL-3.0) |
| `README.md` | 4,250 | 69 | Project overview, features, requirements, external GitHub asset URLs for architecture diagram & screenshots, unmeasured `< 1 Minute` claim, references |
| `code/index.html` | 131 | 10 | Stub HTML page (`<title>My Project</title>`, `<h1> My Project </h1>`) |
| `img/images.txt` | 17 | 1 | Stub text file (`List of  images`) |

### Git History Inventory

| Commit | Author | Date | Summary & Diff |
| :--- | :--- | :--- | :--- |
| `fc2ee42` | `GughanS <150009432+GughanS@users.noreply.github.com>` | 2025-11-27 | `Initial commit`: Added `LICENSE.txt`, `code/index.html`, `img/images.txt`, and a boilerplate `README.md` (referencing an unrelated Hostel Booking Chatbot / Hand Gesture Recognition template). |
| `7060132` | `GughanS <150009432+GughanS@users.noreply.github.com>` | 2025-12-27 | `README FINAL`: Replaced `README.md` with the KalaSaarthi project description and external screenshot links. |

---

## 3. Firebase Touchpoints Audit

### 3.1 Observed in `/code` and Repo Root
- **Firebase SDK imports / CDN tags:** None found (`0` occurrences in `/code` or anywhere in the repository).
- **Firebase config files (`firebase.json`, `.firebaserc`):** Not present in repository.
- **Auth flows:** None implemented in `/code`. `README.md` states: *"Backend as a Service: Firebase project setup (Authentication and Firestore) is essential for data management"* and *"Zero-Code Onboarding: A specific scope of simplified UI to ensure usability for non-tech-savvy users."*
- **Firestore collections & document shapes:** None implemented in `/code`. `README.md` states: *"Real-time Synchronization: Built on Firestore for instant inventory updates across all users."*
- **Firebase Storage paths:** None implemented in `/code`. `README.md` states artisans *"upload a photo and speak a story in their native language"*, implying photo/media upload handling in the intended prototype.
- **Security rules (`firestore.rules`, `storage.rules`, `firestore.indexes.json`):** None present in repository.

### 3.2 Implications for Replacement & Migration
Because no concrete Firestore schema or Storage bucket path structure exists in `/code`, our migration blueprint (`docs/MIGRATION_BLUEPRINT.md`) and Phase 9 migration tool (`scripts/migrate_firebase.py`) will:
1. Define canonical PostgreSQL tables (`users`, `seller_profiles`, `listings`, `listing_media`, `categories`, `orders`, `order_items`, `payments`, `ai_generations`, `audit_log`) and MinIO/S3 object key conventions.
2. Support configurable collection/field mapping in `scripts/migrate_firebase.py` (including Firebase Auth `scrypt` password hashes exported via `firebase auth:export` or Admin SDK) so any external Firebase project associated with the prototype can be migrated cleanly.

---

## 4. Gemini Prompts and Response Parsing Audit

### 4.1 Observed in `/code`
- **Prompt templates:** None present in `/code`.
- **API client / response parsing:** None present in `/code`.
- **Documented intent (`README.md`):**
  - *"Generative AI: Google Gemini API key is necessary for the content generation module."*
  - *"Generative AI Integration: Implements Google Gemini API for automated content generation (titles, descriptions, tags)."*
  - *"upload a photo and speak a story in their native language, which the AI then converts into a professional, SEO-optimized product listing."*

### 4.2 Architectural Risks in Documented Prototype Design
1. **Browser-side API key exposure:** `README.md` specifies a client-only environment (*"Node.js environment or a simple local server for hosting the web app"*, *"Tailwind CSS"*, *"Chart.js"*, *"Firebase project setup"*), which in typical hackathon prototypes places the Gemini API key directly in client-side JS. This is a critical vulnerability (key theft, quota exhaustion, billing abuse).
2. **Unvalidated LLM output:** Without backend Pydantic schema validation, prompt versioning, and prompt-injection delimiters, malformed JSON or injected voice transcripts can corrupt listings or break UI rendering.

---

## 5. i18n and Voice Input Audit

### 5.1 Observed in `/code`
- **i18n catalogs / translation logic:** None present in `/code`.
- **Voice input / speech-to-text:** None present in `/code`.
- **Documented intent (`README.md`):**
  - *"Multilingual Support: Full support for English, Hindi, and Tamil input and output."*
  - *"speak a story in their native language"*

### 5.2 Target Production Remediation
- Prototype browser-only Web Speech API implementations suffer from poor Tamil/Hindi dialect accuracy, inconsistent browser support on low-end Android devices, and lack of offline tolerance.
- Production will capture `audio/webm;codecs=opus` on the client (with IndexedDB offline queuing for weak connectivity), upload to S3/MinIO, transcribe via server-side `faster-whisper` (`en`/`hi`/`ta` with language ID), generate structured listings via `AIProvider` (Gemini default), and localize UI via JSON catalogs (`en`, `hi`, `ta`) + self-hosted subsetted Noto Sans Tamil & Devanagari fonts.

---

## 6. Bugs, Security Holes, and Missing Features

### 6.1 Critical Findings
| ID | Category | Finding | Severity |
| :--- | :--- | :--- | :--- |
| `AUD-01` | Missing Codebase | `/code/index.html` is a 10-line `"My Project"` stub; entire frontend, backend, AI, auth, and database implementations are missing from the repo. | Critical |
| `AUD-02` | Missing Assets | `/img/images.txt` is a 1-line placeholder; `README.md` relies on external `github.com/user-attachments/assets/...` URLs rather than versioned local assets. | Medium |
| `AUD-03` | Security / Architecture | `README.md` describes a serverless/client-side Firebase + Gemini architecture, which lacks server-side auth enforcement, rate limiting, CSRF protection, and hides no Gemini API key from the browser. | Critical |
| `AUD-04` | Unverified Performance Claim | `README.md` claims `"Listing Creation Time: < 1 Minute"` without benchmark methodology, instrumentation, or measured p50/p95 data. | Medium |
| `AUD-05` | Supply Chain / CDN Risk | `README.md` references unpinned client-side Tailwind CSS and Chart.js; no lockfile, SRI, CSP, or build pipeline exists. | High |
| `AUD-06` | Missing Core Features | No auth (OTP for artisans, email/password for buyers), no RBAC, no media EXIF stripping/variant generation, no atomic inventory management, no SEO SSR pages (`JSON-LD`, `hreflang`, `sitemap.xml`), no search, no commerce/payments, no DPDP Act 2023 compliance endpoints, no observability, no tests, no CI/CD. | Critical |
| `AUD-07` | Git History Hygiene | Initial commit `fc2ee42` contains an unrelated project template `README.md` (Hostel Booking / Sign Language Detection). No secrets were committed in either commit. | Low |

### 6.2 Secret Scan Result
Full git diff inspection of commits `fc2ee42` and `7060132` found **zero** committed API keys, service account JSONs, tokens, or passwords. Recorded in [SECURITY_NOTES.md](file:///C:/Users/gugha/OneDrive/Desktop/Kalasaarthi/SECURITY_NOTES.md).
