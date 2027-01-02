# CI/CD and Oracle Free Tier Deployment (TravelDesk)

This guide documents a practical CI/CD setup for TravelDesk and a safe way to deploy it on an Oracle Cloud Always Free ARM64 VM that will host **multiple projects**.

It is tailored to this repository's current shape:

- **API**: FastAPI + `uv` (`Dockerfile`, port `8000`, `GET /health`)
- **Web**: Next.js standalone build (`web/Dockerfile`, port `3000`)
- **Orchestration**: `docker-compose.yml` (local build, private bridge network, healthchecks, ports bound to `127.0.0.1` by default)
- **DB**: external Neon Postgres via `DATABASE_URL` (not deployed in Compose)
- **Auth**: Clerk (web sign-in; API validates Clerk JWT for `POST /plan`)
- **Constraints** (from `AGENTS.md` / `DEPLOYMENT.md`): ARM64 OCI target, no secrets in git/client bundles, Caddy/production ingress deferred in repo, single API worker (active jobs are in-memory), `NEXT_PUBLIC_*` values are baked into the web image at build time.

---

## 1. Recommended CI/CD Shape

Use **GitHub Actions** for CI/CD, **Docker Hub** for images, and **SSH** for deployment to the OCI VM.

| Stage | Trigger | What happens |
|---|---|---|
| CI | Pull request / push | Run backend + web checks (no deploy) |
| CD | Push to `main` (or manual dispatch) | Build ARM64 images, push to Docker Hub, SSH to VM, pull + restart |

**Why this fits an Oracle free-tier VM:**
- Build images in GitHub Actions, **not** on the VM. The VM is small and shared (Ampere A1 free tier). Building Next.js on-VM is slow and can starve other apps.
- Keep runtime secrets only on the VM (`.env` per project, `chmod 600`).
- Deploy by pulling prebuilt images (`docker compose pull && docker compose up -d`).
- Docker Hub is used as the image registry (matches your existing workflow). The swap to another registry is small (login + image tags).

---

## 2. Prerequisites

### Repo / services
- GitHub repository with Actions enabled.
- Docker Hub account and access token (for pushing from CI and pulling on VM if repos are private).
- Clerk project configured for the target frontend origin.
- Neon Postgres database and `DATABASE_URL`.
- OpenRouter/SerpAPI/Tavily API keys.

### OCI VM (one-time)
- OCI Always Free Ampere A1 Flex VM (ARM64, `aarch64`), Ubuntu 22.04/24.04.
- Docker Engine + Docker Compose v2 plugin installed.
- SSH key access for a deploy user.
- Firewall/VCN security list configured (SSH allowed; public app ports closed).

---

## 3. Step-by-Step Setup

### Step 1 — Verify the app locally

Backend:

```bash
uv sync --frozen --group dev
uv run ruff check .
uv run ruff format --check .
uv run pytest
```

Web:

```bash
cd web
npm ci
npm run lint
npm run typecheck
npm test
npm run build
```

Notes:
- Backend tests use mocked providers/Clerk/storage; no live API keys required.
- The web build requires `NEXT_PUBLIC_*` values (placeholders are fine for CI).

### Step 2 — Prepare a production compose file

The existing `docker-compose.yml` builds locally (`build:` + local image tags). For CD, use a pull-based compose file on the VM, e.g. `docker-compose.prod.yml`:

```yaml
name: traveldesk

services:
  api:
    image: docker.io/<dockerhub-username>/traveldesk-api:${IMAGE_TAG:-latest}
    restart: unless-stopped
    env_file: .env
    ports:
      - "${API_BIND_ADDRESS:-127.0.0.1}:${API_PORT:-8000}:8000"
    networks:
      - traveldesk
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"]
      interval: 30s
      timeout: 5s
      start_period: 10s
      retries: 3

  web:
    image: docker.io/<dockerhub-username>/traveldesk-web:${IMAGE_TAG:-latest}
    restart: unless-stopped
    env_file: .env
    environment:
      NODE_ENV: production
    ports:
      - "${WEB_BIND_ADDRESS:-127.0.0.1}:${WEB_PORT:-3000}:3000"
    networks:
      - traveldesk
    depends_on:
      api:
        condition: service_healthy
    healthcheck:
      test: ["CMD", "node", "-e", "fetch('http://127.0.0.1:3000/').then((r)=>{if(!r.ok)process.exit(1)}).catch(()=>process.exit(1))"]
      interval: 30s
      timeout: 5s
      start_period: 15s
      retries: 3

networks:
  traveldesk:
    driver: bridge
```

