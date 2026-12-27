"""Security hardening migration: persistent EA nonces, EA event dedup, and per-account MarketData uniqueness.

Revision ID: 0002_security_hardening
Revises: 0001_initial_schema
Create Date: 2026-12-27 15:30:00+00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002_security_hardening"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "ea_nonces" not in existing_tables:
        op.create_table(
            "ea_nonces",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("ea_client_id", sa.String(64), nullable=False),
            sa.Column("nonce", sa.String(128), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("ea_client_id", "nonce", name="uq_ea_nonces_client_nonce"),
        )
        op.create_index("ix_ea_nonces_ea_client_id", "ea_nonces", ["ea_client_id"])
        op.create_index("ix_ea_nonces_expires_at", "ea_nonces", ["expires_at"])

    if "ea_processed_events" not in existing_tables:
        op.create_table(
            "ea_processed_events",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "broker_account_id",
                sa.String(36),
                sa.ForeignKey("broker_accounts.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("event_idempotency_key", sa.String(128), nullable=False),
            sa.Column("event_type", sa.String(32), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint(
                "broker_account_id",
                "event_idempotency_key",
                name="uq_ea_processed_events_account_key",
            ),
        )
        op.create_index("ix_ea_processed_events_broker_account_id", "ea_processed_events", ["broker_account_id"])
        op.create_index("ix_ea_processed_events_created_at", "ea_processed_events", ["created_at"])

    # Update MarketData unique constraint to include broker_account_id (DBS-SEC-007)
    if "market_data" in existing_tables and bind.dialect.name == "postgresql":
        uqs = {u["name"] for u in inspector.get_unique_constraints("market_data")}
        if "uq_market_data_bar" in uqs:
            op.drop_constraint("uq_market_data_bar", "market_data", type_="unique")
        if "uq_market_data_account_bar" not in uqs:
            op.create_unique_constraint(
                "uq_market_data_account_bar",
                "market_data",
                ["broker_account_id", "symbol", "timeframe", "candle_time_utc", "data_source"],
            )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())
    if "ea_processed_events" in existing_tables:
        op.drop_table("ea_processed_events")
    if "ea_nonces" in existing_tables:
        op.drop_table("ea_nonces")
