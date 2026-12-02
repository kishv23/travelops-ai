"""SaaS endpoints: auth, organisation, members, API keys, plans, usage, audit."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, EmailStr, Field

from app.core.api_response import ApiResponse, api_success
from app.tenancy import plans as plan_catalog
from app.tenancy.deps import get_principal, require_role
from app.tenancy.service import Principal, tenancy

auth_router = APIRouter()
org_router = APIRouter()
misc_router = APIRouter()


class RegisterRequest(BaseModel):
    org_name: str = Field(..., min_length=2, max_length=120)
    email: EmailStr
    full_name: str = Field(..., min_length=2, max_length=120)
    password: str = Field(..., min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class OrgPatch(BaseModel):
    name: str | None = None
    settings: dict[str, Any] | None = None


class MemberInvite(BaseModel):
    email: EmailStr
    full_name: str = ""
    role: str = Field("OPERATOR", pattern="^(ADMIN|OPERATOR|VIEWER)$")


class ApiKeyCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    scopes: list[str] = Field(default_factory=lambda: ["read", "agents", "disruptions"])


class PlanChange(BaseModel):
    plan: str


# ------------------------------------------------------------------------ auth
@auth_router.post("/register", response_model=ApiResponse[dict[str, Any]], status_code=201, summary="Create organisation + owner account")
async def register(req: RegisterRequest) -> ApiResponse[dict[str, Any]]:
    from app.core.config import settings

    if not settings.ALLOW_SIGNUP:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Sign-ups are disabled on this deployment")
    try:
        return api_success(await tenancy.register(req.org_name, req.email, req.full_name, req.password), "Organisation created", status_code=201)
    except ValueError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


@auth_router.post("/login", response_model=ApiResponse[dict[str, Any]], summary="Login and receive a JWT")
async def login(req: LoginRequest) -> ApiResponse[dict[str, Any]]:
    try:
        return api_success(await tenancy.login(req.email, req.password), "Logged in")
    except PermissionError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc


@auth_router.get("/me", response_model=ApiResponse[dict[str, Any]], summary="Current principal")
async def me(p: Principal = Depends(get_principal)) -> ApiResponse[dict[str, Any]]:
    return api_success(p.to_dict(), "Principal resolved")


# ------------------------------------------------------------------------- org
@org_router.get("/current", response_model=ApiResponse[dict[str, Any]], summary="Current organisation")
async def current_org(p: Principal = Depends(get_principal)) -> ApiResponse[dict[str, Any]]:
    return api_success(await tenancy.get_org(p.org_id), "Organisation")


@org_router.patch("/current", response_model=ApiResponse[dict[str, Any]], summary="Update organisation")
async def patch_org(req: OrgPatch, p: Principal = Depends(require_role("ADMIN"))) -> ApiResponse[dict[str, Any]]:
    return api_success(await tenancy.update_org(p.org_id, req.name, req.settings), "Organisation updated")


@org_router.get("/current/members", response_model=ApiResponse[list[dict[str, Any]]], summary="List members")
async def members(p: Principal = Depends(get_principal)) -> ApiResponse[list[dict[str, Any]]]:
    return api_success(await tenancy.list_members(p.org_id), "Members")


@org_router.post("/current/members", response_model=ApiResponse[dict[str, Any]], status_code=201, summary="Invite member")
async def invite(req: MemberInvite, p: Principal = Depends(require_role("ADMIN"))) -> ApiResponse[dict[str, Any]]:
    limit = plan_catalog.limit_for(p.plan, "members")
    if limit is not None and len(await tenancy.list_members(p.org_id)) >= limit:
        raise HTTPException(status.HTTP_402_PAYMENT_REQUIRED, f"Member limit ({limit}) reached for plan {p.plan}")
    return api_success(await tenancy.add_member(p.org_id, req.email, req.full_name, req.role), "Member invited", status_code=201)


@org_router.get("/current/api-keys", response_model=ApiResponse[list[dict[str, Any]]], summary="List API keys")
async def api_keys(p: Principal = Depends(get_principal)) -> ApiResponse[list[dict[str, Any]]]:
    return api_success(await tenancy.list_api_keys(p.org_id), "API keys")


@org_router.post("/current/api-keys", response_model=ApiResponse[dict[str, Any]], status_code=201, summary="Create API key (plain key shown once)")
async def create_key(req: ApiKeyCreate, p: Principal = Depends(require_role("ADMIN"))) -> ApiResponse[dict[str, Any]]:
    limit = plan_catalog.limit_for(p.plan, "api_keys")
    active = [k for k in await tenancy.list_api_keys(p.org_id) if not k["revoked"]]
    if limit is not None and len(active) >= limit:
        raise HTTPException(status.HTTP_402_PAYMENT_REQUIRED, f"API key limit ({limit}) reached for plan {p.plan}")
    return api_success(await tenancy.create_api_key(p.org_id, req.name, req.scopes), "API key created — copy it now, it will not be shown again", status_code=201)


@org_router.delete("/current/api-keys/{key_id}", response_model=ApiResponse[dict[str, Any]], summary="Revoke API key")
async def revoke_key(key_id: str, p: Principal = Depends(require_role("ADMIN"))) -> ApiResponse[dict[str, Any]]:
    if not await tenancy.revoke_api_key(p.org_id, key_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "API key not found")
    return api_success({"id": key_id, "revoked": True}, "API key revoked")


@org_router.post("/current/plan", response_model=ApiResponse[dict[str, Any]], summary="Change subscription plan")
async def change_plan(req: PlanChange, p: Principal = Depends(require_role("OWNER"))) -> ApiResponse[dict[str, Any]]:
    try:
        return api_success(await tenancy.set_plan(p.org_id, req.plan), f"Plan changed to {req.plan}")
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


# ------------------------------------------------------------------------ misc
@misc_router.get("/plans", response_model=ApiResponse[dict[str, Any]], summary="Plan catalogue")
async def plans() -> ApiResponse[dict[str, Any]]:
    return api_success({"plans": plan_catalog.PLANS}, "Plans")


@misc_router.get("/usage", response_model=ApiResponse[dict[str, Any]], summary="Usage vs plan limits")
async def usage(days: int = Query(30, ge=1, le=90), p: Principal = Depends(get_principal)) -> ApiResponse[dict[str, Any]]:
    return api_success(await tenancy.usage(p.org_id, days), "Usage")


@misc_router.get("/audit", response_model=ApiResponse[list[dict[str, Any]]], summary="Audit trail")
async def audit(limit: int = Query(50, ge=1, le=500), action: str | None = None, p: Principal = Depends(get_principal)) -> ApiResponse[list[dict[str, Any]]]:
    return api_success(await tenancy.audit_log(p.org_id, limit, action), "Audit events")
