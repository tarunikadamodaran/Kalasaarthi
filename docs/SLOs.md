# Service Level Objectives (SLOs)

| Service / Endpoint | SLI | Target SLO | Measurement |
| :--- | :--- | :--- | :--- |
| API Availability (`/healthz`, `/readyz`) | Non-5xx HTTP ratio | **99.9%** monthly | `kalasaarthi_http_requests_total` |
| Buyer SSR Pages (`/`, `/products/{slug}`) | p95 response latency | **< 400 ms** (server), **LCP < 2.5s** (4G Android) | Prometheus + k6 + Lighthouse |
| Hybrid Search (`/api/v1/search`) | p95 query latency | **< 350 ms** | Prometheus + k6 (`infra/k6/load_test.js`) |
| Error Budget | HTTP 5xx rate | **< 1.0%** under 25 VUs | k6 threshold + Prometheus alert `HighHttpErrorRate` |
| AI Listing Pipeline | Job completion rate | **>= 95%** | `kalasaarthi_ai_generations_total` |
