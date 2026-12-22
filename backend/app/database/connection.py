"""Short-lived transactional connections; always rollback and close on failure."""
import sqlite3
from contextlib import contextmanager

SCHEMA_VERSION = 4
HISTORY_TABLES = {
    'conversations': """(
 id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, title TEXT NOT NULL,
 created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
 updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')))""",
    'messages': """(
 id INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
 role TEXT NOT NULL, content TEXT NOT NULL, sources TEXT NOT NULL DEFAULT '[]', status TEXT NOT NULL DEFAULT '', mode TEXT NOT NULL DEFAULT '',
 books TEXT NOT NULL DEFAULT '[]', context_query TEXT NOT NULL DEFAULT '', list_book_ids TEXT NOT NULL DEFAULT '[]',
 created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')))""",
}


def _sql_fold(expr):
    return f"replace(replace(COALESCE({expr},''),'đ','d'),'Đ','d')"


_SQL_ISBN_BLOB = (
    "COALESCE(b.title,'')||' '||COALESCE(b.subjects,'')||' '||COALESCE(b.description,'')||' '"
    "||COALESCE(m.subjects,'')||' '||COALESCE(m.summary,'')"
)


def _sql_extract_isbns(blob_expr):
    """Pure SQLite SQL expression extracting space-separated normalized ISBN-13/ISBN-10 tokens."""
    return f"""(
 CASE
  WHEN instr(lower({blob_expr}),'978')=0
   AND instr(lower({blob_expr}),'979')=0
   AND instr(lower({blob_expr}),'isbn')=0
  THEN ''
  ELSE COALESCE((
   WITH RECURSIVE
    src(txt) AS (
     SELECT lower({blob_expr})
    ),
    hits(rest, kind, prev) AS (
     SELECT
      CASE
       WHEN instr(txt,'978')>0 AND (instr(txt,'979')=0 OR instr(txt,'978')<=instr(txt,'979')) AND (instr(txt,'isbn')=0 OR instr(txt,'978')<=instr(txt,'isbn'))
        THEN substr(txt, instr(txt,'978'))
       WHEN instr(txt,'979')>0 AND (instr(txt,'isbn')=0 OR instr(txt,'979')<=instr(txt,'isbn'))
        THEN substr(txt, instr(txt,'979'))
       WHEN instr(txt,'isbn')>0
        THEN substr(txt, instr(txt,'isbn'))
       ELSE ''
      END,
      CASE
       WHEN instr(txt,'978')>0 AND (instr(txt,'979')=0 OR instr(txt,'978')<=instr(txt,'979')) AND (instr(txt,'isbn')=0 OR instr(txt,'978')<=instr(txt,'isbn'))
        THEN '13'
       WHEN instr(txt,'979')>0 AND (instr(txt,'isbn')=0 OR instr(txt,'979')<=instr(txt,'isbn'))
        THEN '13'
       WHEN instr(txt,'isbn')>0
        THEN 'isbn'
       ELSE ''
      END,
      CASE
       WHEN instr(txt,'978')>1 AND (instr(txt,'979')=0 OR instr(txt,'978')<=instr(txt,'979')) AND (instr(txt,'isbn')=0 OR instr(txt,'978')<=instr(txt,'isbn'))
        THEN substr(txt, instr(txt,'978')-1, 1)
       WHEN instr(txt,'979')>1 AND (instr(txt,'isbn')=0 OR instr(txt,'979')<=instr(txt,'isbn'))
        THEN substr(txt, instr(txt,'979')-1, 1)
       ELSE ''
      END
     FROM src
     UNION ALL
     SELECT
      CASE
       WHEN instr(substr(rest,4),'978')>0 AND (instr(substr(rest,4),'979')=0 OR instr(substr(rest,4),'978')<=instr(substr(rest,4),'979')) AND (instr(substr(rest,4),'isbn')=0 OR instr(substr(rest,4),'978')<=instr(substr(rest,4),'isbn'))
        THEN substr(substr(rest,4), instr(substr(rest,4),'978'))
       WHEN instr(substr(rest,4),'979')>0 AND (instr(substr(rest,4),'isbn')=0 OR instr(substr(rest,4),'979')<=instr(substr(rest,4),'isbn'))
        THEN substr(substr(rest,4), instr(substr(rest,4),'979'))
       WHEN instr(substr(rest,4),'isbn')>0
        THEN substr(substr(rest,4), instr(substr(rest,4),'isbn'))
       ELSE ''
      END,
      CASE
       WHEN instr(substr(rest,4),'978')>0 AND (instr(substr(rest,4),'979')=0 OR instr(substr(rest,4),'978')<=instr(substr(rest,4),'979')) AND (instr(substr(rest,4),'isbn')=0 OR instr(substr(rest,4),'978')<=instr(substr(rest,4),'isbn'))
        THEN '13'
       WHEN instr(substr(rest,4),'979')>0 AND (instr(substr(rest,4),'isbn')=0 OR instr(substr(rest,4),'979')<=instr(substr(rest,4),'isbn'))
        THEN '13'
       WHEN instr(substr(rest,4),'isbn')>0
        THEN 'isbn'
       ELSE ''
      END,
      CASE
       WHEN instr(substr(rest,4),'978')>0 AND (instr(substr(rest,4),'979')=0 OR instr(substr(rest,4),'978')<=instr(substr(rest,4),'979')) AND (instr(substr(rest,4),'isbn')=0 OR instr(substr(rest,4),'978')<=instr(substr(rest,4),'isbn'))
        THEN substr(rest, 2 + instr(substr(rest,4),'978'), 1)
       WHEN instr(substr(rest,4),'979')>0 AND (instr(substr(rest,4),'isbn')=0 OR instr(substr(rest,4),'979')<=instr(substr(rest,4),'isbn'))
        THEN substr(rest, 2 + instr(substr(rest,4),'979'), 1)
       ELSE ''
      END
     FROM hits
     WHERE kind != '' AND (instr(substr(rest,4),'978')>0 OR instr(substr(rest,4),'979')>0 OR instr(substr(rest,4),'isbn')>0)
    ),
    seeds(kind, seg) AS (
     SELECT
      kind,
      CASE
       WHEN kind = '13' THEN substr(rest, 1, 26)
       ELSE substr(
        CASE
         WHEN substr(ltrim(substr(rest, 5), ' :'), 1, 3) IN ('-10', '-13')
          THEN ltrim(substr(ltrim(substr(rest, 5), ' :'), 4), ' :-')
         WHEN substr(ltrim(substr(rest, 5), ' :'), 1, 2) IN ('10', '13')
          AND substr(ltrim(substr(rest, 5), ' :'), 3, 1) IN (':', ' ', '-')
          THEN ltrim(substr(ltrim(substr(rest, 5), ' :'), 3), ' :-')
         ELSE ltrim(substr(rest, 5), ' :-')
        END,
        1, 26
       )
      END
     FROM hits
     WHERE kind != ''
       AND (kind = 'isbn' OR prev = '' OR prev NOT GLOB '[0-9]')
    ),
    scan(kind, seg, i, acc, done) AS (
     SELECT kind, seg, 1, '', 0 FROM seeds
     UNION ALL
     SELECT
      kind,
      seg,
      i + 1,
      CASE
       WHEN substr(seg, i, 1) GLOB '[0-9]' THEN acc || substr(seg, i, 1)
       WHEN substr(seg, i, 1) = 'x' AND length(acc) = 9 AND kind = 'isbn' THEN acc || 'x'
       ELSE acc
      END,
      CASE
       WHEN i > length(seg) THEN 1
       WHEN substr(seg, i, 1) GLOB '[0-9]' THEN 0
       WHEN substr(seg, i, 1) = 'x' AND length(acc) = 9 AND kind = 'isbn' THEN 1
       WHEN substr(seg, i, 1) IN ('-', ' ') AND length(acc) > 0
        AND (length(acc) < 10 OR (length(acc) < 13 AND substr(acc, 1, 3) IN ('978', '979'))) THEN 0
       ELSE 1
      END
     FROM scan
     WHERE done = 0 AND i <= 26 AND length(acc) <= 14
    ),
    valid(code) AS (
     SELECT DISTINCT acc FROM scan
     WHERE done = 1 AND (
      (length(acc) = 13 AND acc GLOB '97[89][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]')
      OR (kind = 'isbn' AND length(acc) = 10 AND acc GLOB '[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9x]'
          AND CASE
           WHEN substr(acc, 10, 1) = 'x' THEN (i > length(seg) OR substr(seg, i, 1) NOT GLOB '[0-9a-z]')
           ELSE (i - 1 > length(seg) OR substr(seg, i - 1, 1) NOT GLOB '[0-9a-z]')
          END)
     )
    )
   SELECT group_concat(code, ' ') FROM valid
  ), '')
 END
)"""


