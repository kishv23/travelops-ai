# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- Developer-experience tooling: issue/PR templates, `CODEOWNERS`, Dependabot.
- Container supply-chain hardening: Trivy image scan and GHCR publish workflow.
- Production/development Docker Compose split with resource limits and a named network.
- Vercel deployment configuration for the single-page frontend.

## [2.0.0] - 2026-10-26

### Added
- Agentic orchestration layer built on LangGraph (supervisor + specialist nodes).
- GraphRAG retrieval over Neo4j alongside Qdrant vector search.
- Human-in-the-loop (HITL) approval queue for high-risk travel actions.
- Long-term agent memory with preference extraction.
- Learning-to-rank model for flight/hotel ranking (LightGBM/XGBoost).
- Observability stack: Prometheus metrics + Grafana dashboards.
- "Forge" voice console with optional on-prem Piper neural voice.

## [1.0.0] - 2026-10-26

### Added
- Initial FastAPI backend with RAG-based policy Q&A.
- React + Vite + TypeScript operations console.
- Docker Compose environment (Postgres, Redis, Qdrant).
- Baseline CI pipeline and test suite.

[Unreleased]: https://example.com/compare/v2.0.0...HEAD
[2.0.0]: https://example.com/releases/tag/v2.0.0
[1.0.0]: https://example.com/releases/tag/v1.0.0