Keep `docker-compose.yml` for local development/builds if useful; use `docker-compose.prod.yml` on the VM.

### Step 3 — Add CI workflow

Create `.github/workflows/ci.yml`:

```yaml
name: CI

on:
  pull_request:
  push:
    branches: [main]

jobs:
  backend:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - uses: astral-sh/setup-uv@v5
        with:
          python-version: "3.12"

      - name: Install dependencies
        run: uv sync --frozen --group dev

      - name: Lint
        run: uv run ruff check .

      - name: Format check
        run: uv run ruff format --check .

      - name: Tests
        run: uv run pytest

  web:
    runs-on: ubuntu-latest
    defaults:
      run:
        working-directory: web
    steps:
      - uses: actions/checkout@v4

      - uses: actions/setup-node@v4
        with:
          node-version: "22"
          cache: npm
          cache-dependency-path: web/package-lock.json

      - name: Install dependencies
        run: npm ci

      - name: Lint
        run: npm run lint

      - name: Typecheck
        run: npm run typecheck

      - name: Tests
        run: npm test

      - name: Build
        run: npm run build
        env:
          NEXT_PUBLIC_API_BASE_URL: http://localhost:8000
          NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY: pk_test_ci_placeholder
```

### Step 4 — Add CD workflow

Create `.github/workflows/deploy.yml`:

```yaml
name: Deploy

on:
  push:
    branches: [main]
  workflow_dispatch:

permissions:
  contents: read

env:
  API_IMAGE: docker.io/${{ secrets.DOCKERHUB_USERNAME }}/traveldesk-api
  WEB_IMAGE: docker.io/${{ secrets.DOCKERHUB_USERNAME }}/traveldesk-web

jobs:
  build-and-push:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - uses: docker/setup-qemu-action@v3
      - uses: docker/setup-buildx-action@v3

      - name: Log in to Docker Hub
        uses: docker/login-action@v3
        with:
          username: ${{ secrets.DOCKERHUB_USERNAME }}
          password: ${{ secrets.DOCKERHUB_TOKEN }}

      - name: Build and push API image (linux/arm64)
        uses: docker/build-push-action@v6
        with:
          context: .
          file: ./Dockerfile
          platforms: linux/arm64
          push: true
          tags: |
            ${{ env.API_IMAGE }}:latest
            ${{ env.API_IMAGE }}:${{ github.sha }}

      - name: Build and push Web image (linux/arm64)
        uses: docker/build-push-action@v6
        with:
          context: ./web
          file: ./web/Dockerfile
          platforms: linux/arm64
          push: true
          tags: |
            ${{ env.WEB_IMAGE }}:latest
            ${{ env.WEB_IMAGE }}:${{ github.sha }}
          build-args: |
            NEXT_PUBLIC_API_BASE_URL=${{ vars.NEXT_PUBLIC_API_BASE_URL }}
            NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY=${{ vars.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY }}

  deploy:
    needs: build-and-push
    runs-on: ubuntu-latest
    steps:
      - name: Deploy over SSH
        uses: appleboy/ssh-action@v1
        with:
          host: ${{ secrets.OCI_HOST }}
          username: ${{ secrets.OCI_USER }}
          key: ${{ secrets.OCI_SSH_KEY }}
          script: |
            set -euo pipefail
            cd ${{ secrets.OCI_APP_DIR }}
            echo "${{ secrets.DOCKERHUB_TOKEN }}" | docker login -u "${{ secrets.DOCKERHUB_USERNAME }}" --password-stdin
            export IMAGE_TAG=latest
            docker compose -f docker-compose.prod.yml pull
            docker compose -f docker-compose.prod.yml up -d --remove-orphans
            docker image prune -f
            docker compose -f docker-compose.prod.yml ps
```

**Important CD notes:**
- `NEXT_PUBLIC_API_BASE_URL` and `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` are **build-time** values for the web image. Changing them requires a web image rebuild.
- The API and web images must target `linux/arm64` for OCI Ampere A1.
- Pin GitHub Action versions to commit SHAs for stronger supply-chain hardening once the pipeline works.
- For private Docker Hub repos, the VM must `docker login` before pulling. For public repos, the login step can be omitted.
- Docker Hub has pull rate limits; on a shared VM running multiple projects, prefer authenticated pulls and avoid unnecessary redeploy/pull loops.

### Step 5 — Configure GitHub secrets and variables

Add these in GitHub repository settings:

**Secrets**
- `DOCKERHUB_USERNAME` — Docker Hub username
- `DOCKERHUB_TOKEN` — Docker Hub access token (use a token, not your password)
- `OCI_HOST` — VM public IP / hostname
- `OCI_USER` — deploy user (e.g. `deploy`)
- `OCI_SSH_KEY` — private SSH key for deploy user
- `OCI_APP_DIR` — app directory on VM (e.g. `/opt/apps/traveldesk`)

**Variables (non-secret)**
- `NEXT_PUBLIC_API_BASE_URL` — public API URL used by browser (e.g. `https://api.example.com`)
- `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` — Clerk publishable key

**Do not put runtime secrets in GitHub** unless there is a deliberate secret-management workflow. Keep these on the VM `.env` only:
- `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`, `OPENROUTER_API_BASE`
- `SERPAPI_API_KEY`, `TAVILY_API_KEY`
- `CLERK_SECRET_KEY`
- `DATABASE_URL`
- Clerk/API origin settings (`CLERK_JWKS_URL`, `CLERK_ISSUER`, `CLERK_AUDIENCE`, `CLERK_AUTHORIZED_PARTIES`, `ALLOWED_ORIGINS`)

### Step 6 — Provision the OCI VM (once)

1. Create an OCI Always Free **Ampere A1 Flex** VM (ARM64). Ubuntu 22.04/24.04.
2. SSH in and update packages.
3. Create a deploy user and grant Docker access:

   ```bash
   sudo adduser deploy
   sudo usermod -aG docker deploy
   ```

4. Install Docker Engine + Docker Compose v2 plugin (official Docker repo). Verify:

   ```bash
   docker --version
   docker compose version
   uname -m   # expected: aarch64
   ```

5. Basic hardening:
   - SSH key auth only; disable password SSH.
   - `ufw` default deny incoming; allow SSH and only required public ports.
   - Keep OCI VCN security list tight (do not expose `3000`/`8000` publicly).

6. Create app directory:

   ```bash
   sudo mkdir -p /opt/apps/traveldesk
   sudo chown -R deploy:deploy /opt/apps/traveldesk
   ```

### Step 7 — First deploy on the VM

1. Place deployment files on the VM (clone repo or copy `docker-compose.prod.yml`).
2. Create `/opt/apps/traveldesk/.env` from `.env.example` and fill real values:

   ```bash
   cp .env.example .env
   chmod 600 .env
   ```

3. Log in to Docker Hub (needed for private repos; recommended for authenticated pulls):

   ```bash
   docker login -u <dockerhub-username>
   ```

4. Pull and start:

   ```bash
   cd /opt/apps/traveldesk
   docker compose -f docker-compose.prod.yml pull
   docker compose -f docker-compose.prod.yml up -d
   docker compose -f docker-compose.prod.yml ps
   ```

5. Verify:

   ```bash
   curl -fsS http://127.0.0.1:8000/health
   curl -fsS -o /dev/null -w "%{http_code}\n" http://127.0.0.1:3000/
   docker compose -f docker-compose.prod.yml logs --tail=100 api web
   ```

6. For browser testing before public ingress, use an SSH tunnel:

   ```bash
   ssh -L 3000:127.0.0.1:3000 -L 8000:127.0.0.1:8000 <user>@<vm-ip>
   ```

### Step 8 — Enable automatic deploys

1. Confirm the GitHub Actions `deploy.yml` secrets/variables are set.
2. Push/merge to `main`.
3. Watch the workflow run in GitHub Actions.
4. Confirm the VM picked up the new images (`docker compose ... ps`, logs, health checks).

---

## 4. Multi-Project Deployment on One Oracle Free VM

This is the key operating model when several projects share the same VM.

### 4.1 Use one shared reverse proxy

- Run **one** ingress/proxy container for the whole VM (Traefik, Nginx Proxy Manager, or Caddy). Pick one at the VM level.
- The proxy owns public ports **80/443** only.
- Route by hostname/subdomain to each app (e.g. `traveldesk.example.com` -> web, `api-traveldesk.example.com` -> API).
- This repo intentionally defers Caddy/ingress config; select and document the VM-level ingress before public exposure.

### 4.2 Isolate each project

- One directory per project: `/opt/apps/<project>/`.
- One `.env` per project (`chmod 600`), never shared.
- Unique Compose project name (`name:`) per app.
- Unique container/image names and labels.
- Keep app-internal Compose networks private.

### 4.3 Avoid port conflicts

