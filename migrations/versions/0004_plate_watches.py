"""plate_watches table for per-plate queue monitoring.

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-04

"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: Union[str, None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

subscription_status_enum = postgresql.ENUM(
    "pending_payment",
    "active",
    "alerting",
    "fulfilled",
    "expired",
    "cancelled",
    "error",
    name="subscriptionstatus",
    create_type=False,
)


def upgrade() -> None:
    op.create_table(
        "plate_watches",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column(
            "crossing_point_id",
            sa.Integer(),
            sa.ForeignKey("crossing_points.id"),
            nullable=False,
        ),
        sa.Column("plate", sa.String(length=12), nullable=False),
        sa.Column("threshold", sa.Integer(), nullable=False),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("window_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "status",
            subscription_status_enum,
            nullable=False,
            server_default="active",
        ),
        sa.Column(
            "consecutive_failures",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "outage_alert_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_plate_watches_user_id", "plate_watches", ["user_id"])
    op.create_index("ix_plate_watches_crossing_point_id", "plate_watches", ["crossing_point_id"])
    op.create_index("ix_plate_watches_status", "plate_watches", ["status"])


def downgrade() -> None:
    op.drop_index("ix_plate_watches_status", table_name="plate_watches")
    op.drop_index("ix_plate_watches_crossing_point_id", table_name="plate_watches")
    op.drop_index("ix_plate_watches_user_id", table_name="plate_watches")
    op.drop_table("plate_watches")
