"""DBS TRADE v2.2.3 — Custom Full-AI & Dual-AI Analysis Playbook column on broker_accounts.

Revision ID: 0009_v223_custom_ai_playbook
Revises: 0008_v211_security_indexes
Create Date: 2026-12-30
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0009_v223_custom_ai_playbook"
down_revision = "0008_v211_security_indexes"
branch_labels = None
depends_on = None


def _has_column(inspector: sa.Inspector, table: str, column: str) -> bool:
    if table not in inspector.get_table_names():
        return False
    return any(col.get("name") == column for col in inspector.get_columns(table))


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not _has_column(inspector, "broker_accounts", "ai_custom_playbook_json"):
        op.add_column("broker_accounts", sa.Column("ai_custom_playbook_json", sa.JSON(), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if _has_column(inspector, "broker_accounts", "ai_custom_playbook_json"):
        op.drop_column("broker_accounts", "ai_custom_playbook_json")
