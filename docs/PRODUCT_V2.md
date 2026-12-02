# TravelOps AI v2 — Product Architecture & API Contracts

> "The AI engineering platform for travel operations" — own language model, autonomous AI-engineering agent, real-time disruption copilot, multi-tenant SaaS.

## 1. Why customers buy this (positioning)

| Pain in travel ops today | TravelOps AI v2 answer |
|---|---|
| Generic chatbots hallucinate fare rules | **TravelOps-LM** — a domain language model we own end-to-end (tokenizer, weights, training data, evals) + grounded GraphRAG. Every answer cites graph facts and document chunks. |
| LLM API bills scale with every traveler query | Structured work (intent, entities, triage, tool-calls) runs on our 4M-param on-prem model at ~ms latency and zero API cost; a frontier model is only an optional fallback. |
| Disruptions handled by humans reading e-mails | **Disruption Copilot** — detects delays/cancellations, computes traveler & revenue impact, proposes rebookings, notifies travelers, and asks a human only for the irreversible step. |
| AI features rot: nobody retrains, re-indexes or re-evaluates | **Forge** — an autonomous AI-engineering agent that audits data, rebuilds indexes, retrains ranking models, runs evals, writes reports and proposes improvements under HITL. The platform maintains itself. |
| Enterprise buyers need tenancy, keys, metering, audit | **SaaS core** — organisations, roles, JWT + API keys, plan limits, usage metering, immutable audit trail. |
| Ops tools are ugly and nobody wants to open them | A UI people *want* to keep open: live command center, animated agent traces, graph explorer, command palette, delightful micro-interactions. |

## 2. Module map (backend `backend/app/`)

```
lm/           TravelOps-LM: tokenizer.py, model.py (numpy inference), torch_model.py (training),
              data_gen.py (synthetic instruction corpus), train.py, evaluate.py, service.py, router.py
forge/        AI Engineering Agent: tools.py (tool registry), planner.py, engine.py (executor + event bus),
              models.py (pydantic), service.py
disruptions/  Disruption Copilot: engine.py (detect/impact/propose), simulator.py, notifier.py, service.py
tenancy/      SaaS core: models.py (ORM), security.py (JWT/API keys/pw hashing), deps.py (principal),
              plans.py, metering.py (middleware), service.py
core/events.py In-process pub/sub event bus used for SSE streams (forge, disruptions, activity feed)
api/endpoints/ lm.py, forge.py, disruptions.py, tenancy.py, activity.py
```

## 3. Data model additions (Alembic `0003_saas_forge_disruptions`)

- `organizations(id, name, slug, plan, settings_json, created_at…)`
- `org_members(id, org_id, user_id, role[OWNER|ADMIN|OPERATOR|VIEWER])`
- `api_keys(id, org_id, name, prefix, hashed_key, scopes_json, last_used_at, revoked_at)`
- `audit_events(id, org_id, actor, actor_type, action, resource_type, resource_id, details_json, ip, created_at)`
- `usage_events(id, org_id, day, metric, count)`  (upserted counters)
- `disruption_events(id, org_id, flight_number, airline_code, origin, destination, scheduled_departure, event_type, severity, delay_minutes, status, source, impact_json, detected_at, resolved_at)`
- `rebooking_proposals(id, disruption_id, booking_reference, traveler_name, option_json, cost_delta, status, hitl_action_id)`
- `notifications(id, org_id, disruption_id, recipient, channel, subject, body, status, sent_at)`
- `forge_runs(id, org_id, goal, status, plan_json, steps_json, metrics_json, report_md, started_at, finished_at)`
- `model_registry(id, model_name, version, metrics_json, artifact_path, is_active, trained_at)`

## 4. API contracts (all under `/api/v1`, envelope `{success,status_code,message,data,meta}`)

