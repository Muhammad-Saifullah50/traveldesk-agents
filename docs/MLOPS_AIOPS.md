# TravelDesk MLOps / AIOps Runbook

This document defines the minimum production controls for TravelDesk before public release.

## Runtime SLOs (suggested)

- Availability: 99.5% for `/health` and authenticated planning endpoints.
- Latency: p95 plan job creation < 500 ms; p95 completed plan < 120 s (model-dependent).
- Quality: 0% responses with fabricated provider prices/links when source data is missing.
- Cost: alert when average cost/plan exceeds budget baseline by >30% day-over-day.

## MLOps controls

### Model governance
- Pin `OPENROUTER_MODEL` to an explicit provider/model version.
- Optionally set `OPENROUTER_MODEL_ALLOWLIST` (comma-separated in env via pydantic settings format) to block accidental model changes.
- Record model + `PROMPT_VERSION` + `APP_VERSION` in every plan response metadata.
- Do not enable OpenAI-hosted trace export with OpenRouter-only credentials.

### Prompt/config versioning
- Treat `app/agents_def.py` prompts, tool schemas, and `TripSpec` as versioned artifacts.
- Bump `PROMPT_VERSION` for any prompt/schema/routing change.
- Require PR review for changes affecting routing, clarification, or output schema.

### Offline eval gate (CI/manual)
- Run `uv run pytest -q` (includes `tests/test_eval_golden.py` routing/grounding regressions).
- Before model/prompt changes, run golden cases covering:
  - ambiguous destination/dates/origin
  - "flights already booked"
  - missing provider keys / provider failure
  - prompt-injection attempts in user text and provider snippets
  - no invented prices/availability when search is unavailable
- Block release on schema/routing/grounding regressions.

### Online quality loop
- Store plan status, search statuses/notes, usage, and clarification history (already persisted).
- Add human review sampling for failed/low-confidence plans.
- Track user feedback ("bad plan", "incorrect price", "hallucination") and convert to eval cases.

## AIOps controls

### Logging
- Structured JSON logs are emitted by the API (`app/observability.py`).
- Every request gets `X-Request-ID` (also accepted from client) and it is included in logs.
- Do not log secrets, raw auth tokens, or full provider payloads. Redact PII before adding new logs.

### Metrics
- `GET /metrics` exposes Prometheus-style counters (request totals/latency, job outcomes, LLM cost/tokens).
- Alert on:
  - 5xx rate > 2% for 5 min
  - model timeout/rate-limit spikes
  - no successful plans in 15 min during business hours
  - cost/plan anomaly
  - DB/storage errors

### Tracing
- Optional OTEL tracing: set `ENABLE_TRACING=true` and `OTEL_EXPORTER_OTLP_ENDPOINT`.
- Use a collector backend (OTel Collector/Tempo/Jaeger/etc.). Do not send traces to OpenAI unless explicitly configured.

### Reliability
- Active planning jobs are in-process. Run a single API worker (`uvicorn ... --workers 1`) until a durable queue/worker is introduced.
- Use idempotency key (`Idempotency-Key` header) for `POST /plan/jobs` retries.
- Provider calls are isolated; keep per-provider timeouts and do not fail the whole plan for one provider.
- `/health` is liveness; `/ready` checks storage readiness.

### Security
- Clerk JWT verification required for planning endpoints.
- Keep `ALLOWED_ORIGINS` and `CLERK_AUTHORIZED_PARTIES` strict per environment.
- Rate limiting is enabled in-process (single worker). Add edge/WAF rate limiting before public exposure.
- Keep secrets server-side only; rotate keys; never expose provider keys to the browser.
- Apply TLS/HTTPS at ingress before public deployment; bind app ports to localhost behind reverse proxy.

### Incident runbooks

**OpenRouter 429/timeout**
1. Check `/metrics` failure counters and logs by `request_id`.
2. Confirm model status/quotas; reduce load.
3. Temporarily switch to an approved fallback model (allowlisted) and rerun eval smoke.

**Provider outage (SerpAPI/Tavily)**
1. Confirm `search_status`/notes show isolated failures.
2. Keep service up; plans should degrade gracefully.
3. Disable affected provider if noisy; communicate partial results.

**DB/storage outage**
1. `/ready` will fail; API should return 503 for planning.
2. Check Neon status/connection limits.
3. Restore DB; restart API; confirm interrupted jobs are marked failed by startup cleanup.

**Bad prompt/model rollout**
1. Roll back `OPENROUTER_MODEL` / `PROMPT_VERSION` / image.
2. Re-run golden evals and smoke test.
3. Add failing case to eval suite before re-release.

## Pre-prod checklist

- [ ] Pinned model + allowlist set.
- [ ] Eval suite passes in CI.
- [ ] OTEL/metrics/log sink connected.
- [ ] Alerts configured (errors, latency, cost, provider failures, DB).
- [ ] TLS + ingress + WAF/rate limit configured.
- [ ] CORS/Clerk origins set to production domains.
- [ ] Secrets in secret manager; rotation documented.
- [ ] Single-worker constraint enforced (or queue migration completed).
- [ ] Backup/restore check for Neon.
- [ ] PII retention/redaction reviewed.
