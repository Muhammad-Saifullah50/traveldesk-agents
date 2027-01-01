# TravelDesk Deployment Guide

This guide covers building and running TravelDesk with Docker Compose on an
Oracle Cloud Infrastructure (OCI) Always Free Ampere A1 ARM64 VM. Production
HTTPS and ingress routing are intentionally not included yet; choose and
document an ingress strategy before exposing the services publicly.

## Containers

- `Dockerfile` — Python 3.12 + `uv` FastAPI image. Runs Uvicorn as a non-root
  user on port `8000` and exposes `GET /health`.
- `web/Dockerfile` — multi-stage Node 22 build of the Next.js standalone server,
  running as a non-root user on port `3000`.
- `docker-compose.yml` — runs `api` and `web` on a private bridge network with
  health checks and `restart: unless-stopped`. Ports bind to `127.0.0.1` by
  default so the stack is not publicly exposed before ingress/TLS is decided.

Both Dockerfiles use multi-architecture base images and build for `linux/arm64`
when built on the ARM64 VM (or with `docker buildx` / `DOCKER_DEFAULT_PLATFORM`).

## Local container verification

1. Copy the environment template and fill in real values:

   ```bash
   cp .env.example .env
   chmod 600 .env
   ```

   For web image builds, set these in the root `.env` (or export them in your
   shell before building):

   - `NEXT_PUBLIC_API_BASE_URL` — browser-reachable FastAPI URL.
   - `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` — Clerk publishable key.
   - `CLERK_SECRET_KEY` — Clerk secret key (runtime only, never a public var).

   Backend values needed in `.env`:

   - `OPENROUTER_API_KEY`, `OPENROUTER_MODEL` (`openrouter/<provider>/<model>`).
   - `SERPAPI_API_KEY`, `TAVILY_API_KEY`.
   - `CLERK_JWKS_URL`, `CLERK_ISSUER`, optional `CLERK_AUDIENCE`.
   - `CLERK_AUTHORIZED_PARTIES` and `ALLOWED_ORIGINS` as JSON arrays containing
     the frontend origin.
   - `DATABASE_URL` — Neon Postgres connection string (for example with
     `?sslmode=require`). The API applies `app/migrations/001_init.sql` at
     startup. Keep this value server-side only.
   - Optional `DAILY_PLAN_LIMIT` (default `10`), `PROVIDER_TIMEOUT_SECONDS`
     (default `20`), and `AGENT_TIMEOUT_SECONDS` (default `180`).

2. Build and start:

   ```bash
   docker compose up -d --build
   ```

3. Verify health and logs:

   ```bash
   docker compose ps
   curl -fsS http://127.0.0.1:8000/health
   curl -fsS -o /dev/null -w "%{http_code}\n" http://127.0.0.1:3000/
   docker compose logs -f api web
   ```

4. Stop:

   ```bash
   docker compose down
   ```

## OCI Always Free deployment (ARM64)

Target shape from the specification: `VM.Standard.A1.Flex` (ARM64, 2 OCPU,
12 GB RAM), Ubuntu 22.04 or 24.04. Local build on the VM is the simplest path.

