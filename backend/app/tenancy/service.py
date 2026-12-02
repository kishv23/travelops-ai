"""Tenancy service: organisations, auth, API keys, usage metering, audit trail.

Usage counters and audit events are buffered in memory and flushed to PostgreSQL by a
background worker (``start_persistence_worker``) so request latency never pays for a write.
They are also published on the event bus so the UI's live feed updates instantly.
"""

from __future__ import annotations

import asyncio
import re
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, update

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.events import event_bus
from app.core.logging import logger
from app.models.entities import User
from app.tenancy import plans as plan_catalog
from app.tenancy.models import ApiKey, AuditEvent, OrgMember, Organization, UsageEvent
from app.tenancy.security import create_jwt, decode_jwt, generate_api_key, hash_api_key, hash_password, verify_password


@dataclass
class Principal:
    org_id: str
    org_slug: str
    org_name: str
    plan: str
    user_id: str | None = None
    email: str | None = None
    full_name: str | None = None
    role: str = "OPERATOR"
    auth_method: str = "demo"  # demo | jwt | api_key
    api_key_id: str | None = None
    scopes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        p = plan_catalog.plan(self.plan)
        return {
            "org": {"id": self.org_id, "slug": self.org_slug, "name": self.org_name, "plan": self.plan, "plan_name": p["name"]},
            "user": {"id": self.user_id, "email": self.email, "full_name": self.full_name, "role": self.role},
            "auth_method": self.auth_method,
            "limits": p["limits"],
            "features": p["features"],
        }