### Tenancy
- `POST /auth/register {org_name,email,full_name,password}` → `{token, user, org}`
- `POST /auth/login {email,password}` → `{token,user,org}`
- `GET /auth/me` → principal (user, org, role, plan, limits)
- `GET /orgs/current`, `PATCH /orgs/current {name,settings}`
- `GET|POST /orgs/current/api-keys`, `DELETE /orgs/current/api-keys/{id}`
- `GET /orgs/current/members`, `POST /orgs/current/members {email,role}`
- `GET /plans` → plan catalogue; `POST /orgs/current/plan {plan}`
- `GET /usage?days=30` → daily metrics per category (agent_calls, lm_tokens, disruptions, forge_runs, api_requests) + plan limits
- `GET /audit?limit=50&cursor=` → audit events
- Auth: `Authorization: Bearer <jwt>` or `X-API-Key: tok_…`. When `AUTH_REQUIRED=false` (default for demo) unauthenticated callers act as the seeded **Demo org**.

### TravelOps-LM
- `GET /lm/model-card` → architecture, params, vocab, training data stats, eval metrics, version, provider chain
- `POST /lm/generate {prompt, task?, max_new_tokens?, temperature?}` → `{text, tokens, latency_ms, provider}`
- `POST /lm/understand {text}` → `{intent, confidence, entities{…}, workflow}` (structured head)
- `POST /lm/triage {event}` → disruption triage JSON
- `GET /lm/providers` → router chain & availability (travelops_lm, ollama, openai, anthropic)
- `GET /lm/eval` → latest eval report (per-task accuracy, exact match, latency)

### Forge (AI Engineering Agent)
- `GET /forge/capabilities` → tool registry (name, description, inputs, est. duration, risk)
- `POST /forge/runs {goal, mode: "auto"|"plan_only", tools?: []}` → run (status=PLANNED|RUNNING)
- `GET /forge/runs`, `GET /forge/runs/{id}` → run with steps (status, logs, metrics, artifacts)
- `GET /forge/runs/{id}/stream` → SSE events: `plan`, `step.start`, `step.log`, `step.done`, `metric`, `proposal`, `run.done`
- `POST /forge/runs/{id}/approve` (execute plan_only run) · `POST /forge/runs/{id}/cancel`
- `GET /forge/registry` → model registry (versions + metrics); `POST /forge/registry/{id}/activate`
- `GET /forge/proposals` → improvement proposals (HITL actions of type `APPLY_IMPROVEMENT`)

### Disruption Copilot
- `GET /disruptions?status=` → list; `GET /disruptions/{id}` → event + impact + proposals + notifications
- `POST /disruptions/ingest {flight_number, event_type, delay_minutes?, …}` → detected event w/ impact
- `POST /disruptions/simulate {scenario: "storm_dxb"|"strike_lhr"|"random", count?}` → generated events
- `POST /disruptions/{id}/propose` → rebooking proposals (creates HITL actions)
- `POST /disruptions/{id}/notify` → traveler notifications (queued/sent)
- `POST /disruptions/{id}/resolve`
- `GET /disruptions/stats` → KPIs (active, travelers affected, revenue at risk, avg time-to-proposal)
- `GET /disruptions/stream` → SSE live feed

### Activity
- `GET /activity/stream` → unified SSE feed (agent chats, HITL, disruptions, forge) for the command center
- `GET /activity/overview` → dashboard KPIs for the home screen

## 5. Frontend (React 18 + TS + Tailwind, Vite)

Routes: `/` Command Center · `/copilot` Conversational Copilot · `/disruptions` · `/forge` · `/graph` · `/models` · `/settings` (org, members, API keys, plan & usage) · `/audit`.

Design principles: dark-first "mission-control" aesthetic with light theme; one accent (electric indigo→cyan gradient) + semantic colours; 8-pt grid; Inter + JetBrains Mono; motion for state change only (streaming tokens, step timelines, counters), never decorative loops; keyboard-first (⌘K palette, `g c` go to copilot…); every async state has skeleton/empty/error designs; mobile layout at ≥375px.
