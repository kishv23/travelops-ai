# Container Architecture

This document describes how TravelOps AI is packaged and run with Docker.

## Topology

```
                         ┌─────────────────────────────┐
  Browser  ── HTTPS ──▶  │  frontend (nginx :80)        │   static SPA + reverse proxy
                         └──────────────┬──────────────┘
                                        │  /api, /health, /docs
                         ┌──────────────▼──────────────┐
                         │  backend (uvicorn :8000)     │   FastAPI + LangGraph agents
                         └──┬────────┬────────┬────────┬┘
                   Postgres │  Redis  │ Qdrant │  Neo4j │   state, cache, vectors, graph
                         ┌──▼──┐  ┌──▼──┐  ┌──▼──┐  ┌──▼──┐
                         └─────┘  └─────┘  └─────┘  └─────┘
                         ┌─────────────────────────────┐
                         │ prometheus :9090 → grafana   │   metrics & dashboards
                         └─────────────────────────────┘
       (public profile)  cloudflared  ──▶ worldwide HTTPS to frontend
```

## Images

Both application images are **multi-stage** and **run as a non-root user**.

### `backend.Dockerfile`
- **builder stage** compiles wheels (`build-essential`, `libpq-dev`) and installs
  the project from `pyproject.toml`.
- **runner stage** starts from a clean `python:3.11-slim`, copies only the
  installed site-packages + app code, drops to the `travelops` system user, and
  declares a `HEALTHCHECK` against `/health`.
- Optional `ENABLE_PIPER` build arg bakes an on-prem neural voice into the image.
- OCI labels (`org.opencontainers.image.*`) are populated from CI build args.

### `frontend.Dockerfile`
- **builder stage** (`node:20-alpine`) runs `npm run build` → static assets.
- **runner stage** (`nginx:alpine`) serves `dist/` with a tuned `nginx.conf`
  and a `HEALTHCHECK` on `/`.

## Compose layering

| File                          | Role                                                       |
| ----------------------------- | ---------------------------------------------------------- |
| `docker-compose.yml`          | Base topology, healthchecks, volumes, `public` tunnel profile |
| `docker-compose.override.yml` | **Dev** (auto-applied): exposes datastore ports, backend `--reload`, Vite HMR |
| `docker-compose.prod.yml`     | **Prod** (explicit): CPU/memory limits, log rotation, restart policy |

```bash
make up         # dev:  docker compose up -d --build
make prod-up    # prod: docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d
make config     # render & validate the merged configuration
```

## Health & ordering

Every dependency defines a `healthcheck`; the backend `depends_on` each with
`condition: service_healthy`, so the API only starts once Postgres, Redis,
Qdrant and Neo4j are actually ready — not merely created.

## Security posture

- Non-root runtime users in both images.
- No secrets in images or layers; configuration is injected at runtime via `.env`.
- `.dockerignore` keeps the git history, caches, `node_modules`, models and
  `.env` out of the build context (smaller, safer images).
- Images and dependencies are scanned by Trivy in CI; base images are kept
  current by Dependabot.

## Supply chain

Tagging a release (`vX.Y.Z`) triggers `release.yml`, which builds **linux/amd64
+ linux/arm64** images with BuildKit layer caching and pushes them to GHCR:

```
ghcr.io/<owner>/<repo>-backend:X.Y.Z
ghcr.io/<owner>/<repo>-frontend:X.Y.Z
```
