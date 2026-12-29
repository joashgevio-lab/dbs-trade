"""DBS TRADE v2.1.0 — Dual-AI Institutional Trading Intelligence (Config & Consensus Runs).

Revision ID: 0007_v210_dual_ai_consensus
Revises: 0006_v204_ai_modes_be_trailing
Create Date: 2026-12-29
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0007_v210_dual_ai_consensus"
down_revision = "0006_v204_ai_modes_be_trailing"
branch_labels = None
depends_on = None


def _has_column(inspector: sa.Inspector, table: str, column: str) -> bool:
    return any(col["name"] == column for col in inspector.get_columns(table))


def _has_table(inspector: sa.Inspector, table: str) -> bool:
    return table in inspector.get_table_names()


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    broker_cols = [
        ("dual_ai_execution_mode", sa.Column("dual_ai_execution_mode", sa.String(24), nullable=False, server_default="ANALYSIS_ONLY")),
        ("dual_ai_scanner_prefilter", sa.Column("dual_ai_scanner_prefilter", sa.Boolean(), nullable=False, server_default=sa.false())),
        ("dual_ai_auto_reanalysis", sa.Column("dual_ai_auto_reanalysis", sa.Boolean(), nullable=False, server_default=sa.true())),
        ("dual_ai_timeout_sec", sa.Column("dual_ai_timeout_sec", sa.Integer(), nullable=False, server_default="45")),
        ("dual_ai_max_retries", sa.Column("dual_ai_max_retries", sa.Integer(), nullable=False, server_default="1")),
        ("dual_ai_signal_ttl_sec", sa.Column("dual_ai_signal_ttl_sec", sa.Integer(), nullable=False, server_default="300")),
        ("dual_ai_min_confidence", sa.Column("dual_ai_min_confidence", sa.Float(), nullable=False, server_default="65.0")),
        ("dual_ai_max_price_drift_points", sa.Column("dual_ai_max_price_drift_points", sa.Float(), nullable=False, server_default="150.0")),
        ("dual_ai_ai1_credential_id", sa.Column("dual_ai_ai1_credential_id", sa.String(36), nullable=True)),
        ("dual_ai_ai1_provider_slug", sa.Column("dual_ai_ai1_provider_slug", sa.String(32), nullable=True)),
        ("dual_ai_ai1_model_id", sa.Column("dual_ai_ai1_model_id", sa.String(128), nullable=True)),
        ("dual_ai_ai2_credential_id", sa.Column("dual_ai_ai2_credential_id", sa.String(36), nullable=True)),
        ("dual_ai_ai2_provider_slug", sa.Column("dual_ai_ai2_provider_slug", sa.String(32), nullable=True)),
        ("dual_ai_ai2_model_id", sa.Column("dual_ai_ai2_model_id", sa.String(128), nullable=True)),
        ("analytics_reset_at", sa.Column("analytics_reset_at", sa.DateTime(timezone=True), nullable=True)),
    ]
    for col_name, col_def in broker_cols:
        if not _has_column(inspector, "broker_accounts", col_name):
            op.add_column("broker_accounts", col_def)

    if not _has_table(inspector, "dual_ai_consensus_runs"):
        op.create_table(
            "dual_ai_consensus_runs",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("correlation_id", sa.String(64), nullable=False, unique=True),
            sa.Column(
                "broker_account_id",
                sa.String(36),
                sa.ForeignKey("broker_accounts.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "user_id",
                sa.String(36),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "trade_cycle_id",
                sa.String(36),
                sa.ForeignKey("trade_cycles.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("trade_command_id", sa.String(64), nullable=True),
            sa.Column("symbol", sa.String(32), nullable=False),
            sa.Column("timeframe", sa.String(16), nullable=False, server_default="M5"),
            sa.Column("trigger_reason", sa.String(64), nullable=False, server_default="MANUAL_USER_ANALYSIS"),
            sa.Column("execution_mode", sa.String(24), nullable=False, server_default="ANALYSIS_ONLY"),
            sa.Column("snapshot_hash", sa.String(64), nullable=False, server_default=""),
            sa.Column("snapshot_bid", sa.Float(), nullable=True),
            sa.Column("snapshot_ask", sa.Float(), nullable=True),
            sa.Column("snapshot_spread_points", sa.Float(), nullable=True),
            sa.Column("snapshot_timestamp_utc", sa.DateTime(timezone=True), nullable=True),
            # AI 1 — Primary Market Analyst
            sa.Column("ai1_provider_slug", sa.String(32), nullable=False, server_default="none"),
            sa.Column("ai1_model_id", sa.String(128), nullable=False, server_default="none"),
            sa.Column("ai1_status", sa.String(24), nullable=False, server_default="PENDING"),
            sa.Column("ai1_direction", sa.String(16), nullable=False, server_default="NO_TRADE"),
            sa.Column("ai1_order_type", sa.String(16), nullable=False, server_default="NONE"),
            sa.Column("ai1_entry_price", sa.Float(), nullable=True),
            sa.Column("ai1_entry_zone_low", sa.Float(), nullable=True),
            sa.Column("ai1_entry_zone_high", sa.Float(), nullable=True),
            sa.Column("ai1_stop_loss", sa.Float(), nullable=True),
            sa.Column("ai1_take_profit_1", sa.Float(), nullable=True),
            sa.Column("ai1_take_profit_2", sa.Float(), nullable=True),
            sa.Column("ai1_take_profit_3", sa.Float(), nullable=True),
            sa.Column("ai1_risk_reward", sa.Float(), nullable=True),
            sa.Column("ai1_confidence", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column("ai1_reason", sa.Text(), nullable=False, server_default=""),
            sa.Column("ai1_invalidation", sa.Text(), nullable=False, server_default=""),
            sa.Column("ai1_analysis_json", sa.JSON(), nullable=True),
            sa.Column("ai1_latency_ms", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("ai1_prompt_tokens", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("ai1_completion_tokens", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("ai1_total_tokens", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("ai1_estimated_cost_usd", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column("ai1_error_code", sa.String(64), nullable=True),
            # AI 2 — Independent Market Validator
            sa.Column("ai2_provider_slug", sa.String(32), nullable=False, server_default="none"),
            sa.Column("ai2_model_id", sa.String(128), nullable=False, server_default="none"),
            sa.Column("ai2_status", sa.String(24), nullable=False, server_default="PENDING"),
            sa.Column("ai2_blind_bias", sa.String(16), nullable=True),
            sa.Column("ai2_blind_tradable", sa.Boolean(), nullable=True),
            sa.Column("ai2_blind_confidence", sa.Float(), nullable=True),
            sa.Column("ai2_blind_summary", sa.Text(), nullable=False, server_default=""),
            sa.Column("ai2_blind_trap_risk", sa.Text(), nullable=False, server_default=""),
            sa.Column("ai2_verdict", sa.String(16), nullable=False, server_default="WAIT"),
            sa.Column("ai2_direction_agreed", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("ai2_confidence", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column("ai2_critique", sa.Text(), nullable=False, server_default=""),
            sa.Column("ai2_differences_json", sa.JSON(), nullable=True),
            sa.Column("ai2_stage2_called", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("ai2_analysis_json", sa.JSON(), nullable=True),
            sa.Column("ai2_latency_ms", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("ai2_prompt_tokens", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("ai2_completion_tokens", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("ai2_total_tokens", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("ai2_estimated_cost_usd", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column("ai2_error_code", sa.String(64), nullable=True),
            # Consensus & Execution Lifecycle
            sa.Column("consensus_status", sa.String(32), nullable=False, server_default="HOLD_ERROR"),
            sa.Column("consensus_direction", sa.String(16), nullable=False, server_default="NONE"),
            sa.Column("consensus_reason", sa.Text(), nullable=False, server_default=""),
            sa.Column("signal_valid_until", sa.DateTime(timezone=True), nullable=True),
            sa.Column("approval_status", sa.String(24), nullable=False, server_default="NOT_REQUIRED"),
            sa.Column("approved_by_user_id", sa.String(36), nullable=True),
            sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("execution_status", sa.String(32), nullable=False, server_default="ANALYSIS_ONLY"),
            sa.Column("execution_price", sa.Float(), nullable=True),
            sa.Column("risk_status", sa.String(32), nullable=True),
            sa.Column("risk_rejections_json", sa.JSON(), nullable=True),
            sa.Column("reanalysis_of_run_id", sa.String(36), nullable=True),
            sa.Column("total_latency_ms", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("total_tokens", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("total_estimated_cost_usd", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_dual_ai_runs_corr", "dual_ai_consensus_runs", ["correlation_id"], unique=True)
        op.create_index("ix_dual_ai_runs_account_created", "dual_ai_consensus_runs", ["broker_account_id", "created_at"])
        op.create_index("ix_dual_ai_runs_cycle", "dual_ai_consensus_runs", ["trade_cycle_id"])
        op.create_index("ix_dual_ai_runs_status", "dual_ai_consensus_runs", ["consensus_status"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if _has_table(inspector, "dual_ai_consensus_runs"):
        op.drop_table("dual_ai_consensus_runs")

    for col_name in (
        "analytics_reset_at",
        "dual_ai_ai2_model_id",
        "dual_ai_ai2_provider_slug",
        "dual_ai_ai2_credential_id",
        "dual_ai_ai1_model_id",
        "dual_ai_ai1_provider_slug",
        "dual_ai_ai1_credential_id",
        "dual_ai_max_price_drift_points",
        "dual_ai_min_confidence",
        "dual_ai_signal_ttl_sec",
        "dual_ai_max_retries",
        "dual_ai_timeout_sec",
        "dual_ai_auto_reanalysis",
        "dual_ai_scanner_prefilter",
        "dual_ai_execution_mode",
    ):
        if _has_column(inspector, "broker_accounts", col_name):
            op.drop_column("broker_accounts", col_name)
