# TravelDesk Implementation Plan

## Goal

Build TravelDesk as a travel-planning application with a Next.js web UI and a Python API. A user submits a natural-language trip request; the backend parses it, gathers relevant travel information, creates a day-by-day itinerary, and returns a structured trip specification with a Markdown travel brief.

The technical specification PDF is the source of truth for backend behavior and deployment. The UI is an additional project requirement: use the latest stable Next.js version available when implementation begins.

## Scope and Guiding Decisions

- Backend: Python 3.12, `uv`, OpenAI Agents SDK, FastAPI, and Uvicorn.
- LLM provider: OpenRouter, accessed through LiteLLM for agent model calls. Keep the model identifier configurable.
- UI: latest stable Next.js, App Router, and TypeScript if supported by the selected project setup.
- Search providers: SerpAPI for flights/hotels and Tavily for attractions/logistics.
- Authentication: Clerk for sign-up, sign-in, session management, and protecting trip planning.
- Deployment target: Docker Compose on an ARM64 OCI Always Free VM. Caddy and production ingress/routing are deferred for now.
- Keep the initial product focused on authenticated trip request submission and itinerary results. User accounts are managed by Clerk; saved trips, payments, and persistent trip history are not specified and are out of scope unless added later.
- Do not invent API fields or provider results. Confirm any contract changes across backend, UI, tests, and docs.

## Step 1 — Project Setup and Contracts

### Tasks

1. Inspect the repository and preserve existing conventions or user work.
2. Confirm current stable Next.js version and current App Router conventions before creating the UI. Do not select an older version based on familiarity.
3. Establish a clear project layout for the backend and frontend, such as:

   ```text
   app/                 # FastAPI backend
   web/                 # Next.js frontend
   tests/               # Backend tests
   ```

4. Configure backend dependencies with `uv` and frontend dependencies with the package manager selected for the project. Add LiteLLM and a supported OpenAI Agents SDK integration for routing agent model calls to OpenRouter, plus supported Clerk integrations for Next.js and backend token verification.
5. Add environment-variable templates with placeholder values only. Expected credentials and configuration include:
   - `OPENROUTER_API_KEY` and a configurable OpenRouter model identifier.
   - Any LiteLLM/OpenRouter base URL or routing settings required by the selected integration.
   - `SERPAPI_API_KEY`
   - `TAVILY_API_KEY`
   - Clerk's publishable key and server-side secret key for Next.js.
   - Clerk issuer/JWKS or equivalent verification configuration for FastAPI, as required by the chosen integration.
6. Define and document the backend data contracts:
   - `TripSpec`: `origin`, `destination`, `dates`, `budget_tier`, `interests`, `search_plan`.
   - `TravelContext`: request-scoped query, spec, search result fields, and draft itinerary.
   - Request: `{"query": "..."}`.
   - Success response: `status`, `spec`, and `itinerary_markdown`.
7. Configure local browser-to-API access using separate development ports and explicit FastAPI CORS origins. Defer the production domain, HTTPS, and ingress/routing decision.
8. Configure Clerk development and production application URLs, allowed origins, and redirect URLs. Keep Clerk secret keys server-side and out of public frontend variables.
9. Verify the current OpenAI Agents SDK/LiteLLM integration and OpenRouter model compatibility. Keep the agent workflow independent of provider-specific configuration and fail clearly for invalid model settings.

### Deliverables

- Working backend and frontend project scaffolds.
- Validated Pydantic schemas and a documented API contract.
- `.env.example` files or equivalent safe configuration templates.
- A documented local development workflow.

### Acceptance Checks

- Backend and frontend can be installed and started independently.
- `GET /health` returns HTTP 200 with `{"status": "ok"}`.
- Invalid or empty trip requests receive a controlled validation response.
- Clerk sign-in and sign-up work in development, and signed-out users cannot access protected trip-planning UI.
- No real credentials are committed or exposed to the browser.

## Step 2 — FastAPI Foundation and Agent Workflow

### Tasks

1. Implement the FastAPI application in `app/main.py` with:
   - `GET /health`
   - `POST /plan`
   - Request validation and predictable error responses.
