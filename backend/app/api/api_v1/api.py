"""API v1 router registry."""

from fastapi import APIRouter

from app.api.endpoints import (
    activity,
    agents,
    bookings,
    disruptions,
    evaluation,
    flights,
    forge,
    graph,
    graphrag,
    health,
    lm,
    ml,
    rag,
    security,
    system,
    tenancy,
    voice,
)
from app.caching.router import router as cache_router

api_router = APIRouter()

# System capabilities & status
api_router.include_router(system.router, prefix="/system", tags=["System & Diagnostics"])

# Health and diagnostics
api_router.include_router(health.router, tags=["Health & Diagnostics"])

# Flight operations & search
api_router.include_router(flights.router, prefix="/flights", tags=["Flight Operations"])

# Bookings & Reservations
api_router.include_router(bookings.router, prefix="/bookings", tags=["Bookings & Reservations"])

# RAG Knowledge Retrieval
api_router.include_router(rag.router, prefix="/rag", tags=["Production RAG"])

# Neo4j Knowledge Graph & Lineage
api_router.include_router(graph.router, prefix="/graph", tags=["Knowledge Graph"])

# GraphRAG Intelligence Fusion
api_router.include_router(graphrag.router, prefix="/graphrag", tags=["GraphRAG"])

# Machine Learning & Ranking
api_router.include_router(ml.router, prefix="/ml", tags=["Travel Machine Learning"])

# Agentic AI Workflows
api_router.include_router(agents.router, prefix="/agents", tags=["Agentic AI"])

# Evaluation & Benchmark Suite
api_router.include_router(evaluation.router, prefix="/eval", tags=["AI Evaluation & Benchmarks"])

# Caching Diagnostics & Invalidation
api_router.include_router(cache_router, prefix="/cache", tags=["Distributed Caching"])

# Security & Guardrails
api_router.include_router(security.router, prefix="/security", tags=["Security & Guardrails"])

# TravelOps-LM (owned language model) & model router
api_router.include_router(lm.router, prefix="/lm", tags=["TravelOps-LM"])

# SaaS core: auth, org admin, plans, usage, audit
api_router.include_router(tenancy.auth_router, prefix="/auth", tags=["SaaS & Tenancy"])
api_router.include_router(tenancy.org_router, prefix="/orgs", tags=["SaaS & Tenancy"])
api_router.include_router(tenancy.misc_router, tags=["SaaS & Tenancy"])

# Disruption Copilot
api_router.include_router(disruptions.router, prefix="/disruptions", tags=["Disruption Copilot"])

# Forge — AI Engineering Agent
api_router.include_router(forge.router, prefix="/forge", tags=["Forge — AI Engineering Agent"])

# Activity feed & command-center overview
api_router.include_router(activity.router, prefix="/activity", tags=["Activity"])

# Forge voice agent
api_router.include_router(voice.router, prefix="/voice", tags=["Forge Voice"])