_SQL_ISBN_EXPR = _sql_extract_isbns(_SQL_ISBN_BLOB)

_BOOKS_FTS_SELECT = (
    f"SELECT b.id,{_sql_fold('b.title')},{_sql_fold('b.author')},"
    f"{_sql_fold('b.subjects')},{_sql_fold('b.description')},"
    f"{_sql_fold('m.subjects')},{_sql_fold('m.summary')},{_SQL_ISBN_EXPR},COALESCE(b.year,'') "
    "FROM books b LEFT JOIN book_marc m ON m.book_id=b.id AND m.source_url=b.source_url"
)

SCHEMA = f"""
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS users (
 id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
 password_hash TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'reader', active INTEGER NOT NULL DEFAULT 1,
 created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')));
CREATE TABLE IF NOT EXISTS sessions (
 token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, expires_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS conversations {HISTORY_TABLES['conversations']};
CREATE TABLE IF NOT EXISTS messages {HISTORY_TABLES['messages']};
CREATE TABLE IF NOT EXISTS conversation_summaries (
 conversation_id INTEGER PRIMARY KEY REFERENCES conversations(id) ON DELETE CASCADE,
 summary TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS staff_tasks (
 id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, owner INTEGER REFERENCES users(id) ON DELETE SET NULL,
 deadline TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0, resolution TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS study_mail (
 user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
 enabled INTEGER NOT NULL DEFAULT 0, challenge TEXT, issued INTEGER NOT NULL DEFAULT 0,
 attempts INTEGER NOT NULL DEFAULT 0, cursor INTEGER NOT NULL DEFAULT 0,
 sent_day TEXT NOT NULL DEFAULT '', next_check INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS password_resets (
 user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
 code_hash TEXT NOT NULL, issued_at INTEGER NOT NULL, attempts INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS followed_topics (
 user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 topic TEXT NOT NULL, last_book INTEGER NOT NULL, followed_on TEXT NOT NULL,
 PRIMARY KEY(user_id,topic));
CREATE TABLE IF NOT EXISTS study_shelf (
 user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
 collection TEXT NOT NULL, note TEXT NOT NULL, PRIMARY KEY(user_id,book_id));
CREATE TABLE IF NOT EXISTS reader_memory (
 user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
 profile TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS feedback (
 user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, message_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
 rating INTEGER NOT NULL CHECK(rating IN (-1,1)), comment TEXT NOT NULL DEFAULT '', PRIMARY KEY(user_id,message_id));
CREATE TABLE IF NOT EXISTS gap_resolutions (
 message_id INTEGER PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
 resolution TEXT NOT NULL CHECK(resolution IN ('resolved','dismissed')),
 knowledge_id INTEGER REFERENCES knowledge(id) ON DELETE SET NULL,
 note TEXT NOT NULL DEFAULT '',
 resolved_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
 resolved_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')));
CREATE TABLE IF NOT EXISTS knowledge (
 id INTEGER PRIMARY KEY, title TEXT NOT NULL, question TEXT NOT NULL, aliases TEXT NOT NULL DEFAULT '[]', keywords TEXT NOT NULL DEFAULT '[]',
 answer TEXT NOT NULL, category TEXT NOT NULL, source_url TEXT NOT NULL, source_title TEXT NOT NULL,
 checked_at TEXT NOT NULL, status TEXT NOT NULL, published INTEGER NOT NULL DEFAULT 0, valid_from TEXT, valid_until TEXT, verified_by TEXT,
 updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')));
CREATE TABLE IF NOT EXISTS knowledge_review (
 knowledge_id INTEGER PRIMARY KEY REFERENCES knowledge(id) ON DELETE CASCADE,
 state TEXT NOT NULL, submitter INTEGER, note TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS knowledge_versions (
 id INTEGER PRIMARY KEY AUTOINCREMENT, knowledge_id INTEGER REFERENCES knowledge(id) ON DELETE SET NULL,
 actor INTEGER REFERENCES users(id) ON DELETE SET NULL, snapshot TEXT NOT NULL,
 created_at TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')));
CREATE INDEX IF NOT EXISTS versions_by_record ON knowledge_versions(knowledge_id,id);
CREATE TABLE IF NOT EXISTS import_batches (
 id INTEGER PRIMARY KEY AUTOINCREMENT, target TEXT NOT NULL, actor INTEGER REFERENCES users(id) ON DELETE SET NULL,
 changes TEXT NOT NULL, count INTEGER NOT NULL, undone INTEGER NOT NULL DEFAULT 0,
 created_at TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')));
CREATE TABLE IF NOT EXISTS imported_knowledge (
 batch_id INTEGER REFERENCES import_batches(id) ON DELETE CASCADE,
 knowledge_id INTEGER REFERENCES knowledge(id) ON DELETE SET NULL);
CREATE INDEX IF NOT EXISTS imported_by_batch ON imported_knowledge(batch_id);
CREATE TABLE IF NOT EXISTS schedules (
 id INTEGER PRIMARY KEY, branch TEXT NOT NULL, weekday INTEGER NOT NULL, opens TEXT NOT NULL, closes TEXT NOT NULL,
 valid_from TEXT NOT NULL, valid_until TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', verified_by TEXT NOT NULL,
 source_url TEXT NOT NULL, source_title TEXT NOT NULL, checked_at TEXT NOT NULL, closed INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS jobs (
 id INTEGER PRIMARY KEY, url TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'queued', imported INTEGER NOT NULL DEFAULT 0, error TEXT,
 created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')));
CREATE TABLE IF NOT EXISTS audit (
 id INTEGER PRIMARY KEY, actor_id INTEGER REFERENCES users(id) ON DELETE SET NULL, action TEXT NOT NULL, target TEXT NOT NULL,
 created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')));
CREATE TABLE IF NOT EXISTS renewals (
 idempotency_key TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, loan_id TEXT NOT NULL, state TEXT NOT NULL, result TEXT);
CREATE TABLE IF NOT EXISTS channel_events (
 event_key TEXT PRIMARY KEY, channel TEXT NOT NULL, status TEXT NOT NULL, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS channel_tokens (
 channel TEXT PRIMARY KEY, access_token TEXT NOT NULL, refresh_token TEXT NOT NULL DEFAULT '',
 expires_at INTEGER NOT NULL DEFAULT 0, updated_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS demo_reservations (
 book_id INTEGER NOT NULL, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 due_date TEXT, renewed INTEGER NOT NULL DEFAULT 0,
 PRIMARY KEY(book_id, user_id));
CREATE TABLE IF NOT EXISTS books (
 id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, author TEXT NOT NULL DEFAULT '', year TEXT NOT NULL DEFAULT '',
 kind TEXT NOT NULL DEFAULT 'books', subjects TEXT NOT NULL DEFAULT '', description TEXT NOT NULL DEFAULT '',
 source_url TEXT NOT NULL UNIQUE, checked_at TEXT NOT NULL, published INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS book_marc (
 book_id INTEGER PRIMARY KEY REFERENCES books(id) ON DELETE CASCADE,
 source_url TEXT NOT NULL, checked_at TEXT NOT NULL, snapshot_sha256 TEXT NOT NULL,
 subjects TEXT NOT NULL, summary TEXT NOT NULL, audience TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS book_dspace_sync (
 book_id INTEGER PRIMARY KEY REFERENCES books(id) ON DELETE CASCADE,
 source_url TEXT NOT NULL UNIQUE, snapshot_sha256 TEXT NOT NULL,
 synced_fields_sha256 TEXT NOT NULL, last_reconciled_at TEXT NOT NULL,
 upstream_status TEXT NOT NULL DEFAULT 'active');
CREATE TABLE IF NOT EXISTS catalog_stock (
 book_id INTEGER PRIMARY KEY REFERENCES books(id) ON DELETE CASCADE,
 total_copies INTEGER NOT NULL CHECK(total_copies >= 0 AND total_copies <= 999),
 updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')));
CREATE TABLE IF NOT EXISTS catalog_loans (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
 user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 status TEXT NOT NULL CHECK(status IN ('reserved','checked_out','returned','cancelled')),
 reserved_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
 checked_out_at TEXT,
 due_date TEXT,
 returned_at TEXT,
 renewed INTEGER NOT NULL DEFAULT 0 CHECK(renewed IN (0,1)),
 fee_days INTEGER NOT NULL DEFAULT 0,
 fee_amount INTEGER NOT NULL DEFAULT 0,
 fee_status TEXT NOT NULL DEFAULT 'none' CHECK(fee_status IN ('none','unpaid','paid','waived')),
 fee_settled_at TEXT,
 fee_note TEXT,
 hold_until TEXT);
CREATE TABLE IF NOT EXISTS fee_payments (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 txn_ref TEXT NOT NULL UNIQUE,
 amount INTEGER NOT NULL CHECK(amount > 0),
 status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','paid','failed','review')),
 created_at INTEGER NOT NULL, settled_at INTEGER,
 response_code TEXT, transaction_no TEXT, bank_code TEXT);
CREATE TABLE IF NOT EXISTS fee_payment_loans (
 payment_id INTEGER NOT NULL REFERENCES fee_payments(id) ON DELETE CASCADE,
 loan_id INTEGER NOT NULL REFERENCES catalog_loans(id) ON DELETE CASCADE,
 amount INTEGER NOT NULL,
 PRIMARY KEY(payment_id,loan_id));
CREATE VIEW IF NOT EXISTS books_discovery AS
 SELECT b.*, m.subjects AS marc_subjects, m.summary AS marc_summary,
        m.audience AS marc_audience, m.checked_at AS marc_checked_at
 FROM books b LEFT JOIN book_marc m ON m.book_id=b.id AND m.source_url=b.source_url;
CREATE VIRTUAL TABLE IF NOT EXISTS books_fts USING fts5(
 title, author, subjects, description, marc_subjects, marc_summary, isbn, year,
 tokenize="unicode61 remove_diacritics 2 tokenchars '+#_'"
);
CREATE VIRTUAL TABLE IF NOT EXISTS books_fts_vocab USING fts5vocab(books_fts, row);
CREATE INDEX IF NOT EXISTS ix_messages_conversation ON messages(conversation_id,id);
CREATE INDEX IF NOT EXISTS ix_conversations_user ON conversations(user_id,updated_at);
CREATE INDEX IF NOT EXISTS idx_books_pub_kind_id ON books(published,kind,id DESC);
CREATE INDEX IF NOT EXISTS idx_books_underscore ON books(id)
 WHERE instr(title,'_') OR instr(subjects,'_');
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_sessions_expires ON sessions(expires_at);
CREATE INDEX IF NOT EXISTS idx_renewals_user_loan_state ON renewals(user_id,loan_id,state);
CREATE INDEX IF NOT EXISTS idx_feedback_message ON feedback(message_id);
CREATE INDEX IF NOT EXISTS idx_schedules_lookup ON schedules(weekday,valid_from,valid_until,branch);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
CREATE INDEX IF NOT EXISTS idx_catalog_loans_user_status ON catalog_loans(user_id,status,id DESC);
CREATE INDEX IF NOT EXISTS idx_catalog_loans_book_status ON catalog_loans(book_id,status);
CREATE INDEX IF NOT EXISTS idx_fee_payments_user ON fee_payments(user_id,created_at);
CREATE INDEX IF NOT EXISTS idx_fee_payment_loans_loan ON fee_payment_loans(loan_id);
CREATE INDEX IF NOT EXISTS idx_audit_created_at ON audit(created_at DESC,id DESC);
CREATE INDEX IF NOT EXISTS idx_audit_actor_id ON audit(actor_id,id DESC);
CREATE INDEX IF NOT EXISTS idx_messages_gap_lookup ON messages(role,status,mode,id);
CREATE TABLE IF NOT EXISTS catalog_revision (id INTEGER PRIMARY KEY CHECK(id=1), value INTEGER NOT NULL);
INSERT OR IGNORE INTO catalog_revision VALUES (1,0);
"""

