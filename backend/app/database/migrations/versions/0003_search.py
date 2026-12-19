"""Weighted Vietnamese catalog/knowledge search with stored tsvector and pg_trgm."""

from alembic import op

revision = "0003_search"
down_revision = "0002_runtime"


def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm WITH SCHEMA public")
    # Managed PostgreSQL (e.g. Supabase) may install pg_trgm outside public.
    schema = op.get_bind().exec_driver_sql("""
        SELECT extnamespace::regnamespace::text FROM pg_extension WHERE extname='pg_trgm'
    """).scalar_one()

    op.execute(f"""
        CREATE FUNCTION uth_library.catalog_similar(text, text) RETURNS boolean
        LANGUAGE sql STABLE STRICT PARALLEL SAFE AS $$
            SELECT $1 OPERATOR({schema}.%>) $2
        $$
    """)
    op.execute(f"""
        CREATE FUNCTION uth_library.catalog_word_similarity(text, text) RETURNS real
        LANGUAGE sql STABLE STRICT PARALLEL SAFE AS $$
            SELECT {schema}.word_similarity($2, $1)
        $$
    """)
    op.execute(r"""
        CREATE FUNCTION uth_library.extract_isbns(value text) RETURNS text[]
        LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE AS $$
            SELECT coalesce(array_agg(DISTINCT digits), '{}'::text[])
            FROM (
                SELECT regexp_replace(coalesce(m[1], m[2]), '[^0-9x]', '', 'g') AS digits
                FROM regexp_matches(
                    lower(value),
                    '(?:^|[^0-9])(97[89](?:[0-9]|[- ]+[0-9]){10})(?![0-9])|isbn[:\s]*([0-9](?:[0-9]|[- ]+[0-9]){8}[- ]*[0-9x])(?![0-9x])',
                    'gi'
                ) AS m
            ) s
            WHERE (length(digits) = 13 AND digits ~ '^97[89][0-9]{10}$')
               OR (length(digits) = 10 AND digits ~ '^[0-9]{9}[0-9x]$')
        $$
    """)
    op.execute("""
        CREATE FUNCTION uth_library.catalog_vector(heading text, creator text, topic text, body text)
        RETURNS tsvector LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE AS $$
            SELECT setweight(to_tsvector('simple', left(uth_library.fold_catalog(heading), 8000)), 'A')
                || setweight(to_tsvector('simple', left(uth_library.fold_catalog(creator), 4000)), 'B')
                || setweight(to_tsvector('simple', left(uth_library.fold_catalog(topic), 8000)), 'C')
                || setweight(to_tsvector('simple', left(uth_library.fold_catalog(body), 32000)), 'D')
        $$
    """)

    # Companion table keeps books / book_marc columns and books_discovery view
    # untouched so API serialization, row_fingerprint and SELECT * stay identical.
    op.execute("""
        CREATE TABLE uth_library.book_search (
            book_id BIGINT PRIMARY KEY REFERENCES uth_library.books(id) ON DELETE CASCADE,
            published BOOLEAN NOT NULL DEFAULT false,
            kind TEXT NOT NULL DEFAULT 'books',
            search_vector tsvector NOT NULL,
            title_text TEXT NOT NULL,
            author_text TEXT NOT NULL,
            admin_text TEXT NOT NULL,
            search_text TEXT NOT NULL,
            isbns TEXT[] NOT NULL DEFAULT '{}'
        )
    """)

    op.execute("""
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
                b.title || ' ' || b.description || ' ' || coalesce(m.summary, '')
            )
        FROM uth_library.books b
        LEFT JOIN uth_library.book_marc m ON m.book_id = b.id AND m.source_url = b.source_url
    """)

    op.execute("""
        CREATE INDEX book_search_fts ON uth_library.book_search
        USING gin (search_vector) WHERE published
    """)
    op.execute("""
        CREATE INDEX book_search_isbns ON uth_library.book_search
        USING gin (isbns) WHERE published AND cardinality(isbns) > 0
    """)
    op.execute(f"""
        CREATE INDEX book_search_title_trgm ON uth_library.book_search
        USING gin (title_text {schema}.gin_trgm_ops) WHERE published
    """)
    op.execute(f"""
        CREATE INDEX book_search_author_trgm ON uth_library.book_search
        USING gin (author_text {schema}.gin_trgm_ops) WHERE published
    """)
    op.execute(f"""
        CREATE INDEX book_search_text_trgm ON uth_library.book_search
        USING gin (search_text {schema}.gin_trgm_ops) WHERE published
    """)
    op.execute(f"""
        CREATE INDEX book_search_admin_trgm ON uth_library.book_search
        USING gin (admin_text {schema}.gin_trgm_ops)
    """)

    op.execute("""
        CREATE FUNCTION uth_library.refresh_book_search(target_id bigint) RETURNS void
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
                    b.title || ' ' || b.description || ' ' || coalesce(m.summary, '')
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
    op.execute("""
        CREATE FUNCTION uth_library.trg_sync_book_search() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            PERFORM uth_library.refresh_book_search(NEW.id);
            RETURN NULL;
        END
        $$
    """)
    op.execute("""
        CREATE TRIGGER sync_book_search_books
        AFTER INSERT OR UPDATE OF title, author, year, kind, subjects, description, source_url, published
        ON uth_library.books FOR EACH ROW EXECUTE FUNCTION uth_library.trg_sync_book_search()
    """)
    op.execute("""
        CREATE FUNCTION uth_library.trg_sync_book_search_marc() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                PERFORM uth_library.refresh_book_search(OLD.book_id);
            ELSE
                IF TG_OP = 'UPDATE' AND OLD.book_id <> NEW.book_id THEN
                    PERFORM uth_library.refresh_book_search(OLD.book_id);
                END IF;
                PERFORM uth_library.refresh_book_search(NEW.book_id);
            END IF;
            RETURN NULL;
        END
        $$
    """)
    op.execute("""
        CREATE TRIGGER sync_book_search_marc
        AFTER INSERT OR UPDATE OF book_id, source_url, subjects, summary OR DELETE
        ON uth_library.book_marc FOR EACH ROW EXECUTE FUNCTION uth_library.trg_sync_book_search_marc()
    """)

    # Companion knowledge search index and revision counter for cross-node FAQ cache invalidation.
    op.execute("""
        CREATE TABLE uth_library.knowledge_search (
            knowledge_id BIGINT PRIMARY KEY REFERENCES uth_library.knowledge(id) ON DELETE CASCADE,
            published BOOLEAN NOT NULL DEFAULT false,
            search_vector tsvector NOT NULL,
            search_text TEXT NOT NULL
        )
    """)
    op.execute("""
        CREATE FUNCTION uth_library.jsonb_text_join(items jsonb) RETURNS text
        LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE AS $$
            SELECT coalesce(string_agg(value, ' '), '')
            FROM jsonb_array_elements_text(CASE WHEN jsonb_typeof(items) = 'array' THEN items ELSE '[]'::jsonb END) AS value
        $$
    """)
    op.execute("""
        INSERT INTO uth_library.knowledge_search (knowledge_id, published, search_vector, search_text)
        SELECT
            k.id,
            k.published,
            uth_library.catalog_vector(
                k.question || ' ' || k.title,
                uth_library.jsonb_text_join(k.aliases),
                uth_library.jsonb_text_join(k.keywords) || ' ' || k.category,
                k.answer
            ),
            left(uth_library.fold_catalog(
                k.question || ' ' || k.title || ' ' || uth_library.jsonb_text_join(k.aliases)
                || ' ' || uth_library.jsonb_text_join(k.keywords) || ' ' || k.answer
            ), 32000)
        FROM uth_library.knowledge k
    """)
    op.execute("""
        CREATE INDEX knowledge_search_fts ON uth_library.knowledge_search
        USING gin (search_vector) WHERE published
    """)
    op.execute(f"""
        CREATE INDEX knowledge_search_text_trgm ON uth_library.knowledge_search
        USING gin (search_text {schema}.gin_trgm_ops) WHERE published
    """)
    op.execute("""
        CREATE FUNCTION uth_library.trg_sync_knowledge_search() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            INSERT INTO uth_library.knowledge_search (knowledge_id, published, search_vector, search_text)
            VALUES (
                NEW.id,
                NEW.published,
                uth_library.catalog_vector(
                    NEW.question || ' ' || NEW.title,
                    uth_library.jsonb_text_join(NEW.aliases),
                    uth_library.jsonb_text_join(NEW.keywords) || ' ' || NEW.category,
                    NEW.answer
                ),
                left(uth_library.fold_catalog(
                    NEW.question || ' ' || NEW.title || ' ' || uth_library.jsonb_text_join(NEW.aliases)
                    || ' ' || uth_library.jsonb_text_join(NEW.keywords) || ' ' || NEW.answer
                ), 32000)
            )
            ON CONFLICT (knowledge_id) DO UPDATE SET
                published = EXCLUDED.published,
                search_vector = EXCLUDED.search_vector,
                search_text = EXCLUDED.search_text;
            RETURN NULL;
        END
        $$
    """)
    op.execute("""
        CREATE TRIGGER sync_knowledge_search
        AFTER INSERT OR UPDATE OF title, question, aliases, keywords, answer, category, published
        ON uth_library.knowledge FOR EACH ROW EXECUTE FUNCTION uth_library.trg_sync_knowledge_search()
    """)

    op.execute(
        "CREATE TABLE uth_library.knowledge_revision (id INTEGER PRIMARY KEY CHECK(id=1), value BIGINT NOT NULL)"
    )
    op.execute("INSERT INTO uth_library.knowledge_revision VALUES (1, 0)")
    op.execute("""
        CREATE FUNCTION uth_library.bump_knowledge_revision() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            UPDATE uth_library.knowledge_revision SET value = value + 1 WHERE id = 1;
            RETURN NULL;
        END
        $$
    """)
    op.execute("""
        CREATE TRIGGER invalidate_knowledge AFTER INSERT OR UPDATE OR DELETE OR TRUNCATE
        ON uth_library.knowledge FOR EACH STATEMENT EXECUTE FUNCTION uth_library.bump_knowledge_revision()
    """)

    # Replaced by stored tsvector/trgm indexes in book_search.
    op.execute("DROP INDEX IF EXISTS uth_library.books_terms, uth_library.marc_terms")


def downgrade():
    op.execute("""
        CREATE INDEX books_terms ON uth_library.books USING gin
        (uth_library.catalog_terms(title || ' ' || author || ' ' || year || ' ' || subjects || ' ' || description))
    """)
    op.execute("""
        CREATE INDEX marc_terms ON uth_library.book_marc USING gin
        (uth_library.catalog_terms(subjects || ' ' || summary))
    """)
    op.execute("DROP TRIGGER IF EXISTS invalidate_knowledge ON uth_library.knowledge")
    op.execute("DROP FUNCTION IF EXISTS uth_library.bump_knowledge_revision()")
    op.execute("DROP TABLE IF EXISTS uth_library.knowledge_revision")
    op.execute("DROP TRIGGER IF EXISTS sync_knowledge_search ON uth_library.knowledge")
    op.execute("DROP FUNCTION IF EXISTS uth_library.trg_sync_knowledge_search()")
    op.execute("DROP TABLE IF EXISTS uth_library.knowledge_search")
    op.execute("DROP FUNCTION IF EXISTS uth_library.jsonb_text_join(jsonb)")
    op.execute("DROP TRIGGER IF EXISTS sync_book_search_marc ON uth_library.book_marc")
    op.execute("DROP FUNCTION IF EXISTS uth_library.trg_sync_book_search_marc()")
    op.execute("DROP TRIGGER IF EXISTS sync_book_search_books ON uth_library.books")
    op.execute("DROP FUNCTION IF EXISTS uth_library.trg_sync_book_search()")
    op.execute("DROP FUNCTION IF EXISTS uth_library.refresh_book_search(bigint)")
    op.execute("DROP TABLE IF EXISTS uth_library.book_search")
    op.execute("DROP FUNCTION IF EXISTS uth_library.catalog_vector(text, text, text, text)")
    op.execute("DROP FUNCTION IF EXISTS uth_library.extract_isbns(text)")
    op.execute("DROP FUNCTION IF EXISTS uth_library.catalog_word_similarity(text, text)")
    op.execute("DROP FUNCTION IF EXISTS uth_library.catalog_similar(text, text)")
    # pg_trgm may also be used by other schemas.
