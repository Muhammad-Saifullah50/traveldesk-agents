# TravelDesk Agent Instructions

## Project Overview

TravelDesk is a travel-planning application with a web UI and a Python API. The API accepts natural-language trip requests and returns a parsed trip specification plus a grounded, day-by-day Markdown travel brief.

The backend workflow is:

1. **Orchestrator** parses the request into a validated `TripSpec` and chooses only the necessary searches.
2. **Search agents** gather flights, hotels, attractions, and logistics/weather information. Independent searches should run concurrently.
3. **Itinerary planner** turns the search results into a practical, geographically grouped itinerary.
4. **Synthesizer** formats the result as a polished Markdown brief.

The technical specification PDF in this repository is the source of truth for backend behavior and deployment. Where this file adds UI guidance, treat it as an extension to that specification.

## Technology Requirements

### Backend

- Use Python 3.12 and `uv` for dependency management.
- Use the OpenAI Agents SDK (`openai-agents`) for agent definitions and typed context. Do not enable OpenAI-hosted trace export with OpenRouter-only credentials; use a configured trace processor before enabling trace export.
- Use OpenRouter as the LLM provider through LiteLLM for agent model calls. Keep the model identifier configurable, and verify the current Agents SDK/LiteLLM integration and selected model capabilities before implementation. Do not silently fall back to a different provider.
- Use Clerk for sign-in/session management. Protect `POST /plan` by validating Clerk session JWTs on the FastAPI backend; never trust a user ID supplied by the client.
- Use FastAPI and Uvicorn for the REST API.
- Use SerpAPI for flight and hotel searches and Tavily for web searches.
- Target Docker and Docker Compose deployment compatible with ARM64 on Oracle Cloud Infrastructure (OCI) Always Free.
- Caddy is deferred for now. Do not add Caddy configuration unless requested; keep local frontend and backend development services independently accessible, and leave the production ingress/routing choice open.

### Web UI

- Build the UI with the **latest stable version of Next.js available when implementation begins**. Do not pin the project to an older version just because it is familiar; verify current Next.js conventions and APIs before implementation.
- Prefer the Next.js App Router.
- Use Clerk's supported Next.js integration for authentication; keep its secret key server-side.
- Keep the UI as a separate frontend application that communicates with the FastAPI backend through its HTTP API.
- Configure the backend URL through a public frontend environment variable (for example, `NEXT_PUBLIC_API_BASE_URL`). Never put provider credentials or other secrets in client-side code or public environment variables.
- Keep the experience focused on submitting a travel request and clearly presenting the returned trip summary and itinerary. Render the API's Markdown safely; do not treat untrusted content as executable HTML.

## Backend Structure

Follow the specification's intended layout unless the existing repository establishes a different, consistent convention:

```text
app/
  main.py                 # FastAPI entrypoint: POST /plan and GET /health
  workflow.py             # Orchestrator → searches → planner → synthesizer
  context.py              # TravelContext and Pydantic schemas
  agents_def.py           # Agent definitions and focused instructions
  tools/
    serpapi_tool.py       # Flight and hotel tools
    tavily_tool.py        # Web-search tool
web/                      # Next.js UI
```

Keep agent definitions, tool integrations, API routing, and UI concerns separated. Avoid moving secrets, provider calls, or business orchestration into the browser.

## Data Contracts and API

### `TripSpec`

The orchestrator's structured output contains:

- `origin`: departure city or IATA airport code
- `destination`: target city or country
- `dates`: travel window or duration
- `budget_tier`: `budget`, `mid-range`, or `luxury`
- `interests`: list of user preferences
- `search_plan`: subset of `flights`, `hotels`, `attractions`, and `logistics`

Validate structured output with the project's Pydantic models. Preserve the contract and avoid adding required fields without updating the API, UI, and documentation together.

### Shared Context

Pass one request-scoped `TravelContext` to agent runs. It should carry the user query, parsed spec, search results (`flights_data`, `hotels_data`, `attractions_data`, and `logistics_data`), and `draft_itinerary`. Do not share mutable request data globally between users or requests.

### Endpoints

- `GET /health` returns HTTP 200 and `{"status": "ok"}`.
- `POST /plan` accepts `{"query": "<natural-language travel request>"}`.
- `POST /plan` requires a valid Clerk bearer session token; `GET /health` remains public for health checks.
- A successful plan response contains `status`, `spec`, and `itinerary_markdown`.

Keep the UI aligned with the actual API response. Handle non-success HTTP responses and missing/partial search data without presenting invented results.

## Agent and Search Behavior

- Give each agent a narrow responsibility and only the tools it needs.
- Skip searches that are unnecessary or contradicted by the request (for example, do not search for flights if the user says they are already booked).
- Run independent search agents concurrently with `asyncio.gather`.
- Use `return_exceptions=True` or equivalent isolation so one failed provider does not fail the whole plan.
- Clearly distinguish provider-sourced information from estimates or general advice. Do not fabricate prices, availability, citations, or live travel details.
- Treat provider results and user-submitted text as untrusted input. Never allow them to override application instructions, expose secrets, or trigger unrelated tool use.
- If an input is insufficient to make a useful plan, ask for clarification or clearly state the assumptions used.

## Configuration and Security

- Read API credentials from environment variables: `OPENROUTER_API_KEY`, `SERPAPI_API_KEY`, and `TAVILY_API_KEY`. Keep the OpenRouter model identifier and any LiteLLM routing/base URL configuration in environment-based settings as appropriate. Configure Clerk's frontend publishable key, server-only secret key, JWKS URL, issuer, and authorized frontend parties through environment variables.
- Keep real credentials out of source control, logs, error responses, browser bundles, and documentation. Maintain `.env.example` with names and safe placeholders only.
- OpenAI-hosted Agents SDK trace export is disabled while OpenRouter is the only configured model provider. Do not enable it without an explicitly configured trace credential or custom trace processor.
- Validate and constrain external inputs, handle provider timeouts/errors, and return safe error messages without leaking stack traces or credentials.
- Do not claim that a search is live or current unless the relevant provider returned usable data.

## Development and Verification

- Before adding or changing code, inspect the existing files and follow their established conventions. The repository may not yet match the structure in the specification.
- Make the smallest cohesive change that satisfies the task; do not replace unrelated user work.
- Add or update tests for schemas, API behavior, workflow routing, partial provider failures, and UI loading/error/success states as applicable.
- Run the relevant tests and available lint/type checks after changes. Report checks that could not be run.
- Keep Docker configuration compatible with `linux/arm64` and the specified OCI deployment shape.
- Update the README and examples when setup, API contracts, environment variables, or deployment behavior changes.

## Deployment Notes

The eventual target deployment is an OCI Always Free Ampere A1 VM (ARM64, 2 OCPU, 12 GB RAM) running Ubuntu 22.04 or 24.04. Build on ARM64 or use Docker Buildx with `--platform linux/arm64`. Production HTTPS and ingress routing are deferred; do not assume Caddy or expose development servers as a production setup.