for table in ('books','book_marc'):
    for event in ('INSERT','UPDATE','DELETE'):
        SCHEMA+=f"""
CREATE TRIGGER IF NOT EXISTS catalog_revision_{table}_{event.lower()}
AFTER {event} ON {table}
BEGIN UPDATE catalog_revision SET value=value+1 WHERE id=1; END;
"""

_BOOKS_FTS_TRIGGERS = (
    (
        'books_fts_books_insert',
        f"""CREATE TRIGGER IF NOT EXISTS books_fts_books_insert
AFTER INSERT ON books
BEGIN
 DELETE FROM books_fts WHERE rowid=NEW.id;
 INSERT INTO books_fts(rowid,title,author,subjects,description,marc_subjects,marc_summary,isbn,year)
 {_BOOKS_FTS_SELECT} WHERE b.id=NEW.id;
END""",
    ),
    (
        'books_fts_books_update',
        f"""CREATE TRIGGER IF NOT EXISTS books_fts_books_update
AFTER UPDATE ON books
BEGIN
 DELETE FROM books_fts WHERE rowid=OLD.id;
 DELETE FROM books_fts WHERE rowid=NEW.id;
 INSERT INTO books_fts(rowid,title,author,subjects,description,marc_subjects,marc_summary,isbn,year)
 {_BOOKS_FTS_SELECT} WHERE b.id=NEW.id;
END""",
    ),
    (
        'books_fts_books_delete',
        """CREATE TRIGGER IF NOT EXISTS books_fts_books_delete
AFTER DELETE ON books
BEGIN
 DELETE FROM books_fts WHERE rowid=OLD.id;
END""",
    ),
    (
        'books_fts_marc_insert',
        f"""CREATE TRIGGER IF NOT EXISTS books_fts_marc_insert
AFTER INSERT ON book_marc
BEGIN
 DELETE FROM books_fts WHERE rowid=NEW.book_id;
 INSERT INTO books_fts(rowid,title,author,subjects,description,marc_subjects,marc_summary,isbn,year)
 {_BOOKS_FTS_SELECT} WHERE b.id=NEW.book_id;
END""",
    ),
    (
        'books_fts_marc_update',
        f"""CREATE TRIGGER IF NOT EXISTS books_fts_marc_update
AFTER UPDATE ON book_marc
BEGIN
 DELETE FROM books_fts WHERE rowid=OLD.book_id;
 DELETE FROM books_fts WHERE rowid=NEW.book_id;
 INSERT INTO books_fts(rowid,title,author,subjects,description,marc_subjects,marc_summary,isbn,year)
 {_BOOKS_FTS_SELECT} WHERE b.id IN (OLD.book_id,NEW.book_id);
END""",
    ),
    (
        'books_fts_marc_delete',
        f"""CREATE TRIGGER IF NOT EXISTS books_fts_marc_delete
AFTER DELETE ON book_marc
BEGIN
 DELETE FROM books_fts WHERE rowid=OLD.book_id;
 INSERT INTO books_fts(rowid,title,author,subjects,description,marc_subjects,marc_summary,isbn,year)
 {_BOOKS_FTS_SELECT} WHERE b.id=OLD.book_id;
END""",
    ),
)

