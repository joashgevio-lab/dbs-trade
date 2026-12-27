"""Security hardening & multi-tenant MarketData isolation (DBS-SEC-003, DBS-SEC-007).

Revision ID: 0002_security_and_market_isolation
Revises: 0001_initial_schema
Create Date: 2026-12-27 15:00:00+00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002_security_and_market_isolation"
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
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("client_id", sa.String(length=128), nullable=False),
            sa.Column("nonce", sa.String(length=128), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("client_id", "nonce", name="uq_ea_nonces_client_nonce"),
        )
        op.create_index("ix_ea_nonces_client_id", "ea_nonces", ["client_id"])
        op.create_index("ix_ea_nonces_expires_at", "ea_nonces", ["expires_at"])

    if "ea_processed_events" not in existing_tables:
        op.create_table(
            "ea_processed_events",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column(
                "broker_account_id",
                sa.String(length=36),
                sa.ForeignKey("broker_accounts.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("event_idempotency_key", sa.String(length=160), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint(
                "broker_account_id",
                "event_idempotency_key",
                name="uq_ea_processed_events_account_key",
            ),
        )
        op.create_index("ix_ea_processed_events_broker_account_id", "ea_processed_events", ["broker_account_id"])

    if "market_data" in existing_tables:
        existing_uqs = {uq["name"] for uq in inspector.get_unique_constraints("market_data") if uq.get("name")}
        with op.batch_alter_table("market_data") as batch_op:
            if "uq_market_data_bar" in existing_uqs:
                batch_op.drop_constraint("uq_market_data_bar", type_="unique")
            if "uq_market_data_account_bar" not in existing_uqs:
                batch_op.create_unique_constraint(
                    "uq_market_data_account_bar",
                    ["broker_account_id", "symbol", "timeframe", "candle_time_utc", "data_source"],
                )
        existing_idx = {idx["name"] for idx in inspector.get_indexes("market_data") if idx.get("name")}
        if "ix_market_data_account_sym_tf_time" not in existing_idx:
            op.create_index(
                "ix_market_data_account_sym_tf_time",
                "market_data",
                ["broker_account_id", "symbol", "timeframe", "candle_time_utc"],
            )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "market_data" in existing_tables:
        existing_idx = {idx["name"] for idx in inspector.get_indexes("market_data") if idx.get("name")}
        if "ix_market_data_account_sym_tf_time" in existing_idx:
            op.drop_index("ix_market_data_account_sym_tf_time", table_name="market_data")
        existing_uqs = {uq["name"] for uq in inspector.get_unique_constraints("market_data") if uq.get("name")}
        with op.batch_alter_table("market_data") as batch_op:
            if "uq_market_data_account_bar" in existing_uqs:
                batch_op.drop_constraint("uq_market_data_account_bar", type_="unique")
            if "uq_market_data_bar" not in existing_uqs:
                batch_op.create_unique_constraint(
                    "uq_market_data_bar",
                    ["symbol", "timeframe", "candle_time_utc", "data_source"],
                )

    if "ea_processed_events" in existing_tables:
        op.drop_table("ea_processed_events")
    if "ea_nonces" in existing_tables:
        op.drop_table("ea_nonces")
