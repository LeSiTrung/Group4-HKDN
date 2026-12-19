"""Relational library schema imported from SQLite v4 or uth_sync."""

from pathlib import Path

from alembic import op

revision = "0001_library"
down_revision = None


def upgrade():
    ddl = Path(__file__).with_suffix(".sql").read_text(encoding="utf-8")
    op.get_bind().exec_driver_sql(ddl)


def downgrade():
    raise RuntimeError("Restore the verified snapshot to a separate database")
