# TravelDesk

TravelDesk is a travel-planning application with a Next.js web UI and a FastAPI backend. Its planned agent workflow parses a trip request, searches for relevant travel information, creates an itinerary, and returns a Markdown travel brief.

## Project layout

- `app/` — Python API, schemas, and agent workflow.
- `web/` — Next.js App Router UI.
- `tests/` — Backend tests.
- `Technical Specification - traveldesk-agents (1).pdf` — Initial product and deployment specification.
- `plan.md` — Phased implementation plan.

## Prerequisites

- Python 3.12
- `uv`
- Node.js and npm

## Local development

1. Copy `.env.example` to `.env` and add credentials as features are implemented. Never commit `.env`.
2. Start the API:

   ```bash
   uv sync
   uv run uvicorn app.main:app --reload --port 8000
   ```

3. In another terminal, configure the UI and start Next.js:

   ```bash
   cp web/.env.example web/.env.local
   cd web
   npm install
   npm run dev
   ```

4. Open `http://localhost:3000`. The API health check is at `http://localhost:8000/health`.

The API defines `POST /plan` as a Clerk-protected endpoint. Configure the Clerk JWKS URL, issuer, and allowed frontend origin before using it. The agent workflow requires an OpenRouter API key and a LiteLLM model identifier in `openrouter/<provider>/<model>` format. `AGENT_TIMEOUT_SECONDS` (default `180`) controls the per-agent model timeout; slow free/queued models may need a larger value.

Planning data is persisted in Neon Postgres. Set `DATABASE_URL` (server-side only) to a Neon connection string and run the API once to apply `app/migrations/001_init.sql` automatically. Without `DATABASE_URL`, `GET /health` still works but planning endpoints return `503`. Durable tables hold planned trips, clarification exchanges, per-LLM-call usage events, and daily quota counters.

For long-running plans, the UI starts a background job with `POST /plan/jobs` and polls `GET /plan/jobs/{job_id}` to show live research and writing progress and to answer clarification questions. Each accepted plan (`POST /plan` or `POST /plan/jobs`) counts against a limit of `DAILY_PLAN_LIMIT` (default `10`) accepted plans per Clerk user per UTC day; the reservation is atomic in Postgres and exhausted limits return `429` with `Retry-After` and `X-RateLimit-*` headers. Clarification answers, reads, validation failures, and authentication failures do not consume quota. Accepted plans that later fail still count. `POST /plan` stays synchronous and non-interactive; `POST /plan/jobs` supports the clarification round-trip (up to three questions per round, two rounds, each question skippable with "Use best judgment"). Active agent runs live in process memory, so run a single API worker and expect an in-flight job to stop if the process restarts; completed plans, clarification history, usage, and quota survive restarts. Failed or skipped provider searches are surfaced in the job steps and in the plan's `search_status` / `search_notes` fields. Flights and hotels require explicit ISO travel dates in the request; otherwise those searches are skipped instead of guessing dates.

LLM usage is tracked per plan from OpenRouter's provider-reported cost. Each plan records call counts, token totals, and cost when every call reports a cost; if any call lacks provider-reported cost, the API returns `cost_usd: null` instead of a partial sum. The UI always shows calls and tokens, along with the total cost or “Unavailable”, and lists recent trips loaded from `GET /plan/trips`. Additional account endpoints: `GET /plan/quota`, `GET /plan/trips`, `GET /plan/trips/{plan_id}`, and `POST /plan/jobs/{job_id}/answers`.

The web app uses Clerk for sign-in and protects `/plan`. Configure
`NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` and the server-only `CLERK_SECRET_KEY` in
`web/.env.local`; set `NEXT_PUBLIC_API_BASE_URL` to the FastAPI URL. The planner
sends the current Clerk session token to the API and safely renders Markdown
responses without raw HTML.

Local browser access uses separate development ports. The API only allows the
origins listed in `ALLOWED_ORIGINS`, and Clerk tokens are only accepted when
their `azp` claim is listed in `CLERK_AUTHORIZED_PARTIES`. Keep both lists
aligned with the frontend origin for each environment; add the production
domain to both before deployment.

## Tests and checks

Backend checks:

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

Frontend checks:

```bash
cd web
npm test
npm run lint
npm run typecheck
npm run format:check
npm run build
```