2. Implement `TripSpec` and request-scoped `TravelContext` in `app/context.py`. Ensure context is created per request and is never shared as mutable global state.
3. Define focused agents and instructions in `app/agents_def.py`:
   - Orchestrator: parse the request and produce a valid `TripSpec`.
   - Search agents: use only the tools needed for their search responsibilities.
   - Planner: organize results into a practical itinerary.
    - Synthesizer: produce the specified Markdown brief.
   Configure the Agents SDK to call OpenRouter through LiteLLM rather than calling OpenAI directly. Keep the model selection configurable and avoid duplicating provider setup across agents.
4. Implement provider wrappers:
   - `app/tools/serpapi_tool.py`: flight and hotel searches.
   - `app/tools/tavily_tool.py`: attractions, dining, logistics, and weather-related web searches.
5. Implement the workflow in `app/workflow.py`:
   - Route only searches included in `search_plan`.
   - Skip flight search when the request indicates flights are already booked.
   - Run independent searches concurrently with `asyncio.gather`.
   - Isolate provider failures with `return_exceptions=True` or equivalent.
   - Pass the same request-scoped context to agent runs.
   - Build the draft itinerary and final Markdown brief.
6. Add reasonable timeouts, input validation, and safe provider error handling.
7. Protect `POST /plan` by validating a Clerk-issued session token on the backend. Verify its signature, issuer, audience (if configured), and expiry using Clerk's supported verification approach; never trust a user ID supplied only in the request body or client headers.
8. Keep `GET /health` available for container health checks without requiring a user session.
9. Keep OpenAI-hosted trace export disabled with the OpenRouter-only model setup unless a trace credential or custom processor is explicitly configured. Do not log secrets, session tokens, or unnecessary personal data.

### Deliverables

- Working `/plan` endpoint that invokes the complete agent pipeline.
- Provider integrations behind small, testable tool wrappers.
- Graceful partial results when one or more searches fail.

### Acceptance Checks

- A valid request returns `status`, a schema-valid `spec`, and `itinerary_markdown`.
- The orchestrator's search plan controls which searches execute.
- Independent searches run concurrently.
- A failure in one provider does not crash the full request.
- `POST /plan` rejects missing, invalid, expired, or incorrectly issued Clerk tokens and accepts valid sessions.
- `GET /health` remains accessible to deployment health checks without authentication.
- The response and logs do not expose credentials, stack traces, or fabricated prices/availability.

## Step 3 — Next.js User Interface

### Tasks

1. Create a responsive App Router UI using the latest stable Next.js version available at implementation time and Clerk's supported Next.js integration.
2. Add Clerk sign-in/sign-up flows and protect the trip-planning experience. Show the signed-in state and a sign-out control.
3. Build the primary trip-request form:
   - Natural-language request input.
   - Clear submit action and useful example prompt.
   - Client-side checks for empty input and a sensible maximum length.
4. Implement submission to `POST /plan` with the current Clerk session token as a bearer token, including:
   - Pending/loading state and duplicate-submit prevention.
   - Accessible validation and API error feedback.
   - Retry-friendly behavior after network or server errors.
5. Present successful results with a clear information hierarchy:
   - Parsed trip details from `spec`.
   - Travel brief from `itinerary_markdown`.
   - Readable day-by-day structure and responsive layout.
6. Render Markdown safely. Use a maintained Markdown renderer with raw HTML disabled by default; do not inject untrusted API content as executable HTML.
7. Keep secrets server-side. The frontend may use a public API base URL and Clerk publishable key as needed; Clerk secret keys and provider credentials must remain server-side.
8. Add basic accessibility: semantic labels, keyboard operation, visible focus, sufficient contrast, and status announcements for loading/errors/results.

### Deliverables

- A usable request-to-results flow.
- Clerk sign-in/sign-up, protected trip-planning UI, and sign-out.
- Loading, success, empty, validation, network-error, and API-error states.
- Responsive layouts for mobile and desktop.

### Acceptance Checks

- A user can submit a request and view the returned trip details and itinerary.
- Signed-out users must authenticate before planning; signed-in users submit requests with a valid Clerk session.
- UI behavior matches the actual API response rather than assuming unconfirmed fields.
- Markdown content cannot execute embedded scripts or raw HTML.
- The form is keyboard-accessible and communicates errors and progress.
- No backend provider secrets appear in the client bundle or browser requests.
- Session tokens are sent only over HTTPS in production and are not written to logs or error messages.