- Prefer **no host port publishing** for app services; expose them only on a shared Docker network to the reverse proxy.
- If host ports are needed temporarily, bind to `127.0.0.1` and assign unique ports per project:

  | Project | API (localhost) | Web (localhost) |
  |---|---:|---:|
  | traveldesk | 8000 | 3000 |
  | project-2 | 8001 | 3001 |
  | project-3 | 8002 | 3002 |

### 4.4 Shared Docker network for ingress

Create once:

```bash
docker network create proxy
```

Attach the reverse proxy and each app's front-facing service to `proxy`. Keep DB/internal traffic on app-specific networks.

### 4.5 Resource limits (important on free tier)

Prevent one app from exhausting the VM:

```yaml
services:
  api:
    cpus: "0.75"
    mem_limit: 768m
  web:
    cpus: "0.50"
    mem_limit: 512m
```

Tune using:

```bash
docker stats --no-stream
```

Also consider log rotation on every service:

```yaml
logging:
  driver: json-file
  options:
    max-size: "10m"
    max-file: "3"
```

### 4.6 Operational guardrails

- **Single API worker for TravelDesk**: active planning jobs are in-memory; do not scale API replicas.
- **External state**: keep Postgres external (Neon) unless you have a clear reason to self-host.
- **Disk hygiene**: `docker image prune -f` after deploys; monitor `docker system df`.
- **Monitoring**: OCI Monitoring alarms + `docker stats`; watch CPU/memory/disk.
- **OCI idle reclaim**: Always Free instances can be reclaimed if underutilized over time. Monitor 7-day utilization and keep legitimate workload/health checks appropriate (see `DEPLOYMENT.md`).
- **Security**: only 80/443 public; keep SSH restricted; never expose DB or internal app ports.
- **Docker Hub rate limits**: authenticate pulls on the VM and avoid unnecessary pull loops, especially when multiple projects share the same host.

---

## 5. Production Ingress / DNS Checklist

Before public use:

1. Pick the VM-level reverse proxy (Caddy/Traefik/Nginx Proxy Manager).
2. Point DNS records to the VM.
3. Configure TLS (Let's Encrypt or equivalent).
4. Route frontend domain -> `web:3000`, API domain -> `api:8000`.
5. Update runtime/build config:
   - `NEXT_PUBLIC_API_BASE_URL=https://api.<domain>` (rebuild web image)
   - `ALLOWED_ORIGINS=["https://<frontend-domain>"]`
   - `CLERK_AUTHORIZED_PARTIES=https://<frontend-domain>`
   - `CLERK_JWKS_URL`, `CLERK_ISSUER`, optional `CLERK_AUDIENCE`
   - Clerk dashboard origins/redirect URLs
6. Open only `80/443` in OCI security list + `ufw`.
7. Verify:

   ```bash
   curl -fsS https://api.<domain>/health
   ```

   Then test sign-in and plan creation in the browser.

---

## 6. Rollback and Operations

### Rollback
- Redeploy a previous image tag/SHA:
  ```bash
  export IMAGE_TAG=<git-sha>
  docker compose -f docker-compose.prod.yml pull
  docker compose -f docker-compose.prod.yml up -d
  ```
- Or add a `workflow_dispatch` input for `image_tag` in the deploy workflow.

### Common commands

```bash
# Status
docker compose -f docker-compose.prod.yml ps

# Logs
docker compose -f docker-compose.prod.yml logs -f api web

# Restart one service
docker compose -f docker-compose.prod.yml restart api

# Update (manual)
docker compose -f docker-compose.prod.yml pull
docker compose -f docker-compose.prod.yml up -d --remove-orphans

# Resource usage
docker stats --no-stream
docker system df
```

---

## 7. Quick Checklist

- [ ] CI workflow passes on PRs.
- [ ] CD workflow builds `linux/arm64` images and pushes to Docker Hub.
- [ ] OCI VM has Docker/Compose, deploy user, firewall rules, and `/opt/apps/traveldesk/.env` (`chmod 600`).
- [ ] Prod compose uses pullable Docker Hub image tags and a unique project name.
- [ ] App ports are not publicly exposed; only proxy ports are public.
- [ ] `NEXT_PUBLIC_*` web build args are set correctly for the target environment.
- [ ] Clerk and CORS origin settings match the real frontend domain.
- [ ] Health checks pass after deploy.
- [ ] Resource limits and log rotation are configured.
- [ ] Shared reverse proxy/TLS plan is in place before public launch.