Backend tests replace SerpAPI, Tavily, OpenRouter/LiteLLM agent runs, Clerk
JWKS lookups, and Postgres storage with mocked or controlled fixtures, so they
require no live provider credentials. Set `TEST_DATABASE_URL` to run the
Postgres store integration test against a real database (skipped otherwise).
Frontend tests use Vitest, React Testing Library, and a mocked Clerk client
plus controlled API responses. They cover signed-in and signed-out states, the
protected `/plan` route, form validation, bearer-token submission, loading and
duplicate-submit behavior, clarification rounds and best-judgment skips, quota
display and 429 handling, LLM usage display including unavailable cost, recent
trips history, API/network errors, session expiry, safe Markdown rendering of
raw HTML, and an end-to-end request-to-result smoke path. Automated CORS tests
verify configured origins are allowed and untrusted origins are rejected.

## Containers and deployment

Backend and frontend production Dockerfiles, `docker-compose.yml`, and ARM64
OCI deployment instructions are documented in [`DEPLOYMENT.md`](DEPLOYMENT.md).
The Compose stack binds published ports to `127.0.0.1` by default until a
production HTTPS/ingress strategy is selected.

## Demo prompts

Use these in the web planner or `POST /plan/jobs`:

1. **Ambiguous (should trigger clarification questions):**
   `I want to plan a trip to Japan next spring for about a week. Keep it nice but not too expensive. I like food and culture.`

2. **Full plan (all agents/searches + comprehensive brief):**
   `Plan a trip from Karachi to Istanbul from 2026-11-10 to 2026-11-16 for 2 adults, mid-range budget. Interests: history, food, and waterfront neighborhoods. Include flights, hotels, top attractions, and local logistics/weather. Draft a complete day-by-day travel brief with price estimates and booking-ready options.`

3. **No flights (hotels/attractions/logistics):**
   `My flights are already booked. Plan a 4-day Dubai trip from 2026-12-03 to 2026-12-07, luxury budget, interests: shopping, beaches, and modern architecture. Include hotel options, attractions, local transport/weather tips, and a polished itinerary.`

## Demo booking API (no card / no paid booking APIs)

Authenticated (Clerk bearer token) endpoints:

- `POST /api/flights/bookings/demo` — demo flight booking. Requires `Idempotency-Key` header and a verified offer from a planned session. Body includes `session_id`, `offer_id`, `passenger`, optional `contact_email`, `offer_snapshot`.
- `POST /api/hotels/bookings/demo` — demo hotel booking. Requires `Idempotency-Key` header. Body includes `session_id`, `offer_id`, `guest`, optional `contact_email`, `offer_snapshot`.
- `GET /api/bookings/{reference_code}` — fetch booking status/snapshot (owner only).
- `POST /api/bookings/{reference_code}/cancel` — cancel demo booking (owner only).

Safety/behavior:
- Planning/search agents are read-only; no booking happens during draft generation.
- Booking requires explicit confirmation flow in agent/tooling and a deterministic `Idempotency-Key` (`sha256(session_id:booking_type:offer_id)`).
- Duplicate idempotent requests return the existing booking and do not resend confirmation email.
- Flight booking uses IATA sandbox when configured (`IATA_API_KEY`); falls back to a deterministic local mock on missing key/rate-limit/errors.
- Hotel booking uses a deterministic mock provider.
- Confirmation email is sent after DB commit via Twilio SendGrid (`SENDGRID_API_KEY`), then SMTP fallback, then console fallback. Subjects/bodies are labeled `[DEMO BOOKING]`.

## Current decisions

- The UI uses Next.js 16.5.3, the latest stable release available at scaffolding time.
- Neon Postgres stores plans, clarification exchanges, LLM usage, and daily quota counters; active planning jobs remain in process memory while running.
- Clerk is the planned authentication provider.
- Agent model requests will use OpenRouter through the OpenAI Agents SDK's LiteLLM adapter. The model is configured through environment variables.
- SerpAPI and Tavily searches are isolated so individual provider failures can degrade gracefully.
- Caddy and production ingress/HTTPS routing are deferred for now. Local UI and API development use separate ports. The production routing strategy must be selected before public deployment.
- OpenAI-hosted Agents SDK trace export is disabled because model calls use OpenRouter; do not assume an OpenAI API key is configured.
