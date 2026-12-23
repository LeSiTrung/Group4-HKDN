"""Record the late fee of each returned loan and whether the desk collected or waived it."""

from alembic import op

revision = "0008_late_fees"
down_revision = "0007_pg_perf_tuning"


def upgrade():
    # A fresh import already has these columns because 0001 mirrors the complete layout.
    # On an existing database, constant defaults avoid rewriting the loan table.
    op.execute(
        "ALTER TABLE uth_library.catalog_loans "
        "ADD COLUMN IF NOT EXISTS fee_days BIGINT NOT NULL DEFAULT 0 CHECK (fee_days >= 0), "
        "ADD COLUMN IF NOT EXISTS fee_amount BIGINT NOT NULL DEFAULT 0 CHECK (fee_amount >= 0), "
        "ADD COLUMN IF NOT EXISTS fee_status TEXT NOT NULL DEFAULT 'none' "
        "CHECK (fee_status IN ('none', 'unpaid', 'paid', 'waived')), "
        "ADD COLUMN IF NOT EXISTS fee_settled_at TIMESTAMPTZ, "
        "ADD COLUMN IF NOT EXISTS fee_note TEXT"
    )
    op.execute(
        "CREATE INDEX idx_catalog_loans_unpaid_fee ON uth_library.catalog_loans (user_id) "
        "WHERE fee_status = 'unpaid'"
    )


def downgrade():
    op.execute(
        "ALTER TABLE uth_library.catalog_loans "
        "DROP COLUMN fee_note, DROP COLUMN fee_settled_at, DROP COLUMN fee_status, "
        "DROP COLUMN fee_amount, DROP COLUMN fee_days"
    )