## Step 4 — Testing and Integration

### Tasks

1. Add backend tests for:
   - `TripSpec` validation and allowed budget/search values.
   - `/health` and `/plan` request/response behavior.
   - Clerk token verification, including missing, invalid, expired, and valid tokens.
   - Orchestrator routing and skipped searches.
   - Concurrent search execution and partial provider failures.
   - Safe handling of missing or malformed provider results.
2. Mock external providers and LiteLLM/model calls in automated tests so the test suite does not require paid API access.
3. Add frontend tests for:
   - Signed-out/signed-in states, protected routes, and sign-out.
   - Form validation and submission.
   - Session-token inclusion in API requests and expired-session handling.
   - Loading and duplicate-submit behavior.
   - API success and failure states.
   - Rendering of representative Markdown, including unsafe raw HTML.
4. Add an end-to-end smoke test for the full request path using mocked or controlled backend responses.
5. Configure formatting, linting, and type checks for each application. Run relevant checks and fix issues.
6. Verify backend/frontend origin routing and CORS behavior for local development and production.

### Deliverables

- Repeatable automated test suites.
- Documented commands for tests, lint, formatting, and type checks.
- Verified API/UI integration.

### Acceptance Checks

- Automated tests do not require live SerpAPI, Tavily, OpenRouter, or Clerk credentials.
- Authentication tests use mocked Clerk sessions or controlled test tokens, not production credentials.
- Failure and partial-data cases are covered.
- Backend and frontend tests, lint, and type checks pass.
- The production routing approach works without leaking secrets or permitting unintended browser origins.

## Step 5 — Containerization, Deployment, and Handover

### Tasks

1. Create an ARM64-compatible backend `Dockerfile` using Python 3.12 and `uv`.
2. Create a production Dockerfile for the Next.js application.
3. Define Docker Compose services, health checks, restart policies, and private service networking.
4. Document OCI setup for an Ampere A1 VM (2 OCPU, 12 GB RAM) running Ubuntu 22.04 or 24.04:
   - Build on ARM64 or use `docker buildx build --platform linux/arm64`.
   - Configure required environment variables, including `OPENROUTER_API_KEY`, without placing secrets in source control.
   - Select and document a production HTTPS/ingress strategy before making the services publicly accessible. Caddy is not part of the current scope.
5. Deploy and verify service health, frontend rendering, and an end-to-end plan request after production ingress is decided.
6. Document operational checks, logs, service restart steps, and known limitations. Include the OCI utilization note from the specification.

### Deliverables

- Backend and frontend containers orchestrated by Docker Compose.
- Deployment and operations instructions.

### Acceptance Checks

- Images build and run on ARM64.
- Services become healthy and work through the selected production ingress/HTTPS setup.
- Clerk production sign-in and backend token verification work with the deployed domain and HTTPS configuration.
- Secrets are injected through deployment configuration and are not baked into images.
- Partial provider outages produce a useful degraded response instead of taking down the application.

## Out of Scope for the Initial Release

- Saving, sharing, or editing trips across sessions.
- Payments or booking transactions.
- Guaranteed real-time availability or final pricing.
- A database, unless implementation reveals a requirement not covered by the current specification.

## Risks and Decisions to Confirm During Implementation

- **Provider response variability:** Search results may be incomplete or change shape. Normalize provider data at tool boundaries and test with representative fixtures.
- **LLM integration:** Verify the current Agents SDK and LiteLLM integration path, OpenRouter model naming, structured-output support, and trace behavior before deployment. The LiteLLM adapter is best-effort/beta; keep the model configurable and test provider rate limits and unsupported model capabilities.
- **Frontend/backend routing:** Production ingress, HTTPS, and frontend/backend routing remain undecided; Caddy is explicitly deferred.
- **Clerk configuration:** Confirm the Clerk application/environment, production domain, allowed origins, and supported backend token-verification setup before deployment.
- **OCI capacity and utilization:** Validate the combined Python and Next.js containers on the free ARM instance and monitor resource usage in line with OCI's policy.
- **Current Next.js APIs:** Verify the stable version and relevant official documentation at the start of UI implementation.
