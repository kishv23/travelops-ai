# Deployment Runbook

TravelOps AI is split into two deployable units:

| Unit        | Technology                         | Where it runs                          |
| ----------- | ---------------------------------- | -------------------------------------- |
| **Frontend**| Vite + React SPA (static bundle)   | **Vercel** → `https://travellingops.vercel.app` |
| **Backend** | FastAPI + Postgres + Redis + Qdrant + Neo4j + Prometheus + Grafana (Docker Compose) | Your machine / a container host, exposed over HTTPS |

> Vercel is serverless and cannot run the multi-container backend. The frontend
> is served by Vercel and **proxies API traffic to the backend** via the
> rewrites in [`vercel.json`](./vercel.json).

---

## 1. Push to GitHub

The repository is fully initialised locally with a complete commit history.

```bash
cd TravelOps_AI-master           # the project root (contains .git)

# Point at the repo you created on github.com (HTTPS)
git remote add origin https://github.com/<you>/<repo>.git
git branch -M main
git push -u origin main
git push origin --tags            # publishes the v1.0.0 / v2.0.0 tags
```

Authentication uses your normal GitHub credentials (browser-based device login,
a Personal Access Token, or SSH). Nothing in the repo contains secrets.

After the first push, enable on GitHub:
- **Settings → Branches →** protect `main` (require PR + passing checks).
- **Settings → Actions →** allow workflows (CI runs automatically).
- Replace `@OWNER` in [`.github/CODEOWNERS`](./.github/CODEOWNERS) with your handle.

---

## 2. Expose the backend over HTTPS (cloudflared tunnel)

The chosen setup keeps the Docker backend on your machine and publishes it with
Cloudflare Tunnel.

```bash
# Start the full stack + public tunnel
docker compose --profile public up -d

# Find the public backend URL printed by the tunnel container
docker compose logs tunnel | grep -Eo 'https://[a-z0-9-]+\.trycloudflare\.com'
```

Copy that `https://<name>.trycloudflare.com` URL — it is your **backend URL**.

> The free `trycloudflare.com` URL changes every restart. For a stable URL, use
> a **named tunnel** (`cloudflared tunnel create travelops`) bound to a domain,
> or host the backend on a container platform (see §4).

---

## 3. Deploy the frontend to Vercel

1. On [vercel.com](https://vercel.com) → **Add New → Project** → import the
   GitHub repo you just pushed.
2. Vercel reads [`vercel.json`](./vercel.json) automatically:
   - Build command: `cd frontend && npm install && npm run build`
   - Output directory: `frontend/dist`
3. In [`vercel.json`](./vercel.json), replace every `REPLACE-WITH-BACKEND-URL`
   with your backend host (the cloudflared URL from §2, **without** the scheme
   duplicated), commit, and push. Vercel redeploys on push.
4. Under the Vercel project **Settings → Domains**, confirm the project is
   attached to `travellingops.vercel.app`.

The site then loads at `https://travellingops.vercel.app` and all `/api`,
`/health`, `/docs` requests are transparently proxied to your backend.

### Quick sanity check
```bash
curl -s https://travellingops.vercel.app/health         # -> backend health JSON
curl -s https://travellingops.vercel.app/ | head        # -> SPA HTML
```

---

## 4. Optional: host the backend on a container platform

For an always-on public URL (no laptop required), deploy the backend stack to a
Docker-friendly host and point `vercel.json` at it instead of the tunnel:

- **Render** — one web service from `infrastructure/docker/backend.Dockerfile`
  plus managed Postgres/Redis add-ons.
- **Railway / Fly.io** — `docker compose` style multi-service deploy.
- **A VM** (EC2/DO) — `docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d`
  behind Caddy/Traefik for TLS.

Versioned images are published to GHCR on every tag by
[`.github/workflows/release.yml`](./.github/workflows/release.yml):
`ghcr.io/<you>/<repo>-backend:<version>`.

---

## 5. CI/CD overview

| Workflow            | Trigger                 | Purpose                                            |
| ------------------- | ----------------------- | -------------------------------------------------- |
| `ci.yml`            | push / PR               | Ruff, mypy, pytest (3.11/3.12), AI-eval gate, frontend build, Docker build & Compose validation |
| `commitlint.yml`    | PR                      | Enforce Conventional Commits                       |
| `codeql.yml`        | push / PR / weekly      | Static security analysis (Python + TS)             |
| `trivy.yml`         | push / PR / weekly      | Dependency, secret & IaC vulnerability scanning    |
| `release.yml`       | tag `v*.*.*`            | Multi-arch image build + push to GHCR, draft release|
