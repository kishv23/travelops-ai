"""Plan catalogue: limits and entitlements per subscription tier."""

from __future__ import annotations

from typing import Any

PLANS: dict[str, dict[str, Any]] = {
    "starter": {
        "name": "Starter",
        "price_monthly_usd": 0,
        "tagline": "Evaluate the platform with your own data",
        "limits": {"agent_calls": 2_000, "lm_requests": 10_000, "disruptions": 200, "forge_runs": 10, "api_keys": 2, "members": 3},
        "features": ["Copilot (TravelOps-LM)", "Mock providers", "Disruption Copilot (simulated feed)", "Community support"],
    },
    "pro": {
        "name": "Pro",
        "price_monthly_usd": 1_499,
        "tagline": "Run live operations for one brand",
        "limits": {"agent_calls": 100_000, "lm_requests": 1_000_000, "disruptions": 10_000, "forge_runs": 200, "api_keys": 10, "members": 25},
        "features": ["Everything in Starter", "Amadeus / NDC providers", "Forge AI-engineering agent", "GraphRAG & Neo4j", "Email + webhook notifications", "SLA 99.5%"],
    },
    "enterprise": {
        "name": "Enterprise",
        "price_monthly_usd": None,
        "tagline": "Multi-brand, on-prem model, dedicated success engineer",
        "limits": {"agent_calls": None, "lm_requests": None, "disruptions": None, "forge_runs": None, "api_keys": None, "members": None},
        "features": ["Everything in Pro", "Private TravelOps-LM fine-tunes on your data", "SSO / SCIM", "VPC / on-prem deployment", "Custom SLAs & audit exports"],
    },
}

METRIC_LABELS = {
    "api_requests": "API requests",
    "agent_calls": "Copilot conversations",
    "lm_requests": "TravelOps-LM inferences",
    "disruptions": "Disruptions handled",
    "forge_runs": "Forge runs",
    "notifications": "Traveler notifications",
    "voice_turns": "Voice conversations",
}


def plan(plan_id: str) -> dict[str, Any]:
    return PLANS.get(plan_id, PLANS["starter"])


def limit_for(plan_id: str, metric: str) -> int | None:
    return plan(plan_id)["limits"].get(metric)
