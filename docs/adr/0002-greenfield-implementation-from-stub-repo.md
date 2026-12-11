# ADR-0002: Greenfield Implementation From Stub Repository

- **Status:** Accepted
- **Date:** 2026-12-11

## Context
Phase 0 Audit (`docs/AUDIT.md`) inspected every file in `/code`, `/img`, and git history (`fc2ee42`, `7060132`). `/code/index.html` contains only a 10-line `"My Project"` placeholder and `/img/images.txt` contains `"List of  images"`. No Firebase config, Firestore rules, Gemini prompts, or JS source code exist in the repository; only `README.md` describes the intended prototype capabilities and links to external screenshots.

## Decision
1. Implement the full production target architecture cleanly from scratch rather than attempting to patch non-existent `/code` files.
2. Preserve 100% of the user-facing capabilities documented in `README.md` (artisan photo + voice story in `en`/`hi`/`ta` -> AI SEO listing, dual seller/buyer experience, real-time inventory updates, seller analytics charts).
3. Replace the unverified `"Listing Creation Time: < 1 Minute"` claim in `README.md` with measured p50/p95 benchmarks once the AI pipeline is implemented and benchmarked (Phase 4/9).
4. Still build `scripts/migrate_firebase.py` (Phase 9) with configurable collection mappings and Firebase scrypt verification so any external Firebase export from the prototype team can be ingested cleanly.

## Consequences
- No legacy Firebase SDK/rules files need deletion, as none exist in git.
- `README.md` external `user-attachments` screenshot URLs will be replaced with real local screenshots of the implemented production application in Phase 9.
