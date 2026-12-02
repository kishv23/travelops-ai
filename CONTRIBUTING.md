# Contributing to TravelOps AI

Thanks for your interest in improving TravelOps AI. This guide describes how we
branch, commit, review, and release.

## 1. Local setup

```bash
make setup            # install backend + dev deps and pre-commit hooks
cd frontend && npm ci # install frontend deps
make docker-up        # bring up the full stack
```

## 2. Branching model (trunk-based, short-lived branches)

`main` is always releasable and protected. All work happens on short-lived
branches cut from `main`:

| Prefix       | Purpose                                  | Example                          |
| ------------ | ---------------------------------------- | -------------------------------- |
| `feat/`      | New feature                              | `feat/graphrag-neo4j-retriever`  |
| `fix/`       | Bug fix                                  | `fix/hitl-queue-race-condition`  |
| `refactor/`  | Behaviour-preserving restructuring       | `refactor/agent-state-typing`    |
| `docs/`      | Documentation only                       | `docs/deployment-runbook`        |
| `chore/`     | Tooling, deps, CI, build                 | `chore/bump-fastapi-0.115`       |
| `perf/`      | Performance work                         | `perf/vector-search-batching`    |

Open a Pull Request early, keep it focused, and rebase on `main` before merge.
We **squash-merge** so `main` keeps one clean commit per PR.

## 3. Commit messages — Conventional Commits

Every commit follows [Conventional Commits](https://www.conventionalcommits.org/):

```
<type>(<optional scope>): <subject>

<optional body>

<optional footer, e.g. BREAKING CHANGE: ...>
```

Allowed types: `feat`, `fix`, `docs`, `style`, `refactor`, `perf`, `test`,
`build`, `ci`, `chore`, `revert`.

Examples:

```
feat(agents): add LangGraph supervisor routing node
fix(api): return 409 when a HITL action is already resolved
ci(docker): scan backend image with Trivy on every push
```

This convention drives automated changelog generation and semantic version
bumps. `commitlint` enforces it in CI; `pre-commit` runs Ruff locally.

## 4. Quality gates (must pass before merge)

```bash
make lint   # ruff check + mypy
make test   # pytest with coverage
make format # ruff format
```

The CI pipeline additionally runs the AI quality/safety benchmark gate, builds
both Docker images, and validates the Compose file.

## 5. Releasing

1. Ensure `CHANGELOG.md` `[Unreleased]` reflects the changes.
2. Tag with `vMAJOR.MINOR.PATCH` (SemVer).
3. Pushing the tag triggers the release workflow, which publishes versioned
   container images to GHCR and drafts GitHub Release notes.
