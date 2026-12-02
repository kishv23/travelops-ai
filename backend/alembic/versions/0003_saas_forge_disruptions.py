"""SaaS tenancy, disruption copilot, Forge runs and model registry.

Revision ID: 0003_saas_forge_disruptions
Revises: 0002_agent_memory_schema
Create Date: 2026-10-26 12:00:00.000000
"""

from collections.abc import Sequence

from alembic import op

from app.models.base import Base
from app.tenancy import models as m

revision: str = "0003_saas_forge_disruptions"
down_revision: str | None = "0002_agent_memory_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = [
    m.Organization.__table__,
    m.OrgMember.__table__,
    m.ApiKey.__table__,
    m.AuditEvent.__table__,
    m.UsageEvent.__table__,
    m.DisruptionEvent.__table__,
    m.RebookingProposal.__table__,
    m.Notification.__table__,
    m.ForgeRun.__table__,
    m.ModelRegistryEntry.__table__,
]


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind, tables=TABLES, checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind, tables=list(reversed(TABLES)), checkfirst=True)
