"""Transactional vector indexing outbox, sync state, and runtime node presence."""

from alembic import op

revision = "0004_outbox"
down_revision = "0003_search"


def upgrade():
    op.execute("""
        CREATE TABLE uth_library.runtime_nodes (
            name TEXT PRIMARY KEY CHECK (name IN ('laptop', 'instabox')),
            cluster uuid NOT NULL,
            seen TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)

    op.execute("CREATE SEQUENCE uth_library.vector_outbox_rev_seq")

    op.execute("""
        CREATE TABLE uth_library.vector_outbox (
            id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            namespace TEXT NOT NULL CHECK (namespace IN ('books', 'knowledge')),
            source_id BIGINT NOT NULL,
            op TEXT NOT NULL CHECK (op IN ('upsert', 'delete')),
            source_revision BIGINT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'processing', 'done', 'failed')),
            attempts INTEGER NOT NULL DEFAULT 0,
            max_attempts INTEGER NOT NULL DEFAULT 5,
            next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            lease_until TIMESTAMPTZ,
            worker TEXT NOT NULL DEFAULT '',
            last_error TEXT NOT NULL DEFAULT '',
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            UNIQUE (namespace, source_id)
        )
    """)
    op.execute("""
        CREATE INDEX idx_vector_outbox_due
        ON uth_library.vector_outbox (status, next_attempt_at, id)
        WHERE status IN ('pending', 'processing')
    """)

    op.execute("""
        CREATE TABLE uth_library.vector_sync_state (
            namespace TEXT PRIMARY KEY CHECK (namespace IN ('books', 'knowledge')),
            collection TEXT NOT NULL,
            alias TEXT NOT NULL DEFAULT '',
            corpus_hash TEXT NOT NULL,
            item_count INTEGER NOT NULL DEFAULT 0,
            chunk_count INTEGER NOT NULL DEFAULT 0,
            synced_revision BIGINT NOT NULL DEFAULT 0,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)

    op.execute("""
        CREATE FUNCTION uth_library.enqueue_vector_event(ns text, sid bigint, event_op text)
        RETURNS void LANGUAGE plpgsql AS $$
        DECLARE
            rev bigint := nextval('uth_library.vector_outbox_rev_seq');
        BEGIN
            INSERT INTO uth_library.vector_outbox (
                namespace, source_id, op, source_revision, status, attempts,
                next_attempt_at, lease_until, worker, last_error, created_at, updated_at
            )
            VALUES (ns, sid, event_op, rev, 'pending', 0, now(), NULL, '', '', now(), now())
            ON CONFLICT (namespace, source_id) DO UPDATE SET
                op = EXCLUDED.op,
                source_revision = EXCLUDED.source_revision,
                status = 'pending',
                attempts = 0,
                next_attempt_at = now(),
                lease_until = NULL,
                worker = '',
                last_error = '',
                created_at = CASE WHEN vector_outbox.status = 'pending' THEN vector_outbox.created_at ELSE now() END,
                updated_at = now();
        END
        $$
    """)

    op.execute("""
        CREATE FUNCTION uth_library.trg_outbox_books() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                IF OLD.published THEN
                    PERFORM uth_library.enqueue_vector_event('books', OLD.id, 'delete');
                END IF;
            ELSIF TG_OP = 'INSERT' THEN
                IF NEW.published THEN
                    PERFORM uth_library.enqueue_vector_event('books', NEW.id, 'upsert');
                END IF;
            ELSIF TG_OP = 'UPDATE' THEN
                IF NEW.published AND (
                    NOT OLD.published
                    OR NEW.title IS DISTINCT FROM OLD.title
                    OR NEW.author IS DISTINCT FROM OLD.author
                    OR NEW.year IS DISTINCT FROM OLD.year
                    OR NEW.kind IS DISTINCT FROM OLD.kind
                    OR NEW.subjects IS DISTINCT FROM OLD.subjects
                    OR NEW.description IS DISTINCT FROM OLD.description
                    OR NEW.source_url IS DISTINCT FROM OLD.source_url
                ) THEN
                    PERFORM uth_library.enqueue_vector_event('books', NEW.id, 'upsert');
                ELSIF OLD.published AND NOT NEW.published THEN
                    PERFORM uth_library.enqueue_vector_event('books', NEW.id, 'delete');
                END IF;
            END IF;
            RETURN NULL;
        END
        $$
    """)
    op.execute("""
        CREATE TRIGGER outbox_books
        AFTER INSERT OR UPDATE OR DELETE ON uth_library.books
        FOR EACH ROW EXECUTE FUNCTION uth_library.trg_outbox_books()
    """)

    op.execute("""
        CREATE FUNCTION uth_library.trg_outbox_book_marc() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE
            target_id bigint;
            is_pub boolean;
        BEGIN
            target_id := CASE WHEN TG_OP = 'DELETE' THEN OLD.book_id ELSE NEW.book_id END;
            SELECT published INTO is_pub FROM uth_library.books WHERE id = target_id;
            IF coalesce(is_pub, false) THEN
                PERFORM uth_library.enqueue_vector_event('books', target_id, 'upsert');
            END IF;
            IF TG_OP = 'UPDATE' AND OLD.book_id <> NEW.book_id THEN
                SELECT published INTO is_pub FROM uth_library.books WHERE id = OLD.book_id;
                IF coalesce(is_pub, false) THEN
                    PERFORM uth_library.enqueue_vector_event('books', OLD.book_id, 'upsert');
                END IF;
            END IF;
            RETURN NULL;
        END
        $$
    """)
    op.execute("""
        CREATE TRIGGER outbox_book_marc
        AFTER INSERT OR UPDATE OF book_id, source_url, subjects, summary OR DELETE
        ON uth_library.book_marc
        FOR EACH ROW EXECUTE FUNCTION uth_library.trg_outbox_book_marc()
    """)

    op.execute("""
        CREATE FUNCTION uth_library.trg_outbox_knowledge() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                IF OLD.published THEN
                    PERFORM uth_library.enqueue_vector_event('knowledge', OLD.id, 'delete');
                END IF;
            ELSIF TG_OP = 'INSERT' THEN
                IF NEW.published THEN
                    PERFORM uth_library.enqueue_vector_event('knowledge', NEW.id, 'upsert');
                END IF;
            ELSIF TG_OP = 'UPDATE' THEN
                IF NEW.published AND (
                    NOT OLD.published
                    OR NEW.title IS DISTINCT FROM OLD.title
                    OR NEW.question IS DISTINCT FROM OLD.question
                    OR NEW.aliases IS DISTINCT FROM OLD.aliases
                    OR NEW.keywords IS DISTINCT FROM OLD.keywords
                    OR NEW.answer IS DISTINCT FROM OLD.answer
                    OR NEW.category IS DISTINCT FROM OLD.category
                    OR NEW.source_url IS DISTINCT FROM OLD.source_url
                    OR NEW.source_title IS DISTINCT FROM OLD.source_title
                    OR NEW.checked_at IS DISTINCT FROM OLD.checked_at
                    OR NEW.status IS DISTINCT FROM OLD.status
                    OR NEW.valid_from IS DISTINCT FROM OLD.valid_from
                    OR NEW.valid_until IS DISTINCT FROM OLD.valid_until
                    OR NEW.verified_by IS DISTINCT FROM OLD.verified_by
                ) THEN
                    PERFORM uth_library.enqueue_vector_event('knowledge', NEW.id, 'upsert');
                ELSIF OLD.published AND NOT NEW.published THEN
                    PERFORM uth_library.enqueue_vector_event('knowledge', NEW.id, 'delete');
                END IF;
            END IF;
            RETURN NULL;
        END
        $$
    """)
    op.execute("""
        CREATE TRIGGER outbox_knowledge
        AFTER INSERT OR UPDATE OR DELETE ON uth_library.knowledge
        FOR EACH ROW EXECUTE FUNCTION uth_library.trg_outbox_knowledge()
    """)


def downgrade():
    op.execute("DROP TRIGGER IF EXISTS outbox_knowledge ON uth_library.knowledge")
    op.execute("DROP FUNCTION IF EXISTS uth_library.trg_outbox_knowledge()")
    op.execute("DROP TRIGGER IF EXISTS outbox_book_marc ON uth_library.book_marc")
    op.execute("DROP FUNCTION IF EXISTS uth_library.trg_outbox_book_marc()")
    op.execute("DROP TRIGGER IF EXISTS outbox_books ON uth_library.books")
    op.execute("DROP FUNCTION IF EXISTS uth_library.trg_outbox_books()")
    op.execute("DROP FUNCTION IF EXISTS uth_library.enqueue_vector_event(text, bigint, text)")
    op.execute("DROP TABLE IF EXISTS uth_library.vector_sync_state")
    op.execute("DROP TABLE IF EXISTS uth_library.vector_outbox")
    op.execute("DROP SEQUENCE IF EXISTS uth_library.vector_outbox_rev_seq")
    op.execute("DROP TABLE IF EXISTS uth_library.runtime_nodes")
