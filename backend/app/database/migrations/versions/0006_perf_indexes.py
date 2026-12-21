"""Add performance indexes for audit log filtering and assistant message analytics."""

from alembic import op

revision = "0006_perf_indexes"
down_revision = "0005_isbn"


def upgrade():
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_audit_created_at "
        "ON uth_library.audit (created_at DESC, id DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_audit_actor_id "
        "ON uth_library.audit (actor_id, id DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_messages_gap_lookup "
        "ON uth_library.messages (role, status, mode, id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_messages_assistant_created "
        "ON uth_library.messages (created_at DESC) WHERE role = 'assistant'"
    )


def downgrade():
    op.execute("DROP INDEX IF EXISTS uth_library.idx_messages_assistant_created")
    op.execute("DROP INDEX IF EXISTS uth_library.idx_messages_gap_lookup")
    op.execute("DROP INDEX IF EXISTS uth_library.idx_audit_actor_id")
    op.execute("DROP INDEX IF EXISTS uth_library.idx_audit_created_at")
