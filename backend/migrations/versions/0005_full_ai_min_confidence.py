"""DBS TRADE v2.0.3 — Configurable Full AI Min Confidence Threshold (Additive Migration).

Revision ID: 0005_full_ai_min_confidence
Revises: 0004_strategy_risk_modes
Create Date: 2026-12-28
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0005_full_ai_min_confidence"
down_revision = "0004_strategy_risk_modes"
branch_labels = None
depends_on = None


def _has_column(inspector: sa.Inspector, table: str, column: str) -> bool:
    return any(col["name"] == column for col in inspector.get_columns(table))


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not _has_column(inspector, "broker_accounts", "full_ai_min_confidence"):
        op.add_column(
            "broker_accounts",
            sa.Column("full_ai_min_confidence", sa.Float(), nullable=False, server_default="65.0"),
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if _has_column(inspector, "broker_accounts", "full_ai_min_confidence"):
        op.drop_column("broker_accounts", "full_ai_min_confidence")
