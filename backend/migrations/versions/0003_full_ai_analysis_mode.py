"""Additive schema migration for DBS TRADE v2.0.2 — FULL AI ANALYSIS MODE.

Revision ID: 0003_full_ai_analysis_mode
Revises: 0002_security_hardening
Create Date: 2026-12-27 22:20:00+00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003_full_ai_analysis_mode"
down_revision = "0002_security_hardening"
branch_labels = None
depends_on = None


def _add_column_if_missing(table: str, column: sa.Column, existing_cols: set[str]) -> None:
    if column.name not in existing_cols:
        op.add_column(table, column)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "broker_accounts" in tables:
        cols = {c["name"] for c in inspector.get_columns("broker_accounts")}
        _add_column_if_missing(
            "broker_accounts",
            sa.Column("full_ai_mode_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
            cols,
        )
        _add_column_if_missing(
            "broker_accounts",
            sa.Column("market_execution_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
            cols,
        )
        _add_column_if_missing(
            "broker_accounts",
            sa.Column("live_market_execution_confirmed_at", sa.DateTime(timezone=True), nullable=True),
            cols,
        )
        _add_column_if_missing(
            "broker_accounts",
            sa.Column("max_pending_modifications", sa.Integer(), nullable=False, server_default="3"),
            cols,
        )
        _add_column_if_missing(
            "broker_accounts",
            sa.Column("pending_reanalysis_cooldown_sec", sa.Integer(), nullable=False, server_default="120"),
            cols,
        )
        _add_column_if_missing(
            "broker_accounts",
            sa.Column("max_market_slippage_points", sa.Float(), nullable=False, server_default="25.0"),
            cols,
        )

    if "pending_orders" in tables:
        cols = {c["name"] for c in inspector.get_columns("pending_orders")}
        _add_column_if_missing(
            "pending_orders",
            sa.Column("modification_count", sa.Integer(), nullable=False, server_default="0"),
            cols,
        )
        _add_column_if_missing(
            "pending_orders",
            sa.Column("last_reanalyzed_at", sa.DateTime(timezone=True), nullable=True),
            cols,
        )
        _add_column_if_missing(
            "pending_orders",
            sa.Column("thesis_status", sa.String(24), nullable=False, server_default="VALID"),
            cols,
        )
        _add_column_if_missing(
            "pending_orders",
            sa.Column("last_ai_action", sa.String(24), nullable=True),
            cols,
        )
        _add_column_if_missing(
            "pending_orders",
            sa.Column("entry_thesis_json", sa.JSON(), nullable=True),
            cols,
        )

    if "ai_analyses" in tables:
        cols = {c["name"] for c in inspector.get_columns("ai_analyses")}
        _add_column_if_missing(
            "ai_analyses",
            sa.Column("broker_account_id", sa.String(36), nullable=True),
            cols,
        )
        _add_column_if_missing(
            "ai_analyses",
            sa.Column("analysis_mode", sa.String(24), nullable=False, server_default="SCANNER_CONFIRM"),
            cols,
        )
        _add_column_if_missing(
            "ai_analyses",
            sa.Column("correlation_id", sa.String(64), nullable=True),
            cols,
        )
        _add_column_if_missing(
            "ai_analyses",
            sa.Column("symbol", sa.String(32), nullable=True),
            cols,
        )
        _add_column_if_missing(
            "ai_analyses",
            sa.Column("market_bias", sa.String(16), nullable=True),
            cols,
        )
        _add_column_if_missing(
            "ai_analyses",
            sa.Column("market_condition", sa.String(24), nullable=True),
            cols,
        )
        _add_column_if_missing(
            "ai_analyses",
            sa.Column("timeframe", sa.String(16), nullable=True),
            cols,
        )
        _add_column_if_missing(
            "ai_analyses",
            sa.Column("entry_type", sa.String(16), nullable=True),
            cols,
        )
        _add_column_if_missing(
            "ai_analyses",
            sa.Column("risk_status", sa.String(32), nullable=True),
            cols,
        )
        _add_column_if_missing(
            "ai_analyses",
            sa.Column("analysis_details_json", sa.JSON(), nullable=True),
            cols,
        )
        _add_column_if_missing(
            "ai_analyses",
            sa.Column("valid_until", sa.DateTime(timezone=True), nullable=True),
            cols,
        )

    if "pending_order_evaluations" not in tables:
        op.create_table(
            "pending_order_evaluations",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("correlation_id", sa.String(64), nullable=False),
            sa.Column(
                "broker_account_id",
                sa.String(36),
                sa.ForeignKey("broker_accounts.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "trade_cycle_id",
                sa.String(36),
                sa.ForeignKey("trade_cycles.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column(
                "pending_order_id",
                sa.String(36),
                sa.ForeignKey("pending_orders.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("broker_ticket", sa.BigInteger(), nullable=True),
            sa.Column("symbol", sa.String(32), nullable=False),
            sa.Column("trigger_reason", sa.String(64), nullable=False),
            sa.Column("ai_action", sa.String(24), nullable=False),
            sa.Column("thesis_status", sa.String(24), nullable=False),
            sa.Column("confidence", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column("previous_entry", sa.Float(), nullable=True),
            sa.Column("previous_sl", sa.Float(), nullable=True),
            sa.Column("previous_tp", sa.Float(), nullable=True),
            sa.Column("proposed_entry", sa.Float(), nullable=True),
            sa.Column("proposed_sl", sa.Float(), nullable=True),
            sa.Column("proposed_tp", sa.Float(), nullable=True),
            sa.Column("reason", sa.Text(), nullable=False, server_default=""),
            sa.Column("invalidation_reason", sa.Text(), nullable=False, server_default=""),
            sa.Column("risk_approved", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("risk_rejection_reasons_json", sa.JSON(), nullable=True),
            sa.Column("execution_status", sa.String(32), nullable=False, server_default="RECORDED"),
            sa.Column("ai_provider_slug", sa.String(32), nullable=True),
            sa.Column("ai_model_id", sa.String(128), nullable=True),
            sa.Column("market_context_json", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_poe_broker_account_id", "pending_order_evaluations", ["broker_account_id"])
        op.create_index("ix_poe_correlation_id", "pending_order_evaluations", ["correlation_id"])
        op.create_index("ix_poe_created_at", "pending_order_evaluations", ["created_at"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    if "pending_order_evaluations" in tables:
        op.drop_table("pending_order_evaluations")