SCHEMA += '\n' + ';\n'.join(ddl for _, ddl in _BOOKS_FTS_TRIGGERS) + ';\n'


def _books_fts_triggers_stale(db):
    row = db.execute(
        "SELECT sql FROM sqlite_schema WHERE type='trigger' AND name='books_fts_books_insert'"
    ).fetchone()
    if row is None or not row[0]:
        return False
    return "'978'" not in row[0]


def _books_fts_missing_isbn(db):
    return (
        db.execute(
            'SELECT 1 FROM books b '
            'LEFT JOIN book_marc m ON m.book_id=b.id AND m.source_url=b.source_url '
            'JOIN books_fts f ON f.rowid=b.id '
            "WHERE f.isbn='' "
            f"AND (instr(lower({_SQL_ISBN_BLOB}),'978')>0 "
            f"OR instr(lower({_SQL_ISBN_BLOB}),'979')>0 "
            f"OR instr(lower({_SQL_ISBN_BLOB}),'isbn')>0) "
            f"AND {_SQL_ISBN_EXPR} != '' "
            'LIMIT 1'
        ).fetchone()
        is not None
    )


def rebuild_books_fts(db):
    """Synchronize books_fts with books and book_marc using SQL-only folding."""
    db.execute('DELETE FROM books_fts')
    db.execute(
        'INSERT INTO books_fts(rowid,title,author,subjects,description,marc_subjects,marc_summary,isbn,year) '
        + _BOOKS_FTS_SELECT
    )


