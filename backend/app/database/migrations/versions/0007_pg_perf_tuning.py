"""Tune PostgreSQL indexes, HOT fillfactor, and set-based book_search triggers."""

from alembic import op

revision = "0007_pg_perf_tuning"
down_revision = "0006_perf_indexes"

_ISBN_FIELDS = (
    "b.title || ' ' || b.subjects || ' ' || b.description || ' ' "
    "|| coalesce(m.subjects, '') || ' ' || coalesce(m.summary, '')"
)


def _pg_trgm_schema() -> str:
    return (
        op.get_bind()
        .exec_driver_sql(
            "SELECT extnamespace::regnamespace::text FROM pg_extension WHERE extname='pg_trgm'"
        )
        .scalar_one()
    )


def upgrade():
    # Drop unused GIN trigram indexes on book_search; fuzzy search queries search_text
    # (book_search_text_trgm) and admin search queries admin_text (book_search_admin_trgm).
    op.execute("DROP INDEX IF EXISTS uth_library.book_search_title_trgm")
    op.execute("DROP INDEX IF EXISTS uth_library.book_search_author_trgm")

    # Support UTF-8 prefix filters (e.g. a.action LIKE 'book.%') on audit log category tabs.
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_audit_action_pattern "
        "ON uth_library.audit (action text_pattern_ops, id DESC)"
    )

    # Compact partial index for live availability and admin active-loan counts.
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_catalog_loans_active_book "
        "ON uth_library.catalog_loans (book_id) "
        "WHERE status IN ('reserved', 'checked_out')"
    )

    # Reserve page space on high-churn tables to favor PostgreSQL HOT updates and limit bloat.
    op.execute("ALTER TABLE uth_library.runtime_nodes SET (fillfactor = 70)")
    op.execute("ALTER TABLE uth_library.vector_outbox SET (fillfactor = 70)")
    op.execute("ALTER TABLE uth_library.catalog_revision SET (fillfactor = 50)")
    op.execute("ALTER TABLE uth_library.knowledge_revision SET (fillfactor = 50)")
    op.execute("ALTER TABLE uth_library.catalog_stock SET (fillfactor = 80)")

    # Replace per-row book_search sync triggers with set-based statement transition triggers
    # so bulk OPAC/file imports synchronize search vectors in one SQL statement per batch.
    conn = op.get_bind()
    conn.exec_driver_sql(
        f"""
        CREATE OR REPLACE FUNCTION uth_library.refresh_book_search_ids(target_ids bigint[])
        RETURNS void LANGUAGE sql AS $$
            INSERT INTO uth_library.book_search (
                book_id, published, kind, search_vector,
                title_text, author_text, admin_text, search_text, isbns
            )
            SELECT
                b.id,
                b.published,
                b.kind,
                uth_library.catalog_vector(
                    b.title,
                    b.author,
                    b.subjects || ' ' || coalesce(m.subjects, ''),
                    b.year || ' ' || b.description || ' ' || coalesce(m.summary, '')
                ),
                uth_library.fold_catalog(b.title),
                uth_library.fold_catalog(b.author),
                uth_library.fold_catalog(b.title || ' ' || b.author || ' ' || b.subjects),
                left(uth_library.fold_catalog(
                    b.title || ' ' || b.author || ' ' || b.year || ' ' || b.subjects || ' '
                    || b.description || ' ' || coalesce(m.subjects, '') || ' ' || coalesce(m.summary, '')
                ), 48000),
                uth_library.extract_isbns({_ISBN_FIELDS})
            FROM uth_library.books b
            LEFT JOIN uth_library.book_marc m ON m.book_id = b.id AND m.source_url = b.source_url
            WHERE b.id = ANY(target_ids)
            ON CONFLICT (book_id) DO UPDATE SET
                published = EXCLUDED.published,
                kind = EXCLUDED.kind,
                search_vector = EXCLUDED.search_vector,
                title_text = EXCLUDED.title_text,
                author_text = EXCLUDED.author_text,
                admin_text = EXCLUDED.admin_text,
                search_text = EXCLUDED.search_text,
                isbns = EXCLUDED.isbns
        $$
        """
    )
    conn.exec_driver_sql(
        """
        CREATE OR REPLACE FUNCTION uth_library.refresh_book_search(target_id bigint)
        RETURNS void LANGUAGE sql AS $$
            SELECT uth_library.refresh_book_search_ids(ARRAY[target_id])
        $$
        """
    )

    op.execute("DROP TRIGGER IF EXISTS sync_book_search_books ON uth_library.books")
    op.execute("DROP TRIGGER IF EXISTS sync_book_search_marc ON uth_library.book_marc")

    conn.exec_driver_sql(
        """
        CREATE OR REPLACE FUNCTION uth_library.trg_sync_book_search_books_ins()
        RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            ids bigint[];
        BEGIN
            SELECT array_agg(DISTINCT id) INTO ids FROM new_rows;
            IF ids IS NOT NULL THEN
                PERFORM uth_library.refresh_book_search_ids(ids);
            END IF;
            RETURN NULL;
        END
        $$
        """
    )
    conn.exec_driver_sql(
        """
        CREATE OR REPLACE FUNCTION uth_library.trg_sync_book_search_books_upd()
        RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            ids bigint[];
        BEGIN
            SELECT array_agg(DISTINCT n.id) INTO ids
            FROM new_rows n
            JOIN old_rows o ON o.id = n.id
            WHERE n.title IS DISTINCT FROM o.title
               OR n.author IS DISTINCT FROM o.author
               OR n.year IS DISTINCT FROM o.year
               OR n.kind IS DISTINCT FROM o.kind
               OR n.subjects IS DISTINCT FROM o.subjects
               OR n.description IS DISTINCT FROM o.description
               OR n.source_url IS DISTINCT FROM o.source_url
               OR n.published IS DISTINCT FROM o.published;
            IF ids IS NOT NULL THEN
                PERFORM uth_library.refresh_book_search_ids(ids);
            END IF;
            RETURN NULL;
        END
        $$
        """
    )
    conn.exec_driver_sql(
        """
        CREATE OR REPLACE FUNCTION uth_library.trg_sync_book_search_marc_ins()
        RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            ids bigint[];
        BEGIN
            SELECT array_agg(DISTINCT book_id) INTO ids FROM new_rows;
            IF ids IS NOT NULL THEN
                PERFORM uth_library.refresh_book_search_ids(ids);
            END IF;
            RETURN NULL;
        END
        $$
        """
    )
    conn.exec_driver_sql(
        """
        CREATE OR REPLACE FUNCTION uth_library.trg_sync_book_search_marc_upd()
        RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            ids bigint[];
        BEGIN
            SELECT array_agg(DISTINCT bid) INTO ids
            FROM (
                SELECT book_id AS bid FROM new_rows
                UNION
                SELECT book_id AS bid FROM old_rows
            ) s;
            IF ids IS NOT NULL THEN
                PERFORM uth_library.refresh_book_search_ids(ids);
            END IF;
            RETURN NULL;
        END
        $$
        """
    )
    conn.exec_driver_sql(
        """
        CREATE OR REPLACE FUNCTION uth_library.trg_sync_book_search_marc_del()
        RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            ids bigint[];
        BEGIN
            SELECT array_agg(DISTINCT book_id) INTO ids FROM old_rows;
            IF ids IS NOT NULL THEN
                PERFORM uth_library.refresh_book_search_ids(ids);
            END IF;
            RETURN NULL;
        END
        $$
        """
    )

    op.execute(
        """
        CREATE TRIGGER sync_book_search_books_ins
        AFTER INSERT ON uth_library.books
        REFERENCING NEW TABLE AS new_rows
        FOR EACH STATEMENT EXECUTE FUNCTION uth_library.trg_sync_book_search_books_ins()
        """
    )
    op.execute(
        """
        CREATE TRIGGER sync_book_search_books_upd
        AFTER UPDATE ON uth_library.books
        REFERENCING OLD TABLE AS old_rows NEW TABLE AS new_rows
        FOR EACH STATEMENT EXECUTE FUNCTION uth_library.trg_sync_book_search_books_upd()
        """
    )
    op.execute(
        """
        CREATE TRIGGER sync_book_search_marc_ins
        AFTER INSERT ON uth_library.book_marc
        REFERENCING NEW TABLE AS new_rows
        FOR EACH STATEMENT EXECUTE FUNCTION uth_library.trg_sync_book_search_marc_ins()
        """
    )
    op.execute(
        """
        CREATE TRIGGER sync_book_search_marc_upd
        AFTER UPDATE ON uth_library.book_marc
        REFERENCING OLD TABLE AS old_rows NEW TABLE AS new_rows
        FOR EACH STATEMENT EXECUTE FUNCTION uth_library.trg_sync_book_search_marc_upd()
        """
    )
    op.execute(
        """
        CREATE TRIGGER sync_book_search_marc_del
        AFTER DELETE ON uth_library.book_marc
        REFERENCING OLD TABLE AS old_rows
        FOR EACH STATEMENT EXECUTE FUNCTION uth_library.trg_sync_book_search_marc_del()
        """
    )


