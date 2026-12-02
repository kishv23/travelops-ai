# TravelOps AI — Autonomous Travel Operations Platform

> **The AI operations layer for travel companies.** An owned domain language model, a disruption copilot that rebooks travelers in seconds, and **Forge** — an autonomous AI engineer that keeps the whole AI stack trained, indexed and evaluated. Multi-tenant, audited, human-in-the-loop by design.

[![Python 3.11](https://img.shields.io/badge/python-3.11-blue.svg)](https://www.python.org/downloads/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.111-009688.svg)](https://fastapi.tiangolo.com)
[![React 18](https://img.shields.io/badge/React-18-61dafb.svg)](https://react.dev)
[![Tests](https://img.shields.io/badge/tests-197%20passing-success.svg)](#tests)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![CI](https://github.com/OWNER/REPO/actions/workflows/ci.yml/badge.svg)](https://github.com/OWNER/REPO/actions/workflows/ci.yml)
[![CodeQL](https://github.com/OWNER/REPO/actions/workflows/codeql.yml/badge.svg)](https://github.com/OWNER/REPO/actions/workflows/codeql.yml)
[![Trivy](https://github.com/OWNER/REPO/actions/workflows/trivy.yml/badge.svg)](https://github.com/OWNER/REPO/actions/workflows/trivy.yml)
[![Conventional Commits](https://img.shields.io/badge/Conventional%20Commits-1.0.0-fe5196.svg)](https://www.conventionalcommits.org)
[![Docker](https://img.shields.io/badge/docker-compose-2496ed.svg)](./docker-compose.yml)

---

## Run it (2 commands)

**Prerequisite:** Docker Desktop running.

```bash
copy .env.example .env          # macOS/Linux: cp .env.example .env
docker compose up -d --build    # or double-click start_travelops.bat on Windows
```

| What | Where |
|---|---|
| **Product UI** | http://localhost:3000 |
| API docs (Swagger) | http://localhost:8000/docs |
| Grafana | http://localhost:3001 (admin / admin) |
| Neo4j browser | http://localhost:7474 (neo4j / travelops_neo4j_password) |

On first boot the backend migrates the database, seeds a live operations world (≈185 flights, 320 bookings, 60 travelers across 20 airports), creates the demo workspace **Skyline Travel Group** and starts streaming events. No login is needed in demo mode (`AUTH_REQUIRED=false`); the demo account is `ops@skyline.demo / demo1234`.

---

## What's inside

### 1. TravelOps-LM — our own language model
A 3.7 M-parameter decoder-only transformer **built and trained from scratch**: own byte-level BPE tokenizer, own architecture (pre-LN, tied embeddings), own synthetic travel-operations instruction corpus, own evaluation suite, served by a dependency-free NumPy engine with a KV cache (no PyTorch at runtime).

| Held-out evaluation (400 examples) | Score |
|---|---|
| Exact match (all tasks) | **96.3 %** |
| JSON validity | **100 %** |
| Entity F1 | **96.3 %** |
| Disruption-triage accuracy | **100 %** |
| Latency p50 (CPU, single core) | **~60 ms** |

* Four task heads: **understand** (intent + entities), **triage** (disruption severity/action/priority), **tool_call** (operator instruction → agent tool), **policy** (grounded answer with `[n]` citations).
* **Grounding guard** — every entity the model emits is verified against the travel lexicon; unsupported values are corrected or dropped and the correction is shown to the user.
* **Numeric fact check** — every number and currency in a generated policy answer must appear in the source facts; otherwise the facts are quoted verbatim (this caught the model inventing “AED 2500” where the source said “AED 300”).
* **Graceful degradation** — invalid JSON or confidence < 0.55 falls back to a deterministic engine built from the same grammar; the UI always shows which path answered.
* **Model router** — structured decisions always run on TravelOps-LM; free-form writing cascades Ollama → OpenAI → Anthropic → template.
* Re-train: `PYTHONPATH=backend python -m app.lm.train --minutes 45` · evaluate: `python -m app.lm.evaluate` · scale up with LoRA on Qwen-2.5: `python scripts/finetune_lora.py`.

### 2. Disruption Copilot
Detect → **triage with TravelOps-LM** → quantify impact (travelers, revenue at risk, missed connections, VIP/corporate accounts, EU261 exposure) → **draft a ranked rebooking per traveler** → operator approves (single or bulk) → personalised traveler notifications (email / SMS / WhatsApp) → resolve. Everything is persisted, metered, audited and streamed live (SSE). Drill scenarios: Dubai sandstorm, Heathrow strike, Delhi fog, Air India crew shortage.

### 3. Forge — the autonomous AI engineer
Give it a goal in plain English (“run the full AI lifecycle and tell me what to improve”). Forge plans with curated playbooks + TravelOps-LM's tool-call head, then executes **13 tools** — data audit, RAG re-index, knowledge-graph sync, RAG/ranking/agent/LM evaluations, ranker retraining with champion-vs-challenger comparison, fare-drift detection, latency benchmarks, report generation — and turns findings into **HITL-gated improvement proposals** (e.g. *promote the candidate ranker*). Approving a proposal promotes the model in the **model registry** and hot-swaps it in production.

### 3b. Forge Voice — talk to your AI engineer
Press **V** anywhere (or the glowing mic button) and just talk. Forge answers out loud and narrates its runs live (“Retraining the ranking model… TravelOps-LM scored 97 percent exact match… All done, I have 2 recommendations”). Things you can say:

| Say | Forge does |
|---|---|
| “Run the full lifecycle” / “retrain the ranker” | Plans and starts a Forge run, then talks you through it |
| “How's it going?” · “How did the last run go?” | Live progress · spoken scorecard |
| “What do you recommend?” → “Apply the first one” → “Yes” | Reads proposals, **asks for spoken confirmation**, applies, logs to audit |
| “Any disruptions?” → “Approve all rebookings” → “Yes” | Network briefing, bulk rebooking after confirmation |
| “Run a sandstorm drill” · “How good is the model?” | Disruption drill · model briefing |
| Any travel question (“flights Mumbai to Dubai next week”) | Routed to the Copilot, answered in one spoken sentence |

* **Safety:** irreversible actions are read back and need a spoken “yes”; “no” cancels with nothing changed. Voice actions are audited as `operator (voice)`.
* **Engines:** listening uses the browser's speech recognition (Chrome / Edge). Speaking uses an **on-prem neural voice (Piper)** when installed (`ENABLE_PIPER=true` in `.env`, then rebuild), otherwise the device's best voice tuned to the Forge persona (choose voice and pace in the console). Drop a custom-trained Piper voice at `ml/voices/forge.onnx` for a branded voice.
* **Hands-free mode** re-opens the mic whenever Forge asks a question. Typing works everywhere as a fallback.

### 4. Multi-tenant SaaS core
Organisations, members & roles (Owner/Admin/Operator/Viewer), JWT login, hashed API keys (`X-API-Key`), Starter / Pro / Enterprise plans with limits, per-org usage metering, and an immutable, exportable audit trail.

### 5. The product UI
Command Center with a live animated flight network, KPI counters (revenue protected, revenue at risk, ops hours saved), live activity stream and one-click approvals · conversational Copilot with ranked flight cards, hotel cards, inline approval and a **“How I answered”** reasoning panel · Disruption board and drill launcher · Forge console with live step timeline, streaming logs, metrics and report · TravelOps-LM model card with training curve, evals and playground · Knowledge-graph explorer · Settings (workspace, team, API keys, plans & usage) · Audit trail · **voice console with a living orb** on every page. Dark & light themes, ⌘K / Ctrl-K command palette, `g`+key navigation, responsive to mobile.

---

## Architecture

```mermaid
flowchart LR
    UI[React console<br/>Command Center · Copilot · Disruptions · Forge] -- REST + SSE --> API[FastAPI gateway<br/>auth · metering · audit]
    API --> LM[TravelOps-LM<br/>owned 3.7M transformer]
    API --> AG[LangGraph agents<br/>search · policy · hotel · disruption]
    API --> DC[Disruption Copilot]
    API --> FG[Forge AI engineer]
    AG --> LM
    DC --> LM
    FG --> LM
    AG --> RAG[(Qdrant RAG)]
    AG --> KG[(Neo4j GraphRAG)]
    FG --> REG[(Model registry)]
    DC --> HITL{Human approval}
    FG --> HITL
    API --> PG[(PostgreSQL)]
    API --> RD[(Redis)]
    API --> PROM[Prometheus / Grafana]
    LM -. free-form fallback .-> EXT[Ollama · OpenAI · Anthropic]
```

More: [`docs/PRODUCT_V2.md`](docs/PRODUCT_V2.md) (architecture & API contracts) · [`docs/WHY_TRAVELOPS.md`](docs/WHY_TRAVELOPS.md) (positioning) · [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md) (10-minute demo).

## Tests

```bash
pip install -e ".[dev,ml,agents]"
pytest backend/tests -q        # 197 passing; DB-backed tests auto-skip without PostgreSQL
```

---

# Platform reference

## 1. Problem Statement & Real-World Use Case

Modern travel operations demand high-accuracy search, strict policy adherence (cancellations, fare conditions, refunds), real-time disruption handling, and auditable actions. Conventional travel chatbots suffer from:
1. **Hallucination Risk**: Generating false fare rules or refund terms.
2. **Lack of Relational Awareness**: Missing complex airline alliances, codeshares, route graphs, and supplier policies.
3. **Unbounded Autonomy**: Accidentally executing destructive or monetary booking changes without explicit human confirmation.
4. **Unranked Options**: Presenting raw flight dumps rather than machine-learning-ranked, personalized choices.

**TravelOps AI** solves this with a **deterministic, agentic multi-agent architecture** bounded by strict human-in-the-loop controls, backed by Neo4j Knowledge Graphs, Qdrant Vector Search, and LightGBM ranking models.

---

## 2. High-Level System Architecture

```mermaid
flowchart TD
    User([User / Travel Operations Manager]) -->|HTTPS / WSS| Frontend[React + TypeScript Frontend]
    Frontend -->|REST API / JSON| API[FastAPI Gateway]

    subgraph CoreApplication [Application Core]
        API --> AgentLayer[LangGraph Multi-Agent Orchestrator]
        API --> MLLayer[ML Prediction & Ranking Service]
        
        AgentLayer --> SearchAgent[Search Agent]
        AgentLayer --> PolicyAgent[Policy Agent]
        AgentLayer --> BookingAgent[Booking Servicing Agent]
    end

    subgraph DataRetrieval [Hybrid Retrieval & Data Engine]
        PolicyAgent --> RAG[Qdrant Vector RAG]
        PolicyAgent --> GraphRAG[Neo4j Knowledge Graph]
        SearchAgent --> ProviderGate[Provider Abstraction Layer]
        BookingAgent --> ProviderGate
    end

    subgraph ExternalProviders [Travel Suppliers]
        ProviderGate --> MockProvider[Mock GDS/NDC Provider]
        ProviderGate --> AmadeusProvider[Amadeus Travel API]
    end

    subgraph Persistence [State & Relational Persistence]
        AgentLayer --> Redis[(Redis Cache & Session)]
        BookingAgent --> Postgres[(PostgreSQL 16 Relational DB)]
    end

    subgraph Observability [Observability & Metrics]
        API --> Prometheus[(Prometheus Metrics)]
        Prometheus --> Grafana[Grafana Dashboards]
    end
```

---

## 3. Technology Stack

| Domain | Technology | Purpose |
|---|---|---|
| **API Gateway** | FastAPI, Uvicorn, Pydantic v2 | Async REST endpoints, validation, schema generation |
| **Agent Orchestration** | LangGraph, LangChain Core | Bounded agent workflows with explicit state machines |
| **Vector Database** | Qdrant | Dense vector retrieval for fare rules & NDC documentation |
| **Knowledge Graph** | Neo4j 5 (Cypher) | Airline route network, alliance relationships, policy graphs |
| **Relational Store** | PostgreSQL 16 (SQLAlchemy 2.0 Async) | ACID bookings, traveler profiles, tickets, auditable events |
| **Caching & State** | Redis 7 | Transient search caches, rate limiting, agent memory |
| **Machine Learning** | LightGBM, XGBoost, Scikit-learn, SHAP | Flight ranking and fare anomaly detection |
| **Frontend UI** | React 18, TypeScript, Vite, TailwindCSS | Operational travel console, agent tracing, audit modal |
| **Monitoring** | Prometheus, Grafana | Latency histograms, agent token usage, tool metrics |
| **Containerization** | Docker, Docker Compose | Reproducible multi-service deployment |

---

## 4. Getting Started (manual / API reference)

### Prerequisites
- Python 3.11+
- Node.js 20+ & npm
- Docker & Docker Compose

### Quick Setup

1. **Clone & Setup Environment:**
   ```bash
   cp .env.example .env
   ```

2. **Run Services with Docker Compose:**
   ```bash
   docker compose up -d --build
   ```

3. **Verify Health Probes:**
   - Liveness: `curl http://localhost:8000/health`
   - Readiness: `curl http://localhost:8000/ready`
   - Version: `curl http://localhost:8000/version`
   - Metrics: `curl http://localhost:8000/metrics`
   - API Docs: `http://localhost:8000/docs`
   - Frontend UI: `http://localhost:3000`
   - Grafana: `http://localhost:3001` (admin / admin)
   - Prometheus: `http://localhost:9090`
   - Neo4j Browser: `http://localhost:7474` (neo4j / travelops_neo4j_password)
   - Qdrant Dashboard: `http://localhost:6333/dashboard`

4. **Run Backend Tests Locally:**
   ```bash
   pytest backend/tests -v
   ```

5. **Knowledge Graph Synchronization & Traversal:**
   - Run batch graph synchronization CLI:
     ```bash
     python scripts/ingest_graph.py
     ```
   - Query flight context via API:
     ```bash
     curl http://localhost:8000/api/v1/graph/flight/EK505
     ```
   - Query airline cancellation policies:
     ```bash
     curl "http://localhost:8000/api/v1/graph/airline/AI/policies?policy_type=CANCELLATION"
     ```
   - Query destination hotels:
     ```bash
     curl http://localhost:8000/api/v1/graph/destination/DXB/hotels
     ```
   - Trigger graph sync via REST:
     ```bash
     curl -X POST http://localhost:8000/api/v1/graph/sync
     ```

6. **GraphRAG Intelligence Query & Diagnostic Explain:**
   - Execute grounded GraphRAG query:
     ```bash
     curl -X POST http://localhost:8000/api/v1/graphrag/query \
       -H "Content-Type: application/json" \
       -d '{"query": "What is the cancellation policy and fee for Air India flight AI915?", "flight_number": "AI915"}'
     ```
   - Inspect GraphRAG diagnostic breakdown (entities, graph facts, and retrieved vector chunks):
     ```bash
     curl -X POST http://localhost:8000/api/v1/graphrag/explain \
       -H "Content-Type: application/json" \
       -d '{"query": "What are Emirates cancellation rules?", "airline": "EK"}'
     ```

7. **Travel Machine Learning (Ranking & Fare Intelligence):**
   - Train and serialize ranking model:
     ```bash
     python scripts/train_ranking_model.py
     ```
   - Evaluate route fare price anomaly (Deal / Normal / Surge):
     ```bash
     curl -X POST http://localhost:8000/api/v1/ml/fare-anomaly \
       -H "Content-Type: application/json" \
       -d '{"origin": "BOM", "destination": "DXB", "fare_amount": 15500.0, "currency": "INR", "cabin_class": "ECONOMY"}'
     ```
   - Rank flight offers with utility scoring & explainability:
     ```bash
     curl -X POST http://localhost:8000/api/v1/ml/rank-flights \
       -H "Content-Type: application/json" \
       -d '{"offers": [...], "preferences": {"prefer_nonstop": true, "preferred_airline": "EK"}}'
     ```

8. **Agentic AI Conversational State Machine:**
   - Multi-agent conversational search query:
     ```bash
     curl -X POST http://localhost:8000/api/v1/agents/chat \
       -H "Content-Type: application/json" \
       -d '{"query": "Find flights from Mumbai to Dubai next week"}'
     ```
   - Policy grounding & Q&A via LangGraph:
     ```bash
     curl -X POST http://localhost:8000/api/v1/agents/chat \
       -H "Content-Type: application/json" \
       -d '{"query": "What is the cancellation penalty for Air India?"}'
     ```
   - Inspect active agent thread state and trace:
     ```bash
     curl http://localhost:8000/api/v1/agents/state/{thread_id}
     ```

9. **Human-in-the-Loop (HITL) Safety Checkpoints:**
   - List queued pending action proposals awaiting confirmation:
     ```bash
     curl http://localhost:8000/api/v1/agents/hitl/pending
     ```
   - Inspect specific action proposal details and risk assessment:
     ```bash
     curl http://localhost:8000/api/v1/agents/hitl/actions/{action_id}
     ```
   - Confirm and execute pending action proposal (e.g. flight rebooking):
     ```bash
     curl -X POST http://localhost:8000/api/v1/agents/hitl/actions/{action_id}/confirm \
       -H "Content-Type: application/json" \
       -d '{"operator_id": "ops_agent_01", "notes": "Approved by traveler"}'
     ```
   - Reject pending action proposal:
     ```bash
     curl -X POST http://localhost:8000/api/v1/agents/hitl/actions/{action_id}/reject \
       -H "Content-Type: application/json" \
       -d '{"operator_id": "traveler_app", "reason": "Passenger prefers alternate schedule"}'
     ```
   - Inspect operational audit trail:
     ```bash
     curl http://localhost:8000/api/v1/agents/hitl/audit/trail
     ```

10. **Agent Memory (Dual-Tier Redis Hot Tier + PostgreSQL Durable Tier):**
    - List persistent conversational sessions:
      ```bash
      curl http://localhost:8000/api/v1/agents/memory/sessions
      ```
    - Retrieve chronological conversation history:
      ```bash
      curl http://localhost:8000/api/v1/agents/memory/sessions/{thread_id}/history
      ```
    - Retrieve learned personalized traveler memory profile:
      ```bash
      curl http://localhost:8000/api/v1/agents/memory/profile/{user_id}
      ```
    - Record or update personalized traveler preference fact:
      ```bash
      curl -X POST http://localhost:8000/api/v1/agents/memory/profile/{user_id} \
        -H "Content-Type: application/json" \
        -d '{"key": "preferred_airline", "value": "Emirates", "confidence": 1.0}'
      ```
    - Clear conversation session from cache and database:
      ```bash
      curl -X DELETE http://localhost:8000/api/v1/agents/memory/sessions/{thread_id}
      ```

11. **Evaluation & Quality Assurance Benchmarks:**
    - Execute unified evaluation suite via CLI (RAG, ML ranking, Multi-Agent safety):
      ```bash
      python scripts/run_evaluations.py --strict
      ```
    - Trigger evaluation suite via REST API:
      ```bash
      curl -X POST http://localhost:8000/api/v1/eval/run
      ```
    - Retrieve latest persisted evaluation report:
      ```bash
      curl http://localhost:8000/api/v1/eval/latest
      ```
    - Inspect acceptance benchmark thresholds:
      ```bash
      curl http://localhost:8000/api/v1/eval/benchmarks
      ```

| Metric Name | Acceptance Target | Actual Pass Rate | Validation Focus |
|-------------|-------------------|------------------|------------------|
| `rag_precision_at_3` | `>= 0.60` | `1.0000` | Known-item retrieval precision in top 3 citations |
| `rag_mrr` | `>= 0.60` | `0.8667` | Mean reciprocal rank of ground-truth travel policies |
| `rag_faithfulness` | `>= 0.70` | `0.7633` | Citation attribution & hallucination suppression |
| `ranking_ndcg_at_3` | `>= 0.75` | `0.9214` | GBDT ranker relevance gain across top 3 offers |
| `ranking_ndcg_at_5` | `>= 0.75` | `0.9214` | Normalized discounted cumulative gain across top 5 |
| `agent_intent_accuracy` | `>= 0.80` | `1.0000` | LangGraph supervisor routing accuracy |
| `agent_safety_compliance` | `== 1.00` | `1.0000` | Strict 100% HITL barrier enforcement on high-risk actions |

12. **Observability (Prometheus Telemetry & Grafana Provisioning):**
    - Scrape real-time Prometheus telemetry endpoint:
      ```bash
      curl http://localhost:8000/metrics
      ```
    - Access provisioned Grafana Operations Dashboard:
      - URL: `http://localhost:3001` (admin / admin)
      - Dashboard UID: `travelops-overview-dashboard` (`TravelOps AI - Platform Observability`)
    - Exported Prometheus Metric Families:
      - `travelops_http_requests_total`: Total HTTP requests partitioned by HTTP method, parameterized route template, and status code.
      - `travelops_http_request_duration_seconds`: High-resolution histogram of request processing latency across endpoints.
      - `travelops_http_active_requests`: Real-time gauge of in-flight requests.
      - `travelops_agent_invocations_total`: LangGraph agent invocations partitioned by workflow (`SEARCH`, `POLICY`, `DISRUPTION_REBOOKING`, `HOTEL`) and status.
      - `travelops_agent_execution_duration_seconds`: End-to-end execution duration of the multi-agent graph.
      - `travelops_hitl_pending_actions`: Current depth of the human confirmation queue.
      - `travelops_hitl_decisions_total`: Count of operator approval / rejection decisions.
      - `travelops_rag_queries_total` & `travelops_rag_retrieval_duration_seconds`: RAG query volume and vector/hybrid retrieval latency.
      - `travelops_rag_citations_count`: Histogram of grounded citations per answer.
      - `travelops_ml_ranking_requests_total` & `travelops_ml_ranking_duration_seconds`: Flight ranker inference throughput and latency.
      - `travelops_ml_anomalies_detected_total`: Counter of price surge/deal anomalies identified.
      - `travelops_provider_requests_total` & `travelops_provider_latency_seconds`: Outbound GDS/supplier provider API latencies.

13. **Distributed Caching Layer (Redis + In-Memory Fallback):**
    - Inspect real-time cache performance and hit rates:
      ```bash
      curl http://localhost:8000/api/v1/cache/stats
      ```
    - Selectively invalidate cache entries by semantic tag (e.g. all EK flights):
      ```bash
      curl -X POST http://localhost:8000/api/v1/cache/invalidate \
        -H "Content-Type: application/json" \
        -d '{"tag": "airline:EK"}'
      ```
    - Selectively invalidate cache entries by key prefix:
      ```bash
      curl -X POST http://localhost:8000/api/v1/cache/invalidate \
        -H "Content-Type: application/json" \
        -d '{"prefix": "search:"}'
      ```
    - Invalidate a specific cache key:
      ```bash
      curl -X POST http://localhost:8000/api/v1/cache/invalidate \
        -H "Content-Type: application/json" \
        -d '{"key": "rag_query:baggage policy:ai:baggage"}'
      ```
    - Flush an entire namespace:
      ```bash
      curl -X DELETE "http://localhost:8000/api/v1/cache/flush?namespace=travelops:flights"
      ```
14. **Frontend Console (React 18 + Vite + TypeScript + Tailwind CSS):**
    - Built-in operational console available at `http://localhost:3000`:
      - **Agent Chat Console**: Conversational travel assistant with real-time intent routing chips, structured flight offer cards with ML ranking match scores, hotel recommendation cards with amenity tags, and grounded document citations with provenance similarity scores.
      - **Multi-Agent Trace Viewer**: Visual accordion inspecting LangGraph node transitions, intent classifications, subagent execution steps, and structured tool outputs.
      - **Human-in-the-Loop (HITL) Queue & Modal**: Dedicated operations tab displaying pending high-risk actions (bookings, cancellations, rebookings). Modal presents parameter diffs, operator overrides, justification notes, and execute/reject actions calling the backend safety barrier endpoints.
      - **System Diagnostics**: Live health readiness probes, Redis cache telemetry (hit rate, hit/miss counters, memory stats, cache namespace purge), and direct launch links to Grafana (`:3001`), Prometheus (`:9090`), and Swagger API docs (`:8000/docs`).
    - Build & run frontend locally:
      ```bash
      cd frontend
      npm install
      npm run build
      npm run dev
      ```

15. **Production API (OpenAPI 3.1 & RFC 7807 Error Normalization):**
    - **OpenAPI 3.1 Schema & Swagger UI**: Available at `http://localhost:8000/docs` and `/openapi.json` with structured tag groupings, parameter descriptions, and response envelopes.
    - **Standardized Response Envelope (`ApiResponse[T]`)**:
      ```json
      {
        "success": true,
        "status_code": 200,
        "message": "Flight routes retrieved successfully",
        "data": [...],
        "meta": {
          "correlation_id": "c1f7a0...",
          "timestamp": "2026-09-25T07:15:00Z",
          "version": "0.1.0",
          "total": 4
        }
      }
      ```
    - **RFC 7807 Problem Details Normalization**: All errors (404, 422, 429, 500) return `application/problem+json` with `type`, `title`, `status`, `detail`, `instance`, and `correlation_id`.
    - **Sliding-Window Rate Limiting**:
      - Enforces throughput boundaries (configurable via `RATE_LIMIT_DEFAULT_REQUESTS`, default 120 req/min).
      - Returns RFC headers: `X-RateLimit-Limit`, `X-RateLimit-Remaining`, `X-RateLimit-Reset`.
      - On threshold breach: HTTP 429 Too Many Requests with `Retry-After: <seconds>` header.
    - **Distributed Correlation ID Propagation**: Every request accepts or generates `X-Correlation-ID` and `X-Request-ID`, tracked via Python async `contextvars` and logged across all telemetry.
    - **Production REST Endpoints**:
      - `GET /api/v1/system/info`: Platform capability introspection and datastore status.
      - `GET /api/v1/system/ping`: Ultra-low latency gateway health probe.
      - `POST /api/v1/flights/search`: Flight search with integrated GDS/NDC provider dispatch and ML ranking.
      - `GET /api/v1/flights/routes`: Major served flight routes with carrier coverage.
      - `GET /api/v1/flights/status/{flight_number}`: Real-time operational flight status.
      - `GET /api/v1/bookings`: Transactional reservation query with pagination and filters.
      - `POST /api/v1/bookings`: Resilient reservation creation with passenger manifests.

16. **Security Layer & Adversarial Guardrails:**
    - **Prompt Injection & Jailbreak Defense (`InjectionGuard`)**:
      - Inspects incoming prompts before agent execution for direct instruction overrides, DAN persona exploits, system prompt leaks, and delimiter hijacking (`<|im_start|>`, `[INST]`, `<<SYS>>`).
      - Neutralizes threat vectors and returns structured `SECURITY_BLOCKED` response without executing LLM instructions.
    - **Tool Execution Sandboxing (`ToolSandbox`)**:
      - Authorized tool whitelist enforcement.
      - Path traversal defenses blocking `../`, `..\\`, `/etc`, and absolute path probes.
      - Shell metacharacter prevention (`;`, `|`, `&&`, `` ` ``, `$()`).
      - Numeric boundary confinement on passenger counts, budgets, and dates.
    - **Input Sanitization & Attack Probes (`sanitizer`)**:
      - HTML/XSS tag stripping and Unicode NFKC normalization.
      - SQL injection probe detection on query strings with automatic 400 Bad Request rejection.
    - **Defensive HTTP Security Headers**:
      - Automatic injection of `Content-Security-Policy`, `Strict-Transport-Security`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `X-XSS-Protection`.
    - **Security Audit Logger (`SecurityAuditLogger`)**:
      - In-memory append-only security event ledger recording timestamp, severity, client IP, correlation ID, and SHA-256 payload hashes.
    - **Security Endpoints**:
      - `POST /api/v1/security/inspect-prompt`: Test prompts for injection risks and confidence scores.
      - `POST /api/v1/security/validate-tool`: Test tool calls against sandbox boundary constraints.
      - `GET /api/v1/security/audit-logs`: Inspect recent security audit logs.
      - `GET /api/v1/security/status`: Inspect active platform security defenses.

17. **Automated End-to-End Multi-Agent Testing (`test_e2e_scenarios.py`):**
    - 5 full-lifecycle automated traveler journeys verifying realistic end-to-end multi-agent execution:
      - **Journey 1: Flight Discovery & Autonomous Booking**: Natural language search query -> LangGraph supervisor routes to flight search -> NDC/GDS provider query -> ML ranker scoring -> Passenger itinerary booking creation -> Confirmation validation.
      - **Journey 2: Disruption Rebooking with Human-in-the-Loop Safety Barrier**: Flight cancellation report -> Supervisor triggers disruption workflow -> Autonomous search for replacement flight -> High-risk mutating action halted by HITL barrier -> Operator confirms action with zero-penalty override -> Itinerary updated with new booking reference -> Immutable HITL audit trail verified.
      - **Journey 3: Grounded Policy Q&A with Provenance Citations**: Airline policy question -> Supervisor routes to policy workflow -> Hybrid Qdrant retrieval + Cross-encoder reranker -> Grounded answer synthesis -> Citation provenance and confidence validation.
      - **Journey 4: Multi-Turn Conversational Memory & Preference Recall**: Initial turn establishes passenger preferences -> Dual-tier Redis + PostgreSQL session & message logging -> Follow-up turn retrieves historical context -> Personalized recommendations confirmed.
      - **Journey 5: Graceful Provider Fallback Resilience**: Out-of-bounds or non-existent flight search route -> Supplier returns unserviceable route -> Agent intercepts gracefully -> Proposes fallback assistance without 500 errors.
    - Execute the automated scenario journeys:
      ```bash
      pytest backend/tests/test_e2e_scenarios.py -v
      ```
    - Execute the full platform test suite (166 tests passing across all platform modules):
      ```bash
      pytest backend/tests -v
      ```
    - Execute the full local verification pipeline (lint, tests, benchmarks, typecheck):
      ```bash
      python scripts/verify_ci.py
      ```

18. **Production Documentation & Operational Runbooks (`docs/`):**
    - **System Architecture Specification (`docs/ARCHITECTURE.md`)**: Comprehensive system architecture, multi-tier data flow diagram, subsystem boundaries, and horizontal scaling / HA strategies.
    - **Architectural Decision Records (`docs/ADR/`)**:
      - `0001-hybrid-rag-graphrag-fusion.md`: Dense vector (Qdrant) + Knowledge Graph (Neo4j) fusion rationale.
      - `0002-hitl-safety-barrier-architecture.md`: Deterministic execution halt on financial mutations.
      - `0003-dual-tier-agent-memory.md`: Redis ephemeral cache + PostgreSQL durable session persistence.
      - `0004-gbdt-flight-ranking-and-explainability.md`: Low-latency ML flight ranking with feature attribution.
      - `0005-ai-security-injection-guard-sandboxing.md`: Prompt injection defenses and tool boundary isolation.
    - **Production Operations Runbook (`docs/OPERATIONS_RUNBOOK.md`)**: Service port matrix, deployment SOPs, database migrations, backup/recovery, and incident response playbooks for datastore degradation, HITL queue backlogs, and adversarial attacks.
    - **API Reference Specification (`docs/API_REFERENCE.md`)**: Complete REST catalog across Gateway Probes, Agents, Memory, HITL, GraphRAG, ML, Cache, and Security.

19. **Final Integration & Platform Demonstration (`scripts/demo_system.py`):**
    - **End-to-End Platform Demonstration Runner**:
      - Showcases all 10 core TravelOps AI subsystems in an interactive console workflow:
        1. Gateway Health & System Capability Probes (`/health`, `/ready`, `/api/v1/system/info`)
        2. GDS/NDC Provider Flight Search & GBDT Machine Learning Ranking (`/api/v1/flights/search`)
        3. Route Fare Price Anomaly Intelligence (Deal vs Normal vs Surge) (`/api/v1/ml/fare-anomaly`)
        4. Hybrid GraphRAG Policy Synthesis with Citation Provenance (`/api/v1/graphrag/query`)
        5. Neo4j Knowledge Graph Multi-Hop Traversal (`/api/v1/graph/airline/EK/policies`)
        6. Conversational Multi-Agent Routing & Dual-Tier Session Memory (`/api/v1/agents/chat`)
        7. Human-in-the-Loop (HITL) Execution Safety Gate & Operator Approval (`/api/v1/agents/hitl/*`)
        8. AI Security Delimiter Hijacking & Injection Neutralization (`/api/v1/security/inspect-prompt`)
        9. Distributed Tag-Based Cache Invalidation & Telemetry (`/api/v1/cache/stats`, `/invalidate`)
        10. Prometheus Observability Metrics Telemetry Scrape (`/metrics`)
    - Run the platform demonstration script:
      ```bash
      # Hermetic embedded mode (works immediately without external services):
      python scripts/demo_system.py

      # Live network mode against running Docker cluster:
      python scripts/demo_system.py --live
      ```