class TenancyService:
    def __init__(self) -> None:
        self._demo: Principal | None = None
        self._usage: dict[tuple[str, str, str], int] = {}
        self._usage_lock = threading.Lock()
        self._audit_buffer: list[dict[str, Any]] = []
        self._apikey_cache: dict[str, tuple[float, Principal]] = {}
        self._worker: asyncio.Task | None = None

    # ------------------------------------------------------------------ demo
    async def ensure_demo_org(self) -> Principal:
        async with AsyncSessionLocal() as s:
            org = (await s.execute(select(Organization).where(Organization.slug == settings.DEMO_ORG_SLUG))).scalar_one_or_none()
            if not org:
                org = Organization(name="Skyline Travel Group (Demo)", slug=settings.DEMO_ORG_SLUG, plan="pro", settings_json={"timezone": "Asia/Kolkata", "currency": "INR", "brand_color": "#6366f1"})
                s.add(org)
                await s.flush()
            user = (await s.execute(select(User).where(User.email == "ops@skyline.demo"))).scalar_one_or_none()
            if not user:
                user = User(email="ops@skyline.demo", full_name="Aarav Mehta", hashed_password=hash_password("demo1234"), role="ADMIN", preferences={"theme": "dark"})
                s.add(user)
                await s.flush()
            if settings.DEMO_PASSWORD and not verify_password(settings.DEMO_PASSWORD, user.hashed_password):
                user.hashed_password = hash_password(settings.DEMO_PASSWORD)
            member = (await s.execute(select(OrgMember).where(OrgMember.org_id == org.id, OrgMember.user_id == user.id))).scalar_one_or_none()
            if not member:
                s.add(OrgMember(org_id=org.id, user_id=user.id, role="OWNER"))
            await s.commit()
            self._demo = Principal(org.id, org.slug, org.name, org.plan, user.id, user.email, user.full_name, "OWNER", "demo")
            return self._demo

    @property
    def demo_principal(self) -> Principal | None:
        return self._demo

    # ------------------------------------------------------------------ auth
    async def register(self, org_name: str, email: str, full_name: str, password: str) -> dict[str, Any]:
        slug = re.sub(r"[^a-z0-9]+", "-", org_name.lower()).strip("-")[:60] or "org"
        async with AsyncSessionLocal() as s:
            if (await s.execute(select(User).where(User.email == email))).scalar_one_or_none():
                raise ValueError("An account with this email already exists")
            base = slug
            i = 1
            while (await s.execute(select(Organization).where(Organization.slug == slug))).scalar_one_or_none():
                i += 1
                slug = f"{base}-{i}"
            org = Organization(name=org_name, slug=slug, plan="starter")
            s.add(org)
            await s.flush()
            user = User(email=email, full_name=full_name, hashed_password=hash_password(password), role="ADMIN")
            s.add(user)
            await s.flush()
            s.add(OrgMember(org_id=org.id, user_id=user.id, role="OWNER"))
            await s.commit()
            principal = Principal(org.id, org.slug, org.name, org.plan, user.id, user.email, user.full_name, "OWNER", "jwt")
        self.audit(principal.org_id, email, "USER", "org.created", "organization", principal.org_id, {"name": org_name})
        return {"token": self._token(principal), **principal.to_dict()}

    async def login(self, email: str, password: str) -> dict[str, Any]:
        async with AsyncSessionLocal() as s:
            user = (await s.execute(select(User).where(User.email == email))).scalar_one_or_none()
            if not user or not verify_password(password, user.hashed_password):
                raise PermissionError("Invalid email or password")
            row = (
                await s.execute(
                    select(OrgMember, Organization).join(Organization, Organization.id == OrgMember.org_id).where(OrgMember.user_id == user.id).order_by(OrgMember.created_at)
                )
            ).first()
            if not row:
                raise PermissionError("User is not a member of any organisation")
            member, org = row
            principal = Principal(org.id, org.slug, org.name, org.plan, user.id, user.email, user.full_name, member.role, "jwt")
        self.audit(principal.org_id, email, "USER", "auth.login", "user", principal.user_id)
        return {"token": self._token(principal), **principal.to_dict()}

    def _token(self, p: Principal) -> str:
        return create_jwt({"sub": p.user_id, "org": p.org_id, "role": p.role, "email": p.email})

    async def principal_from_jwt(self, token: str) -> Principal | None:
        claims = decode_jwt(token)
        if not claims:
            return None
        async with AsyncSessionLocal() as s:
            row = (
                await s.execute(
                    select(OrgMember, Organization, User)
                    .join(Organization, Organization.id == OrgMember.org_id)
                    .join(User, User.id == OrgMember.user_id)
                    .where(OrgMember.user_id == claims["sub"], OrgMember.org_id == claims["org"])
                )
            ).first()
        if not row:
            return None
        member, org, user = row
        return Principal(org.id, org.slug, org.name, org.plan, user.id, user.email, user.full_name, member.role, "jwt")

    async def principal_from_api_key(self, plain: str) -> Principal | None:
        import time

        cached = self._apikey_cache.get(plain)
        if cached and time.time() - cached[0] < 60:
            return cached[1]
        hashed = hash_api_key(plain)
        async with AsyncSessionLocal() as s:
            row = (
                await s.execute(select(ApiKey, Organization).join(Organization, Organization.id == ApiKey.org_id).where(ApiKey.hashed_key == hashed, ApiKey.revoked_at.is_(None)))
            ).first()
            if not row:
                return None
            key, org = row
            key.last_used_at = datetime.now(UTC)
            await s.commit()
            p = Principal(org.id, org.slug, org.name, org.plan, None, None, key.name, "API", "api_key", key.id, list(key.scopes_json or []))
        self._apikey_cache[plain] = (time.time(), p)
        return p

    # -------------------------------------------------------------- org admin
    async def get_org(self, org_id: str) -> dict[str, Any]:
        async with AsyncSessionLocal() as s:
            org = await s.get(Organization, org_id)
            members = (await s.execute(select(func.count()).select_from(OrgMember).where(OrgMember.org_id == org_id))).scalar() or 0
            keys = (await s.execute(select(func.count()).select_from(ApiKey).where(ApiKey.org_id == org_id, ApiKey.revoked_at.is_(None)))).scalar() or 0
        if not org:
            raise LookupError("Organisation not found")
        return {"id": org.id, "name": org.name, "slug": org.slug, "plan": org.plan, "plan_detail": plan_catalog.plan(org.plan), "settings": org.settings_json, "members": members, "api_keys": keys, "created_at": org.created_at.isoformat()}

    async def update_org(self, org_id: str, name: str | None, settings_patch: dict[str, Any] | None) -> dict[str, Any]:
        async with AsyncSessionLocal() as s:
            org = await s.get(Organization, org_id)
            if not org:
                raise LookupError("Organisation not found")
            if name:
                org.name = name
            if settings_patch:
                org.settings_json = {**(org.settings_json or {}), **settings_patch}
            await s.commit()
        if self._demo and self._demo.org_id == org_id and name:
            self._demo.org_name = name
        self.audit(org_id, "operator", "USER", "org.updated", "organization", org_id, {"name": name, "settings": settings_patch})
        return await self.get_org(org_id)

    async def set_plan(self, org_id: str, plan_id: str) -> dict[str, Any]:
        if plan_id not in plan_catalog.PLANS:
            raise ValueError("Unknown plan")
        async with AsyncSessionLocal() as s:
            await s.execute(update(Organization).where(Organization.id == org_id).values(plan=plan_id))
            await s.commit()
        if self._demo and self._demo.org_id == org_id:
            self._demo.plan = plan_id
        self.audit(org_id, "operator", "USER", "billing.plan_changed", "organization", org_id, {"plan": plan_id}, severity="NOTICE")
        return await self.get_org(org_id)

    async def list_members(self, org_id: str) -> list[dict[str, Any]]:
        async with AsyncSessionLocal() as s:
            rows = (await s.execute(select(OrgMember, User).join(User, User.id == OrgMember.user_id).where(OrgMember.org_id == org_id).order_by(OrgMember.created_at))).all()
        return [{"id": m.id, "user_id": u.id, "email": u.email, "full_name": u.full_name, "role": m.role, "joined_at": m.created_at.isoformat()} for m, u in rows]

    async def add_member(self, org_id: str, email: str, full_name: str, role: str) -> dict[str, Any]:
        async with AsyncSessionLocal() as s:
            user = (await s.execute(select(User).where(User.email == email))).scalar_one_or_none()
            if not user:
                user = User(email=email, full_name=full_name or email.split("@")[0].title(), hashed_password=hash_password("welcome1234"), role="AGENT")
                s.add(user)
                await s.flush()
            existing = (await s.execute(select(OrgMember).where(OrgMember.org_id == org_id, OrgMember.user_id == user.id))).scalar_one_or_none()
            if existing:
                existing.role = role
            else:
                s.add(OrgMember(org_id=org_id, user_id=user.id, role=role))
            await s.commit()
        self.audit(org_id, "operator", "USER", "member.invited", "user", email, {"role": role})
        return {"email": email, "role": role}

    async def list_api_keys(self, org_id: str) -> list[dict[str, Any]]:
        async with AsyncSessionLocal() as s:
            rows = (await s.execute(select(ApiKey).where(ApiKey.org_id == org_id).order_by(ApiKey.created_at.desc()))).scalars().all()
        return [
            {"id": k.id, "name": k.name, "prefix": k.prefix, "scopes": k.scopes_json, "created_at": k.created_at.isoformat(), "last_used_at": k.last_used_at.isoformat() if k.last_used_at else None, "revoked": k.revoked_at is not None}
            for k in rows
        ]

    async def create_api_key(self, org_id: str, name: str, scopes: list[str]) -> dict[str, Any]:
        plain, prefix, hashed = generate_api_key()
        async with AsyncSessionLocal() as s:
            key = ApiKey(org_id=org_id, name=name, prefix=prefix, hashed_key=hashed, scopes_json=scopes)
            s.add(key)
            await s.commit()
            kid = key.id
        self.audit(org_id, "operator", "USER", "api_key.created", "api_key", kid, {"name": name, "scopes": scopes})
        return {"id": kid, "name": name, "prefix": prefix, "scopes": scopes, "key": plain}

    async def revoke_api_key(self, org_id: str, key_id: str) -> bool:
        async with AsyncSessionLocal() as s:
            key = await s.get(ApiKey, key_id)
            if not key or key.org_id != org_id:
                return False
            key.revoked_at = datetime.now(UTC)
            await s.commit()
        self._apikey_cache.clear()
        self.audit(org_id, "operator", "USER", "api_key.revoked", "api_key", key_id, severity="WARN")
        return True

    # --------------------------------------------------------------- metering
    def meter(self, org_id: str | None, metric: str, n: int = 1) -> None:
        if not org_id:
            return
        day = datetime.now(UTC).strftime("%Y-%m-%d")
        with self._usage_lock:
            self._usage[(org_id, day, metric)] = self._usage.get((org_id, day, metric), 0) + n

    async def usage(self, org_id: str, days: int = 30) -> dict[str, Any]:
        await self.flush()
        since = (datetime.now(UTC) - timedelta(days=days)).strftime("%Y-%m-%d")
        async with AsyncSessionLocal() as s:
            rows = (await s.execute(select(UsageEvent).where(UsageEvent.org_id == org_id, UsageEvent.day >= since))).scalars().all()
            org = await s.get(Organization, org_id)
        plan_id = org.plan if org else "starter"
        by_day: dict[str, dict[str, int]] = {}
        totals: dict[str, int] = {}
        for r in rows:
            by_day.setdefault(r.day, {})[r.metric] = r.count
            totals[r.metric] = totals.get(r.metric, 0) + r.count
        series = []
        for i in range(days - 1, -1, -1):
            d = (datetime.now(UTC) - timedelta(days=i)).strftime("%Y-%m-%d")
            series.append({"day": d, **by_day.get(d, {})})
        limits = plan_catalog.plan(plan_id)["limits"]
        metrics = []
        for m, label in plan_catalog.METRIC_LABELS.items():
            lim = limits.get(m)
            used = totals.get(m, 0)
            metrics.append({"metric": m, "label": label, "used": used, "limit": lim, "pct": round(100 * used / lim, 1) if lim else None})
        return {"plan": plan_id, "days": days, "series": series, "metrics": metrics}

    # ------------------------------------------------------------------ audit
    def audit(
        self,
        org_id: str | None,
        actor: str,
        actor_type: str,
        action: str,
        resource_type: str | None = None,
        resource_id: str | None = None,
        details: dict[str, Any] | None = None,
        severity: str = "INFO",
        ip: str | None = None,
    ) -> dict[str, Any]:
        rec = {
            "org_id": org_id,
            "actor": actor,
            "actor_type": actor_type,
            "action": action,
            "resource_type": resource_type,
            "resource_id": str(resource_id) if resource_id is not None else None,
            "severity": severity,
            "details_json": details or {},
            "ip": ip,
            "created_at": datetime.now(UTC),
        }
        with self._usage_lock:
            self._audit_buffer.append(rec)
        event_bus.publish("audit", action, {**rec, "created_at": rec["created_at"].isoformat()})
        return rec

    async def audit_log(self, org_id: str, limit: int = 50, action_prefix: str | None = None) -> list[dict[str, Any]]:
        await self.flush()
        async with AsyncSessionLocal() as s:
            q = select(AuditEvent).where(AuditEvent.org_id == org_id).order_by(AuditEvent.created_at.desc()).limit(limit)
            if action_prefix:
                q = q.where(AuditEvent.action.like(f"{action_prefix}%"))
            rows = (await s.execute(q)).scalars().all()
        return [
            {"id": r.id, "actor": r.actor, "actor_type": r.actor_type, "action": r.action, "resource_type": r.resource_type, "resource_id": r.resource_id, "severity": r.severity, "details": r.details_json, "created_at": r.created_at.isoformat()}
            for r in rows
        ]

    # ---------------------------------------------------------- persistence
    async def flush(self) -> None:
        with self._usage_lock:
            usage, self._usage = self._usage, {}
            audits, self._audit_buffer = self._audit_buffer, []
        if not usage and not audits:
            return
        try:
            async with AsyncSessionLocal() as s:
                for (org_id, day, metric), n in usage.items():
                    row = (await s.execute(select(UsageEvent).where(UsageEvent.org_id == org_id, UsageEvent.day == day, UsageEvent.metric == metric))).scalar_one_or_none()
                    if row:
                        row.count += n
                    else:
                        s.add(UsageEvent(org_id=org_id, day=day, metric=metric, count=n))
                for a in audits:
                    s.add(AuditEvent(**a))
                await s.commit()
        except Exception as exc:  # pragma: no cover - persistence must never crash the app
            logger.warning(f"tenancy flush failed: {exc}")

    async def _worker_loop(self) -> None:
        while True:
            await asyncio.sleep(3)
            await self.flush()

    def start_persistence_worker(self) -> None:
        if self._worker is None:
            self._worker = asyncio.create_task(self._worker_loop())

    async def stop_persistence_worker(self) -> None:
        if self._worker:
            self._worker.cancel()
            self._worker = None
        await self.flush()


tenancy = TenancyService()
