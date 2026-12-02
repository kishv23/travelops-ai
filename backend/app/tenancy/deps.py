"""FastAPI dependencies for authentication / authorisation and the metering middleware."""

from __future__ import annotations

from fastapi import Depends, HTTPException, Request, status
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.config import settings
from app.tenancy.service import Principal, tenancy

ROLE_RANK = {"VIEWER": 0, "OPERATOR": 1, "ADMIN": 2, "OWNER": 3, "API": 1}


async def resolve_principal(request: Request) -> Principal | None:
    if getattr(request.state, "principal", None) is not None:
        return request.state.principal
    principal: Principal | None = None
    auth = request.headers.get("authorization", "")
    api_key = request.headers.get("x-api-key")
    if auth.lower().startswith("bearer "):
        principal = await tenancy.principal_from_jwt(auth[7:].strip())
    elif api_key:
        principal = await tenancy.principal_from_api_key(api_key.strip())
    if principal is None:
        cookie = request.cookies.get("travelops_token")
        if cookie:
            principal = await tenancy.principal_from_jwt(cookie)
    if principal is None and not settings.AUTH_REQUIRED:
        principal = tenancy.demo_principal or await tenancy.ensure_demo_org()
    request.state.principal = principal
    return principal


async def get_principal(request: Request) -> Principal:
    p = await resolve_principal(request)
    if p is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Authentication required (Bearer JWT or X-API-Key)")
    return p


def require_role(min_role: str):
    async def _dep(p: Principal = Depends(get_principal)) -> Principal:
        if ROLE_RANK.get(p.role, 0) < ROLE_RANK[min_role]:
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Requires {min_role} role")
        return p

    return _dep


PUBLIC_API_PATHS = ("/auth/login", "/auth/register", "/health", "/ready", "/version", "/system/ping")


class MeteringMiddleware(BaseHTTPMiddleware):
    """Auth gate (when AUTH_REQUIRED) + per-organisation request metering."""

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if settings.AUTH_REQUIRED and path.startswith(settings.API_V1_PREFIX) and request.method != "OPTIONS":
            sub = path[len(settings.API_V1_PREFIX) :]
            if not sub.startswith(PUBLIC_API_PATHS):
                try:
                    p = await resolve_principal(request)
                except Exception:
                    p = None
                if p is None:
                    from starlette.responses import JSONResponse

                    return JSONResponse({"type": "about:blank", "title": "Unauthorized", "status": 401, "detail": "Sign in required"}, status_code=401)
        response = await call_next(request)
        path = request.url.path
        if path.startswith(settings.API_V1_PREFIX) and not path.endswith("/stream"):
            try:
                p = await resolve_principal(request)
            except Exception:
                p = None
            if p is not None:
                tenancy.meter(p.org_id, "api_requests")
                response.headers["X-Org"] = p.org_slug
                response.headers["X-Plan"] = p.plan
        return response
