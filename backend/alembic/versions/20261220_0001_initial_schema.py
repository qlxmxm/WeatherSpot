"""Create the initial Weather Spot database schema.

Revision ID: 20261220_0001
Revises:
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261220_0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not inspector.has_table("places"):
        op.create_table(
            "places",
            sa.Column("id", sa.String(length=64), primary_key=True),
            sa.Column("name", sa.String(length=120), nullable=False),
            sa.Column("area", sa.String(length=120), nullable=False),
            sa.Column("kind", sa.String(length=80), nullable=False),
            sa.Column("distance_km", sa.Float(), nullable=False),
            sa.Column("tags", sa.JSON(), nullable=False),
            sa.Column("themes", sa.JSON(), nullable=False),
            sa.Column("description", sa.String(length=500), nullable=False),
            sa.Column("emoji", sa.String(length=16), nullable=False, server_default="??"),
            sa.Column("color", sa.String(length=24), nullable=False, server_default="sage"),
            sa.Column("latitude", sa.Float(), nullable=True),
            sa.Column("longitude", sa.Float(), nullable=True),
            sa.Column("osm_id", sa.String(length=80), nullable=True),
            sa.Column("source", sa.String(length=24), nullable=False, server_default="sample"),
        )
    else:
        place_columns = {column["name"] for column in inspector.get_columns("places")}
        for column in ("latitude", "longitude"):
            if column not in place_columns:
                op.add_column("places", sa.Column(column, sa.Float(), nullable=True))
        if "osm_id" not in place_columns:
            op.add_column("places", sa.Column("osm_id", sa.String(length=80), nullable=True))
        if "source" not in place_columns:
            op.add_column("places", sa.Column("source", sa.String(length=24), nullable=False, server_default="sample"))

    if not inspector.has_table("users"):
        op.create_table(
            "users",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("email", sa.String(length=320), nullable=False),
            sa.Column("password_hash", sa.String(length=512), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
    user_indexes = {index["name"] for index in sa.inspect(bind).get_indexes("users")}
    if "ix_users_email" not in user_indexes:
        op.create_index("ix_users_email", "users", ["email"], unique=True)

    if not sa.inspect(bind).has_table("favorites"):
        op.create_table(
            "favorites",
            sa.Column("user_id", sa.Integer(), nullable=False),
            sa.Column("place_id", sa.String(length=64), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.ForeignKeyConstraint(["place_id"], ["places.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("user_id", "place_id"),
        )

def downgrade() -> None:
    # Keep the baseline tables and user data intact; later revisions can be reversed individually.
    pass
