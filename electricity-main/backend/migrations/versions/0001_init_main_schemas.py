"""Create isolated Main schemas (raw, core, demo) and initial tables.

Revision ID: 0001_init_main_schemas
Revises:
Create Date: 2026-12-22
"""
from alembic import op

from app.database.connection import Base
from app.database import models  # noqa: F401

revision = "0001_init_main_schemas"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    for schema_name in ("raw", "core", "demo"):
        op.execute(f"CREATE SCHEMA IF NOT EXISTS {schema_name}")
    Base.metadata.create_all(bind=bind, checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind, checkfirst=True)
