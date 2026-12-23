"""Give each reservation a pickup deadline and store one-time password reset codes."""

from alembic import op

revision = "0009_holds_and_password_reset"
down_revision = "0008_late_fees"


def upgrade():
    # A fresh import already has both because 0001 mirrors the complete layout.
    # Existing reservations stay NULL here; the app gives each one a full hold period when it first sees it.
    op.execute("ALTER TABLE uth_library.catalog_loans ADD COLUMN IF NOT EXISTS hold_until TEXT")
    op.execute(
        "CREATE INDEX idx_catalog_loans_waiting ON uth_library.catalog_loans (hold_until) "
        "WHERE status = 'reserved'"
    )
    op.execute(
        "CREATE TABLE IF NOT EXISTS uth_library.password_resets ("
        "user_id BIGINT PRIMARY KEY REFERENCES uth_library.users(id) ON DELETE CASCADE, "
        "code_hash TEXT NOT NULL, issued_at BIGINT NOT NULL, attempts BIGINT NOT NULL DEFAULT 0)"
    )


def downgrade():
    op.execute("DROP TABLE uth_library.password_resets")
    op.execute("ALTER TABLE uth_library.catalog_loans DROP COLUMN hold_until")