def downgrade():
    schema = _pg_trgm_schema()

    op.execute("DROP TRIGGER IF EXISTS sync_book_search_marc_del ON uth_library.book_marc")
    op.execute("DROP TRIGGER IF EXISTS sync_book_search_marc_upd ON uth_library.book_marc")
    op.execute("DROP TRIGGER IF EXISTS sync_book_search_marc_ins ON uth_library.book_marc")
    op.execute("DROP TRIGGER IF EXISTS sync_book_search_books_upd ON uth_library.books")
    op.execute("DROP TRIGGER IF EXISTS sync_book_search_books_ins ON uth_library.books")

    op.execute("DROP FUNCTION IF EXISTS uth_library.trg_sync_book_search_marc_del()")
    op.execute("DROP FUNCTION IF EXISTS uth_library.trg_sync_book_search_marc_upd()")
    op.execute("DROP FUNCTION IF EXISTS uth_library.trg_sync_book_search_marc_ins()")
    op.execute("DROP FUNCTION IF EXISTS uth_library.trg_sync_book_search_books_upd()")
    op.execute("DROP FUNCTION IF EXISTS uth_library.trg_sync_book_search_books_ins()")

    # Restore standalone refresh_book_search before dropping refresh_book_search_ids.
    conn = op.get_bind()
    conn.exec_driver_sql(
        f"""
        CREATE OR REPLACE FUNCTION uth_library.refresh_book_search(target_id bigint) RETURNS void
        LANGUAGE sql AS $$
            INSERT INTO uth_library.book_search (
                book_id, published, kind, search_vector,
                title_text, author_text, admin_text, search_text, isbns
            )
            SELECT
                b.id,
                b.published,
                b.kind,
                uth_library.catalog_vector(
                    b.title,
                    b.author,
                    b.subjects || ' ' || coalesce(m.subjects, ''),
                    b.year || ' ' || b.description || ' ' || coalesce(m.summary, '')
                ),
                uth_library.fold_catalog(b.title),
                uth_library.fold_catalog(b.author),
                uth_library.fold_catalog(b.title || ' ' || b.author || ' ' || b.subjects),
                left(uth_library.fold_catalog(
                    b.title || ' ' || b.author || ' ' || b.year || ' ' || b.subjects || ' '
                    || b.description || ' ' || coalesce(m.subjects, '') || ' ' || coalesce(m.summary, '')
                ), 48000),
                uth_library.extract_isbns({_ISBN_FIELDS})
            FROM uth_library.books b
            LEFT JOIN uth_library.book_marc m ON m.book_id = b.id AND m.source_url = b.source_url
            WHERE b.id = target_id
            ON CONFLICT (book_id) DO UPDATE SET
                published = EXCLUDED.published,
                kind = EXCLUDED.kind,
                search_vector = EXCLUDED.search_vector,
                title_text = EXCLUDED.title_text,
                author_text = EXCLUDED.author_text,
                admin_text = EXCLUDED.admin_text,
                search_text = EXCLUDED.search_text,
                isbns = EXCLUDED.isbns
        $$
        """
    )
    op.execute("DROP FUNCTION IF EXISTS uth_library.refresh_book_search_ids(bigint[])")

    op.execute(
        """
        CREATE TRIGGER sync_book_search_books
        AFTER INSERT OR UPDATE OF title, author, year, kind, subjects, description, source_url, published
        ON uth_library.books FOR EACH ROW EXECUTE FUNCTION uth_library.trg_sync_book_search()
        """
    )
    op.execute(
        """
        CREATE TRIGGER sync_book_search_marc
        AFTER INSERT OR UPDATE OF book_id, source_url, subjects, summary OR DELETE
        ON uth_library.book_marc FOR EACH ROW EXECUTE FUNCTION uth_library.trg_sync_book_search_marc()
        """
    )

    op.execute("ALTER TABLE uth_library.catalog_stock RESET (fillfactor)")
    op.execute("ALTER TABLE uth_library.knowledge_revision RESET (fillfactor)")
    op.execute("ALTER TABLE uth_library.catalog_revision RESET (fillfactor)")
    op.execute("ALTER TABLE uth_library.vector_outbox RESET (fillfactor)")
    op.execute("ALTER TABLE uth_library.runtime_nodes RESET (fillfactor)")

    op.execute("DROP INDEX IF EXISTS uth_library.idx_catalog_loans_active_book")
    op.execute("DROP INDEX IF EXISTS uth_library.idx_audit_action_pattern")

    op.execute(
        f"CREATE INDEX IF NOT EXISTS book_search_title_trgm ON uth_library.book_search "
        f"USING gin (title_text {schema}.gin_trgm_ops) WHERE published"
    )
    op.execute(
        f"CREATE INDEX IF NOT EXISTS book_search_author_trgm ON uth_library.book_search "
        f"USING gin (author_text {schema}.gin_trgm_ops) WHERE published"
    )