def migrate_history_ids(db):
    for table, definition in HISTORY_TABLES.items():
        ddl = db.execute("SELECT sql FROM sqlite_schema WHERE type='table' AND name=?", (table,)).fetchone()[0]
        if 'AUTOINCREMENT' in ddl.upper():
            continue
        objects = db.execute("SELECT sql FROM sqlite_schema WHERE tbl_name=? AND type IN ('index','trigger') AND sql IS NOT NULL", (table,)).fetchall()
        db.execute(f'CREATE TABLE new_{table} {definition}')
        columns = ','.join(row['name'] for row in db.execute(f'PRAGMA table_info({table})'))
        db.execute(f'INSERT INTO new_{table} ({columns}) SELECT {columns} FROM {table}')
        db.execute(f'DROP TABLE {table}')
        db.execute(f'ALTER TABLE new_{table} RENAME TO {table}')
        for obj in objects:
            db.execute(obj['sql'])
    if db.execute('PRAGMA foreign_key_check').fetchone():
        raise RuntimeError('History migration found broken references; changes were rolled back.')


_ADDED_LOAN_COLUMNS = {
    'fee_days': 'INTEGER NOT NULL DEFAULT 0',
    'fee_amount': 'INTEGER NOT NULL DEFAULT 0',
    'fee_status': "TEXT NOT NULL DEFAULT 'none' CHECK(fee_status IN ('none','unpaid','paid','waived'))",
    'fee_settled_at': 'TEXT',
    'fee_note': 'TEXT',
    'hold_until': 'TEXT',
}


