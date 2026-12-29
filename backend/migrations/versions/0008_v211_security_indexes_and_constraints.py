"""DBS TRADE v2.1.1 — Composite performance & security audit indexes.

Revision ID: 0008_v211_security_indexes
Revises: 0007_v210_dual_ai_consensus
Create Date: 2026-12-29
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0008_v211_security_indexes"
down_revision = "0007_v210_dual_ai_consensus"
branch_labels = None
depends_on = None

INDEX_SPECS: list[tuple[str, str, list[str]]] = [
    ("ix_sessions_device_id", "sessions", ["device_id"]),
    ("ix_mt5_connections_connection_status", "mt5_connections", ["connection_status"]),
    ("ix_vps_heartbeats_account_received", "vps_heartbeats", ["broker_account_id", "received_at"]),
    ("ix_account_snapshots_account_created", "account_snapshots", ["broker_account_id", "created_at"]),
    ("ix_deals_account_deal_time", "deals", ["broker_account_id", "deal_time_utc"]),
    ("ix_ai_usage_user_created", "ai_usage", ["user_id", "created_at"]),
    ("ix_audit_logs_user_created", "audit_logs", ["user_id", "created_at"]),
    ("ix_notifications_user_read_created", "notifications", ["user_id", "is_read", "created_at"]),
    ("ix_ai_analyses_account_mode_created", "ai_analyses", ["broker_account_id", "analysis_mode", "created_at"]),
]


def _has_table(inspector: sa.Inspector, table: str) -> bool:
    return table in inspector.get_table_names()


def _has_index(inspector: sa.Inspector, table: str, index_name: str) -> bool:
    return any(idx.get("name") == index_name for idx in inspector.get_indexes(table))


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    for idx_name, table_name, cols in INDEX_SPECS:
        if _has_table(inspector, table_name) and not _has_index(inspector, table_name, idx_name):
            op.create_index(idx_name, table_name, cols, unique=False)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    for idx_name, table_name, _cols in reversed(INDEX_SPECS):
        if _has_table(inspector, table_name) and _has_index(inspector, table_name, idx_name):
            op.drop_index(idx_name, table_name=table_name)
