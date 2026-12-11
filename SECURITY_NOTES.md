# Security Notes

## Git History Secret Scan

- **Date:** 2026-12-11
- **Scope:** Full git history (`fc2ee42` through `7060132`, all branches and commits in `https://github.com/tarunikadamodaran/Kalasaarthi.git`).
- **Method:** Manual inspection of `git log -p --all` across all tracked files (`LICENSE.txt`, `README.md`, `code/index.html`, `img/images.txt`).
- **Result:** **No Gemini API keys, Firebase credentials, service account files, or private secrets were ever committed to git history.**
- **Automated Gate:** `gitleaks` will be configured in `.pre-commit-config.yaml` and GitHub Actions CI (Phase 1) to continuously block any future secret commits.

## Operational Security Advisories

1. **External Prototype Keys (Out-of-Band):** While no keys exist in git history, `README.md` indicates a prototype previously ran with Firebase and a Google Gemini API key (and external screenshots were uploaded to GitHub). If any Gemini API key or Firebase web config/service account key was ever placed into an uncommitted local build or client-side bundle for those screenshots, treat the Gemini API key as exposed and **rotate it immediately** in Google AI Studio / Google Cloud Console before production cutover.
2. **Never Expose AI Keys to the Browser:** All LLM and STT calls are strictly server-side behind authenticated FastAPI endpoints and ARQ background workers.
3. **Credential Hygiene:** Never paste passwords, tokens, or `.env` values into chat, issues, commits, or PR descriptions. Any GitHub or cloud account password shared during development should be rotated after setup.