class Store:
    def __init__(self, path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            current_version = db.execute('PRAGMA user_version').fetchone()[0]
            if current_version > SCHEMA_VERSION:
                raise RuntimeError('Database was created by a newer application; refusing to downgrade it.')
            stale_fts_triggers = _books_fts_triggers_stale(db)
            db.executescript(SCHEMA)
            # Rebuilding parent tables must not cascade-delete messages or feedback.
            db.execute('PRAGMA foreign_keys=OFF')
            db.execute('BEGIN IMMEDIATE')
            if stale_fts_triggers:
                for trigger_name, ddl in _BOOKS_FTS_TRIGGERS:
                    db.execute(f'DROP TRIGGER IF EXISTS {trigger_name}')
                    db.execute(ddl)
            columns={x[1] for x in db.execute('PRAGMA table_info(messages)')}
            if 'books' not in columns:
                db.execute("ALTER TABLE messages ADD COLUMN books TEXT NOT NULL DEFAULT '[]'")
            if 'context_query' not in columns:
                db.execute("ALTER TABLE messages ADD COLUMN context_query TEXT NOT NULL DEFAULT ''")
            if 'list_book_ids' not in columns:
                db.execute("ALTER TABLE messages ADD COLUMN list_book_ids TEXT NOT NULL DEFAULT '[]'")
            demo_columns={x[1] for x in db.execute('PRAGMA table_info(demo_reservations)')}
            if 'due_date' not in demo_columns:
                db.execute('ALTER TABLE demo_reservations ADD COLUMN due_date TEXT')
            if 'renewed' not in demo_columns:
                db.execute('ALTER TABLE demo_reservations ADD COLUMN renewed INTEGER NOT NULL DEFAULT 0')
            loan_columns={x[1] for x in db.execute('PRAGMA table_info(catalog_loans)')}
            for name, definition in _ADDED_LOAN_COLUMNS.items():
                if name not in loan_columns:
                    db.execute(f'ALTER TABLE catalog_loans ADD COLUMN {name} {definition}')
            if current_version < 3:
                migrate_history_ids(db)
            has_books = db.execute('SELECT 1 FROM books LIMIT 1').fetchone() is not None
            needs_fts = current_version < 4 or (
                has_books
                and (
                    stale_fts_triggers
                    or db.execute('SELECT 1 FROM books_fts LIMIT 1').fetchone() is None
                    or _books_fts_missing_isbn(db)
                )
            )
            if needs_fts:
                rebuild_books_fts(db)
            if current_version < SCHEMA_VERSION:
                db.execute(f'PRAGMA user_version={SCHEMA_VERSION}')

    @contextmanager
    def connect(self):
        db = sqlite3.connect(str(self.path), timeout=15)
        try:
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA foreign_keys=ON')
            db.execute('PRAGMA busy_timeout=15000')
            db.execute('PRAGMA synchronous=NORMAL')
            db.execute('PRAGMA cache_size=-32768')
            db.execute('PRAGMA temp_store=MEMORY')
            try:
                db.execute('PRAGMA mmap_size=134217728')
            except sqlite3.DatabaseError:
                pass
        except BaseException:
            db.close()
            raise
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
