"""Add background collection runs, forecast snapshots and 1-tap feedback.

Revision ID: 20261221_0003
Revises: 20261221_0002
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261221_0003"
down_revision: Union[str, None] = "20261221_0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("collection_runs"):
        op.create_table(
            "collection_runs",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("run_date", sa.Date(), nullable=False),
            sa.Column("slot", sa.String(length=32), nullable=False),
            sa.Column("status", sa.String(length=16), nullable=False, server_default="running"),
            sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("places_total", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("places_ok", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("error", sa.String(length=500), nullable=True),
            sa.UniqueConstraint("run_date", "slot", name="uq_collection_runs_date_slot"),
        )
    if not inspector.has_table("forecast_snapshots"):
        op.create_table(
            "forecast_snapshots",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("run_id", sa.Integer(), sa.ForeignKey("collection_runs.id", ondelete="SET NULL"), nullable=True),
            sa.Column("place_id", sa.String(length=64), sa.ForeignKey("places.id", ondelete="CASCADE"), nullable=False),
            sa.Column("target_date", sa.Date(), nullable=False),
            sa.Column("slot", sa.String(length=32), nullable=False),
            sa.Column("collected_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("grade", sa.String(length=16), nullable=False),
            sa.Column("points", sa.Integer(), nullable=False),
            sa.Column("reasons", sa.JSON(), nullable=False),
            sa.Column("weather", sa.JSON(), nullable=False),
        )
        op.create_index("ix_forecast_snapshots_place_id", "forecast_snapshots", ["place_id"])
        op.create_index("ix_forecast_snapshots_target_date", "forecast_snapshots", ["target_date"])
    if not inspector.has_table("feedback"):
        op.create_table(
            "feedback",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("place_id", sa.String(length=64), sa.ForeignKey("places.id", ondelete="CASCADE"), nullable=False),
            sa.Column("visit_date", sa.Date(), nullable=False),
            sa.Column("rating", sa.String(length=8), nullable=False),
            sa.Column("predicted_grade", sa.String(length=16), nullable=True),
            sa.Column("predicted_points", sa.Integer(), nullable=True),
            sa.Column("prediction_source", sa.String(length=16), nullable=False, server_default="none"),
            sa.Column("snapshot_id", sa.Integer(), sa.ForeignKey("forecast_snapshots.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("user_id", "place_id", "visit_date", name="uq_feedback_user_place_date"),
        )
        op.create_index("ix_feedback_user_id", "feedback", ["user_id"])


def downgrade() -> None:
    op.drop_table("feedback")
    op.drop_table("forecast_snapshots")
    op.drop_table("collection_runs")
