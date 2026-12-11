SHELL := /bin/bash
COMPOSE := docker compose -f infra/docker-compose.yml

.PHONY: help up down logs ps migrate test test-backend test-frontend lint typecheck fmt clean

help:
	@echo "KalaSaarthi Development Targets:"
	@echo "  make up            Start full local stack (Postgres, Redis, MinIO, API, Worker)"
	@echo "  make down          Stop local stack"
	@echo "  make logs          Tail container logs"
	@echo "  make migrate       Run Alembic database migrations"
	@echo "  make test          Run backend + frontend tests"
	@echo "  make lint          Run ruff, eslint, and prettier checks"
	@echo "  make typecheck     Run mypy --strict and tsc --checkJs"
	@echo "  make fmt           Format backend and frontend code"
	@echo "  make clean         Remove build/cache artifacts and compose volumes"

up:
	@[ -f .env ] || cp .env.example .env
	$(COMPOSE) up --build -d

down:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs -f

ps:
	$(COMPOSE) ps

migrate:
	cd backend && uv run alembic upgrade head

test: test-backend test-frontend

test-backend:
	cd backend && uv run pytest

test-frontend:
	cd frontend && npm test

lint:
	cd backend && uv run ruff check .
	cd frontend && npm run lint

typecheck:
	cd backend && uv run mypy --strict app tests
	cd frontend && npm run typecheck

fmt:
	cd backend && uv run ruff format .
	cd frontend && npm run format

clean:
	$(COMPOSE) down -v
	rm -rf backend/.pytest_cache backend/.mypy_cache backend/.ruff_cache frontend/dist
