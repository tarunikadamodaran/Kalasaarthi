# KalaSaarthi Production Operations Runbook

## 1. Deployment (Single 2 vCPU / 4 GB VM)

1. Copy `.env.example` to `.env` and set strong random `JWT_SECRET_KEY`, `CSRF_SECRET_KEY`, `POSTGRES_PASSWORD`, `GEMINI_API_KEY`, `RAZORPAY_*`, and `DOMAIN`.
2. Start production stack:
   ```bash
   docker compose -f infra/docker-compose.prod.yml up -d --build
   ```
3. Run database migrations:
   ```bash
   docker compose -f infra/docker-compose.prod.yml exec api alembic upgrade head
   ```
4. Verify health:
   - `https://$DOMAIN/healthz` -> `{"status":"ok"}`
   - `https://$DOMAIN/readyz` -> `{"status":"ok","checks":{"postgres":"ok","redis":"ok"}}`

## 2. Automated Backups & Restore Verification

- Daily cron (recommended `02:30 UTC`):
  ```bash
  BACKUP_DIR=/var/backups/kalasaarthi COMPOSE_FILE=infra/docker-compose.prod.yml ./scripts/backup_postgres.sh
  ```
- Restore into a scratch verification database (`kalasaarthi_restore_check`) before cutover:
  ```bash
  docker compose -f infra/docker-compose.prod.yml exec -T postgres createdb -U kalasaarthi kalasaarthi_restore_check
  COMPOSE_FILE=infra/docker-compose.prod.yml ./scripts/restore_postgres.sh /var/backups/kalasaarthi/kalasaarthi_<ts>.dump.gz kalasaarthi_restore_check
  ```

## 3. Incident Playbooks

- **`HighHttpErrorRate` (> 2% 5xx):** Check `docker compose logs api --tail=200` filtered by `request_id`. Verify Postgres/Redis via `/readyz`.
- **`HighAIFailureRate` (> 10%):** Check `ai_generations.error_message` and Redis circuit breaker key `cb:ai:gemini:open`. Toggle `AI_PROVIDER=mock` only as emergency graceful-degradation switch while rotating/investigating Gemini quota.
- **`ArqQueueBacklogHigh` (> 50 jobs):** Inspect `worker` container logs and memory (`docker stats --no-stream`). Ensure `WHISPER_MODEL_SIZE=base` (`int8`) on 4 GB VMs.
