# ==============================================================================
# TravelOps AI — developer command surface
# ==============================================================================
.DEFAULT_GOAL := help
COMPOSE       := docker compose
COMPOSE_PROD  := docker compose -f docker-compose.yml -f docker-compose.prod.yml

.PHONY: help setup test lint format typecheck \
        up down logs ps restart prod-up prod-down \
        build config scan migrate seed clean frontend-build

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | \
	 awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

# ---- Local developer workflow ------------------------------------------------
setup: ## Install backend + dev deps and pre-commit hooks
	python -m pip install --upgrade pip
	python -m pip install -e ".[dev,ml,rag,agents]"
	pre-commit install

test: ## Run backend test suite with coverage
	pytest backend/tests -v --cov=backend/app --cov-report=term-missing

lint: ## Ruff + mypy static checks
	ruff check backend/
	mypy backend/app

typecheck: ## Frontend TypeScript typecheck
	cd frontend && npm run build

format: ## Auto-format and fix
	ruff format backend/
	ruff check --fix backend/

frontend-build: ## Produce the production SPA bundle (frontend/dist)
	cd frontend && npm ci && npm run build

# ---- Docker (development) ----------------------------------------------------
up: ## Start full dev stack (hot-reload) in the background
	$(COMPOSE) up -d --build

down: ## Stop the dev stack
	$(COMPOSE) down

logs: ## Tail logs for all services (make logs s=backend for one)
	$(COMPOSE) logs -f $(s)

ps: ## Show running containers and health
	$(COMPOSE) ps

restart: ## Rebuild and restart one service (make restart s=backend)
	$(COMPOSE) up -d --build $(s)

# ---- Docker (production) -----------------------------------------------------
prod-up: ## Start the hardened production stack
	$(COMPOSE_PROD) up -d --build

prod-down: ## Stop the production stack
	$(COMPOSE_PROD) down

build: ## Build both images without starting them
	$(COMPOSE) build

config: ## Render & validate the merged Compose configuration
	$(COMPOSE) config

# ---- Data & migrations -------------------------------------------------------
migrate: ## Apply Alembic database migrations inside the backend container
	$(COMPOSE) exec backend alembic upgrade head

seed: ## Seed the database with demo data
	$(COMPOSE) exec backend python scripts/seed_database.py

# ---- Security ----------------------------------------------------------------
scan: ## Scan the repo for vulns, secrets and IaC misconfig (needs trivy)
	trivy fs --scanners vuln,secret,misconfig --severity CRITICAL,HIGH .

# ---- Housekeeping ------------------------------------------------------------
clean: ## Remove Python / tooling caches
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name ".pytest_cache" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name ".ruff_cache" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name ".mypy_cache" -exec rm -rf {} + 2>/dev/null || true
