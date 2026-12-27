"""DBS TRADE v2.0.3 — Advanced Strategy Management & Five-Mode Risk Control (Additive Migration).

Revision ID: 0004_strategy_risk_modes
Revises: 0003_full_ai_analysis_mode
Create Date: 2026-12-27
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0004_strategy_risk_modes"
down_revision = "0003_full_ai_analysis_mode"
branch_labels = None
depends_on = None


def _has_column(inspector: sa.Inspector, table: str, column: str) -> bool:
    return any(col["name"] == column for col in inspector.get_columns(table))


def _has_index(inspector: sa.Inspector, table: str, index_name: str) -> bool:
    return any(idx["name"] == index_name for idx in inspector.get_indexes(table))


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    # 1. strategies: soft-delete & status columns
    if not _has_column(inspector, "strategies", "status"):
        op.add_column("strategies", sa.Column("status", sa.String(24), nullable=False, server_default="ENABLED"))
    if not _has_column(inspector, "strategies", "is_deleted"):
        op.add_column("strategies", sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default=sa.false()))
    if not _has_column(inspector, "strategies", "deleted_at"):
        op.add_column("strategies", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))
    if not _has_index(inspector, "strategies", "ix_strategies_is_deleted"):
        op.create_index("ix_strategies_is_deleted", "strategies", ["is_deleted"])

    # 2. trade_cycles: strategy_id & risk_mode_locked
    if not _has_column(inspector, "trade_cycles", "strategy_id"):
        op.add_column("trade_cycles", sa.Column("strategy_id", sa.String(36), nullable=True))
    if not _has_index(inspector, "trade_cycles", "ix_trade_cycles_strategy_id"):
        op.create_index("ix_trade_cycles_strategy_id", "trade_cycles", ["strategy_id"])
    if not _has_column(inspector, "trade_cycles", "risk_mode_locked"):
        op.add_column("trade_cycles", sa.Column("risk_mode_locked", sa.String(24), nullable=False, server_default="PROTECTED"))

    # 3. risk_assessments: risk_mode, disabled_policies_json, mandatory_checks_json, effective_config_json
    if not _has_column(inspector, "risk_assessments", "risk_mode"):
        op.add_column("risk_assessments", sa.Column("risk_mode", sa.String(24), nullable=False, server_default="PROTECTED"))
    if not _has_column(inspector, "risk_assessments", "disabled_policies_json"):
        op.add_column("risk_assessments", sa.Column("disabled_policies_json", sa.JSON(), nullable=False, server_default="[]"))
    if not _has_column(inspector, "risk_assessments", "mandatory_checks_json"):
        op.add_column("risk_assessments", sa.Column("mandatory_checks_json", sa.JSON(), nullable=False, server_default="[]"))
    if not _has_column(inspector, "risk_assessments", "effective_config_json"):
        op.add_column("risk_assessments", sa.Column("effective_config_json", sa.JSON(), nullable=True))

    # 4. risk_settings: 5-mode operating columns (NEVER auto-enable OFF; existing rows default to PROTECTED)
    if not _has_column(inspector, "risk_settings", "risk_mode"):
        op.add_column("risk_settings", sa.Column("risk_mode", sa.String(24), nullable=False, server_default="PROTECTED"))
    if not _has_column(inspector, "risk_settings", "pending_risk_mode"):
        op.add_column("risk_settings", sa.Column("pending_risk_mode", sa.String(24), nullable=True))
    if not _has_column(inspector, "risk_settings", "parameter_states_json"):
        op.add_column("risk_settings", sa.Column("parameter_states_json", sa.JSON(), nullable=False, server_default="{}"))
    if not _has_column(inspector, "risk_settings", "aggressive_acknowledged"):
        op.add_column("risk_settings", sa.Column("aggressive_acknowledged", sa.Boolean(), nullable=False, server_default=sa.false()))
    if not _has_column(inspector, "risk_settings", "aggressive_acknowledged_at"):
        op.add_column("risk_settings", sa.Column("aggressive_acknowledged_at", sa.DateTime(timezone=True), nullable=True))
    if not _has_column(inspector, "risk_settings", "off_acknowledged"):
        op.add_column("risk_settings", sa.Column("off_acknowledged", sa.Boolean(), nullable=False, server_default=sa.false()))
    if not _has_column(inspector, "risk_settings", "off_acknowledged_at"):
        op.add_column("risk_settings", sa.Column("off_acknowledged_at", sa.DateTime(timezone=True), nullable=True))
    if not _has_column(inspector, "risk_settings", "off_activated_by_user_id"):
        op.add_column("risk_settings", sa.Column("off_activated_by_user_id", sa.String(36), nullable=True))
    if not _has_column(inspector, "risk_settings", "mode_updated_at"):
        op.add_column("risk_settings", sa.Column("mode_updated_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    for col in (
        "mode_updated_at",
        "off_activated_by_user_id",
        "off_acknowledged_at",
        "off_acknowledged",
        "aggressive_acknowledged_at",
        "aggressive_acknowledged",
        "parameter_states_json",
        "pending_risk_mode",
        "risk_mode",
    ):
        if _has_column(inspector, "risk_settings", col):
            op.drop_column("risk_settings", col)

    for col in ("effective_config_json", "mandatory_checks_json", "disabled_policies_json", "risk_mode"):
        if _has_column(inspector, "risk_assessments", col):
            op.drop_column("risk_assessments", col)

    if _has_column(inspector, "trade_cycles", "risk_mode_locked"):
        op.drop_column("trade_cycles", "risk_mode_locked")
    if _has_index(inspector, "trade_cycles", "ix_trade_cycles_strategy_id"):
        op.drop_index("ix_trade_cycles_strategy_id", table_name="trade_cycles")
    if _has_column(inspector, "trade_cycles", "strategy_id"):
        op.drop_column("trade_cycles", "strategy_id")

    if _has_index(inspector, "strategies", "ix_strategies_is_deleted"):
        op.drop_index("ix_strategies_is_deleted", table_name="strategies")
    for col in ("deleted_at", "is_deleted", "status"):
        if _has_column(inspector, "strategies", col):
            op.drop_column("strategies", col)
