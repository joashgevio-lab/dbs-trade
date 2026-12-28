"""DBS TRADE v2.0.4 — AI Master Switch, 3-Mode AI Control (STANDARD/FULL_AI/HYBRID), Auto Break-Even & Trailing Stop.

Revision ID: 0006_v204_ai_modes_be_trailing
Revises: 0005_full_ai_min_confidence
Create Date: 2026-12-28
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0006_v204_ai_modes_be_trailing"
down_revision = "0005_full_ai_min_confidence"
branch_labels = None
depends_on = None


def _has_column(inspector: sa.Inspector, table: str, column: str) -> bool:
    return any(col["name"] == column for col in inspector.get_columns(table))


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not _has_column(inspector, "broker_accounts", "ai_enabled"):
        op.add_column(
            "broker_accounts",
            sa.Column("ai_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        )
    if not _has_column(inspector, "broker_accounts", "ai_operating_mode"):
        op.add_column(
            "broker_accounts",
            sa.Column("ai_operating_mode", sa.String(16), nullable=False, server_default="STANDARD"),
        )
        # Preserve existing Full AI Mode accounts seamlessly
        bind.execute(
            sa.text(
                "UPDATE broker_accounts SET ai_operating_mode = 'FULL_AI' WHERE full_ai_mode_enabled = TRUE"
            )
        )
    if not _has_column(inspector, "broker_accounts", "auto_breakeven_enabled"):
        op.add_column(
            "broker_accounts",
            sa.Column("auto_breakeven_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        )
    if not _has_column(inspector, "broker_accounts", "breakeven_trigger_pct"):
        op.add_column(
            "broker_accounts",
            sa.Column("breakeven_trigger_pct", sa.Float(), nullable=False, server_default="50.0"),
        )
    if not _has_column(inspector, "broker_accounts", "breakeven_offset_points"):
        op.add_column(
            "broker_accounts",
            sa.Column("breakeven_offset_points", sa.Float(), nullable=False, server_default="5.0"),
        )
    if not _has_column(inspector, "broker_accounts", "trailing_stop_enabled"):
        op.add_column(
            "broker_accounts",
            sa.Column("trailing_stop_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        )
    if not _has_column(inspector, "broker_accounts", "trailing_distance_points"):
        op.add_column(
            "broker_accounts",
            sa.Column("trailing_distance_points", sa.Float(), nullable=False, server_default="250.0"),
        )
    if not _has_column(inspector, "broker_accounts", "trailing_step_points"):
        op.add_column(
            "broker_accounts",
            sa.Column("trailing_step_points", sa.Float(), nullable=False, server_default="50.0"),
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    for col in (
        "trailing_step_points",
        "trailing_distance_points",
        "trailing_stop_enabled",
        "breakeven_offset_points",
        "breakeven_trigger_pct",
        "auto_breakeven_enabled",
        "ai_operating_mode",
        "ai_enabled",
    ):
        if _has_column(inspector, "broker_accounts", col):
            op.drop_column("broker_accounts", col)
