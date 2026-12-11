# Contributing to KalaSaarthi

Thank you for contributing to KalaSaarthi! All contributions are licensed under **GPL-3.0-only** ([LICENSE.txt](LICENSE.txt)).

## Prerequisites

- **Python 3.12+** with [`uv`](https://docs.astral.sh/uv/)
- **Node.js 22+** with `npm`
- **Docker & Docker Compose v2** (PostgreSQL 16 + pgvector, Redis 7, MinIO)
- `pre-commit` recommended (`pre-commit install`)

## Development Workflow

1. Branch off `main` using descriptive branch names (e.g. `feat/search-synonyms`).
2. Follow [Conventional Commits](https://www.conventionalcommits.org/) (`feat:`, `fix:`, `docs:`, `test:`, `chore:`).
3. Ensure all local quality gates pass before opening a pull request:

```bash
# Backend checks (from backend/)
uv run ruff check .
uv run ruff format --check .
uv run mypy --strict app tests
uv run pytest                     # Enforces >= 85% coverage gate
uv run python ../eval/run_eval.py --provider mock

# Frontend checks (from frontend/)
npm run lint                      # Includes eslint-plugin-no-unsanitized
npm run format:check
npm run typecheck                 # tsc --checkJs + JSDoc validation
npm test                          # Vitest + >= 80% statement/branch/func/line gate
npm run build                     # Verifies < 150 KB gzipped JS budget
```

## Coding Standards

- **Backend (`backend/`)**: Async FastAPI, Pydantic v2, SQLAlchemy 2.0, strict type annotations (`mypy --strict`), zero hardcoded secrets or unvalidated outbound URLs (`app.core.net.safe_fetch_bytes`).
- **Frontend (`frontend/`)**: Vanilla ES2023 modules with JSDoc typing; no TypeScript syntax, React, Vue, or Tailwind CDN; never assign untrusted data to `innerHTML` (use `textContent` and DOM element builders).
- **Prompts (`prompts/`)**: Version prompt templates cleanly and keep golden evaluation cases passing in `eval/`.
