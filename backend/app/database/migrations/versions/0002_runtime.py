"""Invalidate catalog caches on committed writes and order session ties."""

from alembic import op

revision = "0002_runtime"
down_revision = "0001_library"


def upgrade():
    op.execute("""
        CREATE TABLE runtime_cluster (
            singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
            cluster uuid NOT NULL DEFAULT gen_random_uuid()
        )
    """)
    op.execute("INSERT INTO runtime_cluster DEFAULT VALUES")
    op.execute("""
        CREATE TABLE previews (
            id text PRIMARY KEY, owner text NOT NULL, target text NOT NULL,
            deadline double precision NOT NULL, record bytea NOT NULL,
            worker text NOT NULL, lease timestamptz
        )
    """)
    op.execute("CREATE INDEX preview_owner ON previews(owner)")
    for table in ("sessions", "study_shelf", "renewals"):
        op.execute(
            f"ALTER TABLE {table} ADD COLUMN issued_order BIGINT GENERATED ALWAYS AS IDENTITY"
        )
    op.execute(r"""
        CREATE FUNCTION uth_library.fold_catalog(value text) RETURNS text
        LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE AS $$
            SELECT trim(regexp_replace(
                regexp_replace(normalize(replace(lower(value), 'đ', 'd'), NFD),
                               U&'[\0300-\036f]', '', 'g'),
                '[^a-z0-9+#]+', ' ', 'g'))
        $$
    """)
    op.execute("""
        CREATE FUNCTION uth_library.catalog_terms(value text) RETURNS text[]
        LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE AS $$
            SELECT string_to_array(uth_library.fold_catalog(value), ' ')
        $$
    """)
    op.execute("""
        CREATE INDEX books_terms ON books USING gin
        (uth_library.catalog_terms(title || ' ' || author || ' ' || year || ' ' || subjects || ' ' || description))
    """)
    op.execute("""
        CREATE INDEX marc_terms ON book_marc USING gin
        (uth_library.catalog_terms(subjects || ' ' || summary))
    """)
    op.execute(
        "CREATE TABLE catalog_revision (id INTEGER PRIMARY KEY CHECK(id=1), value BIGINT NOT NULL)"
    )
    op.execute("INSERT INTO catalog_revision VALUES (1,0)")
    op.execute("""
        CREATE FUNCTION uth_library.bump_catalog_revision() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            UPDATE uth_library.catalog_revision SET value=value+1 WHERE id=1;
            RETURN NULL;
        END
        $$
    """)
    for table in ("books", "book_marc"):
        op.execute(f"""
            CREATE TRIGGER invalidate_catalog AFTER INSERT OR UPDATE OR DELETE OR TRUNCATE
            ON {table} FOR EACH STATEMENT EXECUTE FUNCTION uth_library.bump_catalog_revision()
        """)


def downgrade():
    op.execute("DROP TABLE previews, runtime_cluster")
    for table in ("books", "book_marc"):
        op.execute(f"DROP TRIGGER invalidate_catalog ON {table}")
    op.execute("DROP FUNCTION uth_library.bump_catalog_revision()")
    op.execute("DROP TABLE catalog_revision")
    op.execute("DROP INDEX books_terms, marc_terms")
    op.execute("DROP FUNCTION uth_library.catalog_terms(text)")
    op.execute("DROP FUNCTION uth_library.fold_catalog(text)")
    for table in ("sessions", "study_shelf", "renewals"):
        op.execute(f"ALTER TABLE {table} DROP COLUMN issued_order")
