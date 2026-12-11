# ADR-0004: Backend Stack — FastAPI, SQLAlchemy 2.0 Async, Alembic, and ARQ

- **Status:** Accepted
- **Date:** 2026-12-11

## Context
The backend must support async HTTP APIs, SSE streaming, Jinja2 SSR for buyer SEO pages, strict typing (`mypy --strict`), and background ML/media jobs on a resource-constrained VM.

## Decision
- Use **Python 3.12** managed with **`uv`** and `pyproject.toml`.
- Web framework: **FastAPI** (async) + **Pydantic v2** + **Jinja2** templates for SSR product pages.
- ORM & migrations: **SQLAlchemy 2.0** (`asyncio` + `asyncpg`) + **Alembic**.
- Background jobs: **ARQ** (async Redis queue), avoiding Celery's heavier broker/worker memory overhead.
- Quality gates: `ruff` (lint + format), `mypy --strict`, `pytest` + `httpx` + `factory_boy` with >= 85% coverage gate.

## Consequences
- Single async Python runtime and shared Pydantic/SQLAlchemy models across API and ARQ workers.
- Low memory overhead compared to Celery + prefork workers.