1. Provision the Ampere A1 VM with Ubuntu 22.04/24.04 and SSH access.
2. Install Docker Engine and the Docker Compose v2 plugin from Docker's official
   Ubuntu repository (or your distribution's Docker packages). Confirm
   `docker --version` and `docker compose version`.
3. Clone the repository onto the VM and create `.env` with the values listed
   above. Restrict permissions with `chmod 600 .env`. Never commit `.env` or bake
   secrets into images.
4. Build directly on the ARM64 VM:

   ```bash
   docker compose build --pull
   docker compose up -d
   ```

   From an x86 machine, cross-build the ARM64 images with Buildx:

   ```bash
   DOCKER_DEFAULT_PLATFORM=linux/arm64 docker compose build
   ```

   Or build/push individual images explicitly:

   ```bash
   docker buildx build --platform linux/arm64 -f Dockerfile -t <registry>/traveldesk-api:latest .
   docker buildx build --platform linux/arm64 -f web/Dockerfile \
     --build-arg NEXT_PUBLIC_API_BASE_URL=https://api.example.com \
     --build-arg NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY=<clerk-publishable-key> \
     -t <registry>/traveldesk-web:latest ./web
   ```

5. Verify on the VM:

   ```bash
   curl -fsS http://127.0.0.1:8000/health
   curl -fsS -o /dev/null -w "%{http_code}\n" http://127.0.0.1:3000/
   docker compose ps
   ```

   Because published ports bind to loopback by default, use an SSH tunnel for
   browser testing before ingress exists:

   ```bash
   ssh -L 3000:127.0.0.1:3000 -L 8000:127.0.0.1:8000 ubuntu@<vm-ip>
   ```

6. Before public use, choose the production ingress/HTTPS approach (not Caddy
   for now; it is deferred). The chosen reverse proxy must forward the frontend
   domain to `web:3000` and the API domain to `api:8000` on the Compose network.
   Update `.env` and the Clerk dashboard together:
   - Production Clerk domain, allowed origins, and redirect URLs.
   - `NEXT_PUBLIC_API_BASE_URL` and `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` — rebuild
     the web image because `NEXT_PUBLIC_*` values are inlined at build time.
   - `CLERK_JWKS_URL`, `CLERK_ISSUER`, `CLERK_AUDIENCE` (if used),
     `CLERK_AUTHORIZED_PARTIES`, and `ALLOWED_ORIGINS`.
   - Open only the ingress ports (typically 80/443) in the OCI VCN Security List
     and Ubuntu `ufw`/`iptables`; keep `8000`/`3000` off the public internet.
     If you temporarily change `API_BIND_ADDRESS`/`WEB_BIND_ADDRESS`, restrict
     access with the OCI security list and firewall.

## Operations

- **Status and health:** `docker compose ps`
- **Logs:** `docker compose logs -f api` / `docker compose logs -f web`
- **Restart a service:** `docker compose restart api` or `docker compose restart web`
- **Update and redeploy:** `git pull && docker compose up -d --build`
- **Clean rebuild:** `docker compose build --no-cache && docker compose up -d`
- **Resource usage:** `docker stats --no-stream` and OCI Monitoring metrics.

Useful health checks:

```bash
curl -fsS http://127.0.0.1:8000/health
curl -fsS -o /dev/null -w "%{http_code}\n" http://127.0.0.1:3000/
```

## OCI utilization note

OCI Always Free capacity can be reclaimed if the instance is idle. Monitor the
7-day utilization metrics and avoid CPU, network, and memory all remaining below
20% for an extended period, in line with Oracle's Always Free idle-instance
policy. Check OCI Monitoring and `docker stats` periodically, and size the stack
appropriately for the 2 OCPU / 12 GB Ampere A1 shape.

## Known limitations

- No production ingress, HTTPS, or domain setup is included yet; Caddy and
  ingress routing are deferred by design.
- Partial provider outages return degraded plans rather than failing the whole
  request, but live SerpAPI/Tavily/OpenRouter availability and rate limits are
  not guaranteed.
- Neon Postgres is required for planning endpoints (`DATABASE_URL`). Plans,
  trip history, clarification exchanges, LLM usage, and quota counters persist
  there, but active agent jobs and clarification resume state live in process
  memory. Run a single API worker; unfinished jobs at startup are marked failed
  rather than resumed across restarts.
- The daily plan limit is enforced per Clerk user per UTC day with atomic
  Postgres reservations; accepted plans that later fail still count.
- Next.js `NEXT_PUBLIC_*` values require a web image rebuild when changed.
- Images are built from floating patch tags (`python:3.12-slim-bookworm`,
  `node:22-alpine`, `ghcr.io/astral-sh/uv:0.9.4`) rather than digest pins;
  rebuild periodically to pick up security updates.
