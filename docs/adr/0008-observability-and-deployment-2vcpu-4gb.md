# ADR-0008: Observability and Single-VM Containerized Deployment

- **Status:** Accepted
- **Date:** 2026-12-11

## Context
The entire production stack must run reliably on a single 2 vCPU / 4 GB RAM VM with full observability (structured logs, RED + business metrics, tracing, dashboards, alerting, automated backups).

## Decision
- **Reverse Proxy:** Caddy 2 (`docker-compose.prod.yml`) for automatic HTTPS/TLS, compression, and security headers.
- **Logging & Tracing:** `structlog` JSON logs with bound `request_id` / `trace_id`, plus OpenTelemetry instrumentation (OTLP exporter configurable, disabled/noop when no collector is configured to conserve RAM on small VMs).
- **Metrics & Alerting:** Prometheus scraping FastAPI `/metrics` (RED + AI/STT/queue business metrics) and Grafana provisioned via `infra/` dashboards and alert rules as code.
- **Backups:** Automated `pg_dump` cron/script in `scripts/` with gzip compression, retention rotation, and an automated restore verification test script.

## Consequences
- Production stack is reproducible via `docker compose -f infra/docker-compose.prod.yml up -d` and local dev via `make up`.
- Operators get immediate visibility into AI latency, failure rates, and VM resource headroom.
