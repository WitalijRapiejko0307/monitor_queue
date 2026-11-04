"""trips table for manual border crossing timestamps.

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-04

"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: Union[str, None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

direction_enum = postgresql.ENUM("exit_by", "entry_by", name="direction", create_type=False)
trip_status_enum = postgresql.ENUM("open", "completed", "abandoned", name="tripstatus", create_type=False)


def _create_enum(name: str, labels: tuple[str, ...]) -> None:
    values = ", ".join(f"'{label}'" for label in labels)
    op.execute(
        sa.text(
            f"""
            DO $$ BEGIN
                CREATE TYPE {name} AS ENUM ({values});
            EXCEPTION
                WHEN duplicate_object THEN NULL;
            END $$;
            """
        )
    )


def upgrade() -> None:
    _create_enum("tripstatus", ("open", "completed", "abandoned"))
    op.create_table(
        "trips",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column(
            "crossing_point_id",
            sa.Integer(),
            sa.ForeignKey("crossing_points.id"),
            nullable=False,
        ),
        sa.Column("direction", direction_enum, nullable=False),
        sa.Column("plate", sa.String(length=12), nullable=False),
        sa.Column("zone_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("called_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("exited_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "call_confirmed",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column(
            "call_prompted",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column(
            "status",
            trip_status_enum,
            nullable=False,
            server_default="open",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_trips_user_id", "trips", ["user_id"])
    op.create_index("ix_trips_status", "trips", ["status"])
    op.create_index("ix_trips_crossing_point_id", "trips", ["crossing_point_id"])


def downgrade() -> None:
    op.drop_index("ix_trips_crossing_point_id", table_name="trips")
    op.drop_index("ix_trips_status", table_name="trips")
    op.drop_index("ix_trips_user_id", table_name="trips")
    op.drop_table("trips")
    op.execute(sa.text("DROP TYPE IF EXISTS tripstatus"))
