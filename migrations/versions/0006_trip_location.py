"""trip GPS points, checkpoint contours, location nudge timestamp.

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-04

"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006"
down_revision: Union[str, None] = "0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

direction_enum = postgresql.ENUM("exit_by", "entry_by", name="direction", create_type=False)


def upgrade() -> None:
    op.add_column(
        "trips",
        sa.Column("last_location_nudge_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "trip_points",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "trip_id",
            sa.Integer(),
            sa.ForeignKey("trips.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
    )
    op.create_index("ix_trip_points_trip_id", "trip_points", ["trip_id"])

    op.create_table(
        "checkpoint_contours",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "crossing_point_id",
            sa.Integer(),
            sa.ForeignKey("crossing_points.id"),
            nullable=False,
        ),
        sa.Column("direction", direction_enum, nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("polygon", postgresql.JSONB(), nullable=False),
        sa.CheckConstraint("kind IN ('zone', 'exit')", name="ck_checkpoint_contours_kind"),
        sa.UniqueConstraint(
            "crossing_point_id",
            "direction",
            "kind",
            name="uq_checkpoint_contours_point_direction_kind",
        ),
    )


def downgrade() -> None:
    op.drop_table("checkpoint_contours")
    op.drop_index("ix_trip_points_trip_id", table_name="trip_points")
    op.drop_table("trip_points")
    op.drop_column("trips", "last_location_nudge_at")
