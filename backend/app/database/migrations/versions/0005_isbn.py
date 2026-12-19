"""Refresh ISBN extraction for existing installations and new MARC edits."""

from alembic import op

revision = "0005_isbn"
down_revision = "0004_outbox"

# Use driver SQL so regex colons cannot be interpreted as bind parameters.
_OLD = r"(?:^|[^0-9])(97[89](?:[0-9]|[- ]+[0-9]){10})(?![0-9])|isbn[:\s]*([0-9](?:[0-9]|[- ]+[0-9]){8}[- ]*[0-9x])(?![0-9x])"
_NEW = r"(?:^|[^0-9])(97[89](?:[0-9]|[- ]+[0-9]){10})(?![0-9])|isbn(?:[- ]?(?:10|13))?[:\s-]*([0-9](?:[0-9]|[- ]+[0-9]){8}[- ]*[0-9x])(?![0-9a-z])"


def _install(pattern, fields):
    connection = op.get_bind()
    connection.exec_driver_sql("""
        CREATE OR REPLACE FUNCTION uth_library.extract_isbns(value text) RETURNS text[]
        LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE AS $$
            SELECT coalesce(array_agg(DISTINCT digits), '{}'::text[])
            FROM (
                SELECT regexp_replace(coalesce(m[1], m[2]), '[^0-9x]', '', 'g') AS digits
                FROM regexp_matches(
                    lower(value),
                    'PATTERN',
                    'gi'
                ) AS m
            ) s
            WHERE (length(digits) = 13 AND digits ~ '^97[89][0-9]{10}$')
               OR (length(digits) = 10 AND digits ~ '^[0-9]{9}[0-9x]$')
        $$
    """.replace("PATTERN", pattern))
    connection.exec_driver_sql(f"""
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
                uth_library.extract_isbns(
                    {fields}
                )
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
    """)
    connection.exec_driver_sql(f"""
        UPDATE uth_library.book_search AS s
        SET isbns = uth_library.extract_isbns({fields})
        FROM uth_library.books b
        LEFT JOIN uth_library.book_marc m ON m.book_id = b.id AND m.source_url = b.source_url
        WHERE s.book_id = b.id
    """)


def upgrade():
    _install(_NEW, "b.title || ' ' || b.subjects || ' ' || b.description || ' ' "
                   "|| coalesce(m.subjects, '') || ' ' || coalesce(m.summary, '')")


def downgrade():
    _install(_OLD, "b.title || ' ' || b.description || ' ' || coalesce(m.summary, '')")
