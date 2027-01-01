# TravelDesk Web

The TravelDesk frontend is a responsive Next.js App Router application with
Clerk authentication. Signed-in users can submit a trip request to the FastAPI
backend and view the parsed trip details and Markdown itinerary.

## Local development

From this directory:

```bash
cp .env.example .env.local
npm install
npm run dev
```

Set `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` and `CLERK_SECRET_KEY` to values from
your Clerk development application. Keep the secret key server-side. The
`NEXT_PUBLIC_API_BASE_URL` value should point to the API (default:
`http://localhost:8000`).

Open [http://localhost:3000](http://localhost:3000). The home page is public;
the trip planner at `/plan` requires an authenticated Clerk session. The
frontend sends the current Clerk session token as a bearer token when calling
`POST /plan`.

The API must also be configured with the matching Clerk issuer/JWKS values and
allow the frontend origin in its CORS settings. See the repository-level
`README.md` for backend setup.

## Checks

```bash
npm test
npm run lint
npm run typecheck
npm run format:check
npm run build
```

Tests use Vitest with React Testing Library and jsdom. Clerk hooks and API
responses are mocked or controlled, so no live credentials are required. The
suite includes component tests, the protected route check, Markdown safety
checks, and a smoke test of the request-to-results path.

Itinerary Markdown is rendered with `react-markdown` and raw HTML is skipped.
