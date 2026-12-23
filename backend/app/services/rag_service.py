"""Vietnamese lexical baseline and an optional persistent semantic vector index."""
import gc
import hashlib
import json
import logging
import os
import re
import shutil
import sqlite3
import threading
import unicodedata
from bisect import bisect_left, bisect_right
from collections import Counter, OrderedDict
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path
from time import monotonic
from uuid import NAMESPACE_URL, uuid5

from ..config import auto_fastembed_threads, clamped_int

logger = logging.getLogger(__name__)

STOP = {
    'toi', 'minh', 'ban', 'cho', 'hoi', 'la', 'co', 'khong', 'nao', 'nhu',
    'the', 'mot', 'nhung', 'va', 'cua', 've', 'tai', 'thu', 'vien', 'duoc',
    'muon', 'can', 'lam', 'cach', 'huong', 'dan',
}
_FAQ_FILLERS = {'em', 'nha', 'nhe', 'giup', 'voi', 'oi', 'ad'}
_FUZZY_RATIO = 0.84
_FAQ_EDGE_LEAD = re.compile(r'^(?:(?:da|cho hoi)\s+)+')
_FAQ_EDGE_TAIL = re.compile(r'(?:\s+a)+$')
NONSPACING_MARKS = dict.fromkeys(
    code for code in range(0x110000) if unicodedata.category(chr(code)) in ('Mn', 'Cf')
)
NON_SEARCH_CHARACTER = re.compile(r'[^a-z0-9 ]')
_UNCOMMON_CHARACTER = re.compile('[^\x00-\x7f\u0300-\u036f]')
_LIST_BLOCK = re.compile(r'(?m)^\s*(?:[-•]|\d+[.)])\s+')
_SENTENCE_SPLIT = re.compile(r'(?<=[.!?])\s+|\n+')
_NEWLINE_SPLIT = re.compile(r'\n+')


def strip_marks(text):
    """Drop accents from NFD text; any other character outside ASCII becomes a space.

    Vietnamese accents all sit in U+0300–036F, so encoding drops them far faster than a per-character table.
    """
    text = _UNCOMMON_CHARACTER.sub(lambda match: '' if ord(match[0]) in NONSPACING_MARKS else ' ', text)
    return text.encode('ascii', 'ignore').decode('ascii')


# Reviewed entries in these categories name one narrow subject, so their own wording has to select them.
SERVICE_CATEGORIES = frozenset({'desk_rules', 'facilities', 'web_resources', 'about'})


def normalize(text):
    text = unicodedata.normalize('NFD', text.lower().replace('đ', 'd').replace('ð', 'd'))
    if not text.isascii():
        text = strip_marks(text)
    return ' '.join(NON_SEARCH_CHARACTER.sub(' ', text).split())


def tokens(text):
    return set(normalize(text).split()) - STOP


def _faq_normalize(text):
    cleaned = normalize(text)
    cleaned = _FAQ_EDGE_LEAD.sub('', cleaned)
    cleaned = _FAQ_EDGE_TAIL.sub('', cleaned)
    return cleaned.strip()


def _faq_tokens_from_normalized(cleaned):
    raw = cleaned.split()
    filtered = set(raw) - STOP - _FAQ_FILLERS
    return filtered or (set(raw) - STOP)


def _faq_tokens(text):
    return _faq_tokens_from_normalized(_faq_normalize(text))


@lru_cache(maxsize=8192)
def _faq_similar_token(word, token):
    """Compare a pair that passed the length filter in _fuzzy_match."""
    if len(word) == len(token):
        diffs = [i for i, (left, right) in enumerate(zip(word, token)) if left != right]
        if (len(diffs) == 2 and diffs[1] == diffs[0] + 1
                and word[diffs[0]:diffs[1] + 1] == token[diffs[0]:diffs[1] + 1][::-1]):
            return True
    matcher = SequenceMatcher(None, word, token)
    if matcher.quick_ratio() < _FUZZY_RATIO:
        return False
    return matcher.ratio() >= _FUZZY_RATIO


@lru_cache(maxsize=4096)
def _marks(text):
    """Each word without its accents -> the accents it was typed with. "Khoá" and "khóa" carry the same ones."""
    marks = {}
    for word in re.findall(r'[^\W_]+', unicodedata.normalize('NFC', text).lower()):
        letters = unicodedata.normalize('NFD', word)
        marks.setdefault(normalize(word), set()).add(''.join(sorted(c for c in letters if unicodedata.combining(c))) + 'đ' * word.count('đ'))
    return marks


@lru_cache(maxsize=1024)
def _faq_marks(question, aliases, keywords):
    """How an entry spells its words. Text typed without accents says nothing about them."""
    marks = {}
    for text in (question, *aliases, *keywords):
        if not text.isascii():
            for word, spelled in _marks(text).items():
                marks.setdefault(word, set()).update(spelled)
    return marks


def _another_word(typed, held):
    """Whether the reader typed other accents than the entry holds: "số đỏ" is not "sơ đồ"."""
    return bool(typed and held and '' not in typed and '' not in held and typed.isdisjoint(held))


@lru_cache(maxsize=1024)
def _faq_metadata(question, aliases, keywords):
    """Cache only immutable search fields. Answers and publication state stay live."""
    variants = (question, *aliases)
    names = frozenset(_faq_normalize(x) for x in variants)
    phrases = tuple(f' {p} ' for p in map(normalize, keywords) if len(p) >= 3)
    terms = frozenset(_faq_tokens(' '.join((*variants, *keywords))))
    by_length = {}
    for word in terms:
        if len(word) >= 4:
            by_length.setdefault(len(word), []).append(word)
    return names, phrases, terms, tuple((size, tuple(words)) for size, words in by_length.items())


def _short_swaps(word):
    # With at most six characters, even one substitution scores below 0.84.
    # Adjacent transpositions are explicitly allowed by _faq_similar_token.
    return frozenset(
        word[:i] + word[i:i + 2][::-1] + word[i + 2:]
        for i in range(len(word) - 1) if word[i] != word[i + 1]
    )


def _fuzzy_match(word, terms, by_length, swaps):
    size = len(word)
    if size <= 6 and not terms.isdisjoint(swaps[word]):
        return True
    if size < 4:
        return False
    for length, candidates in by_length:
        if size == length and size <= 6:
            continue
        # Upper bound on SequenceMatcher.ratio(), even if every letter matches.
        if 2 * min(size, length) / (size + length) < _FUZZY_RATIO:
            continue
        if any(_faq_similar_token(word, token) for token in candidates):
            return True
    return False


def keyword_search(question, rows):
    q = _faq_normalize(question)
    qt = _faq_tokens_from_normalized(q)
    padded = f' {q} '
    results = []
    if not qt:
        if not q:
            return results
        for row in rows:
            names, _, _, _ = _faq_metadata(
                row['question'], tuple(row['aliases']), tuple(row['keywords']))
            if q in names:
                results.append((row, 10))
        return sorted(results, key=lambda x: (-x[1], x[0]['id']))
    swaps = {word: _short_swaps(word) for word in qt if 3 <= len(word) <= 6}
    typed = {} if question.isascii() else _marks(question)
    for row in rows:
        names, phrases, rt, rt_candidates = _faq_metadata(
            row['question'], tuple(row['aliases']), tuple(row['keywords']))
        exact = q in names
        phrase_hits = [phrase for phrase in phrases if phrase in padded]
        matched = qt & rt
        if typed and matched:
            held = _faq_marks(row['question'], tuple(row['aliases']), tuple(row['keywords']))
            others = sum(_another_word(typed.get(word), held.get(word)) for word in matched)
            if others and 2 * others >= len(matched):
                continue
        common = len(matched)
        coverage = common / len(qt)
        if exact or (phrase_hits and coverage >= 0.45) or (common >= 2 and coverage >= 0.65):
            score = 10 if exact else min(0.99, coverage * 0.7 + min(len(phrase_hits), 2) * 0.15)
            results.append((row, score))
            continue
        # Skip fuzzy work when even matching every eligible word cannot qualify.
        unmatched = [word for word in qt - rt if len(word) >= 3]
        if not unmatched or (not phrase_hits and common + len(unmatched) < 2):
            continue
        threshold = 0.50 if phrase_hits else 0.65
        if (common + len(unmatched) * 0.9) / len(qt) < threshold:
            continue
        fuzzy_hits = sum(_fuzzy_match(word, rt, rt_candidates, swaps) for word in unmatched)
        if not fuzzy_hits or (not phrase_hits and common + fuzzy_hits < 2):
            continue
        effective_coverage = (common + fuzzy_hits * 0.9) / len(qt)
        if effective_coverage >= threshold:
            score = min(0.82, effective_coverage * 0.65 + min(len(phrase_hits), 2) * 0.12)
            results.append((row, score))
    return sorted(results, key=lambda x: (-x[1], x[0]['id']))


def chunk_text(text):
    """Keep raw UTF-8 excerpts under the embedding budget, with 48-byte overlap."""
    offsets = [0]
    for char in text:
        offsets.append(offsets[-1] + len(char.encode('utf-8')))
    chunks, start = [], 0
    while start < len(text):
        end = bisect_right(offsets, offsets[start] + 384) - 1
        chunks.append(text[start:end])
        if end == len(text):
            break
        start = max(start + 1, bisect_left(offsets, offsets[end] - 48))
    return chunks


def sentence_aware_chunks(text, max_bytes=384):
    """Split long text on sentence/line boundaries first so complete source sentences stay intact."""
    if not text:
        return []
    if len(text.encode('utf-8')) <= max_bytes:
        return [text]
    splitter = _NEWLINE_SPLIT if _LIST_BLOCK.search(text) else _SENTENCE_SPLIT
    spans = []
    cursor = 0
    for match in splitter.finditer(text):
        if match.start() > cursor:
            spans.append((cursor, match.start()))
        cursor = match.end()
    if cursor < len(text):
        spans.append((cursor, len(text)))
    if not spans:
        return chunk_text(text)

    chunks = []
    group_start = None
    group_end = None
    for span_start, span_end in spans:
        segment = text[span_start:span_end]
        if len(segment.encode('utf-8')) > max_bytes:
            if group_start is not None:
                chunks.append(text[group_start:group_end])
                group_start = group_end = None
            chunks.extend(chunk_text(segment))
            continue
        if group_start is None:
            group_start, group_end = span_start, span_end
            continue
        candidate = text[group_start:span_end]
        if len(candidate.encode('utf-8')) <= max_bytes:
            group_end = span_end
        else:
            chunks.append(text[group_start:group_end])
            group_start, group_end = span_start, span_end
    if group_start is not None:
        chunks.append(text[group_start:group_end])
    return list(dict.fromkeys(chunk for chunk in chunks if chunk))


def knowledge_chunks(row):
    chunks = chunk_text(row['answer'])
    for text in [row['question'], *row['aliases']]:
        if text and text not in row['answer']:
            chunks.extend(chunk_text(text))
    return chunks


def compact_book_chunks(row, max_bytes=384):
    """Pack title, subjects, and summary into 1-2 composite chunks without standalone author bloat."""
    title = (row.get('question') or row.get('title') or '').strip()
    aliases = row.get('aliases') or []
    # book_document puts [author, subjects, marc_subjects?]; omit standalone author-only vectors.
    subject_parts = [part.strip() for part in aliases[1:] if isinstance(part, str) and part.strip()]
    if not aliases and row.get('subjects'):
        subject_parts.append(str(row['subjects']).strip())
    answer = (row.get('answer') or row.get('description') or '').strip()
    header_parts = [part for part in (title, '; '.join(dict.fromkeys(subject_parts))) if part]
    header = ' | '.join(header_parts)
    if answer and answer != title:
        combined = f'{header}\n{answer}' if header else answer
    else:
        combined = header or title
    if not combined:
        return []
    return sentence_aware_chunks(combined, max_bytes=max_bytes)


def row_fingerprint(row):
    return hashlib.sha256(json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')).hexdigest()


class VectorDocuments(Sequence):
    """Catalog documents projected once per SQLite revision and treated as read-only."""

    def __init__(self, rows, *, metadata_by_id=None):
        self._rows = tuple(rows)
        self.by_id = {row['id']: row for row in self._rows}
        self.row_hashes = {source_id: row_fingerprint(row) for source_id, row in self.by_id.items()}
        self.fingerprint = row_fingerprint(self.row_hashes)
        self.metadata_by_id = metadata_by_id

    def __getitem__(self, index):
        return self._rows[index]

    def __len__(self):
        return len(self._rows)


class IndexBusy(RuntimeError):
    pass


def _configured_fastembed_threads(settings):
    env_raw = os.getenv('RAG_FASTEMBED_THREADS', '').strip()
    if env_raw:
        try:
            return auto_fastembed_threads(int(env_raw))
        except ValueError:
            pass
    configured = getattr(settings, 'rag_fastembed_threads', 0) if settings is not None else 0
    return auto_fastembed_threads(configured)


class VectorIndex:
    def __init__(self, settings):
        self.settings, self.lock = settings, threading.RLock()
        self.store = None
        self.reader_state = threading.Condition()
        self.active_readers = 0
        self.client = self.model = None
        self._query_vectors = OrderedDict()
        self._vector_lock = threading.Lock()
        self._vector_model = None
        self.fingerprint = None
        self.fingerprints = {}
        self._kind_payload_ready = {}
        self._indexes_ensured = set()
        self.namespaces = {}
        self.book_lock = threading.Lock()
        self.book_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='opac-index')
        self.book_job = None
        self.knowledge_job = None
        self.book_revision = 0
        self.book_ready_revision = -1
        self.book_retry_at = 0
        self.knowledge_retry_at = 0
        self.closing = threading.Event()
        self.error = None
        self.model_name = os.getenv('EMBEDDING_MODEL', 'sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2')
        self.local_export = None
        export_path = os.getenv('EMBEDDING_EXPORT', '').strip()
        if export_path:
            from .embedding_model import verified_export
            self.local_export = verified_export(export_path)
            self.model_name = self.local_export['name']

    def _use_compact_books(self):
        return os.getenv('COMPACT_BOOK_CHUNKS', 'false').strip().lower() == 'true'

    def _collection(self, namespace):
        if namespace not in ('knowledge', 'books'):
            raise ValueError('Unsupported vector namespace')
        version = 'chunks_v2_' if namespace == 'books' and self._use_compact_books() else 'chunks_v1_'
        return namespace + '_' + version + hashlib.sha256(self.model_name.encode()).hexdigest()[:12]

    def _alias(self, namespace):
        if namespace not in ('knowledge', 'books'):
            raise ValueError('Unsupported vector namespace')
        return f'{namespace}_v2'

    def _is_remote_client(self):
        if not os.getenv('QDRANT_URL', '').strip() or self.client is None:
            return False
        inner = getattr(self.client, '_client', None)
        return type(inner).__name__ != 'QdrantLocal'

    def _use_aliases(self):
        return self._is_remote_client() and os.getenv('QDRANT_USE_ALIASES', 'true').strip().lower() not in ('0', 'false', 'no')

    def _build_payload(self, row, row_hash, number, text, namespace, *, meta=None, source_revision=0):
        meta = meta or {}
        return {
            'source_id': row['id'],
            'source_type': 'book' if namespace == 'books' else 'knowledge',
            'chunk_index': number,
            'chunk_no': number,
            'row_hash': row_hash,
            'content_hash': row_hash,
            'title': str(row.get('question') or row.get('title') or '')[:300],
            'category': str(meta.get('category') if meta.get('category') is not None else row.get('category') or ''),
            'kind': str(meta.get('kind') if meta.get('kind') is not None else row.get('kind') or ('books' if namespace == 'books' else 'knowledge')),
            'published': True,
            'source_revision': int(source_revision),
            'source_url': str(meta.get('source_url') if meta.get('source_url') is not None else row.get('source_url') or ''),
            'text': text,
        }

    @staticmethod
    def _payload_equivalent(existing_payload, target_payload):
        if not isinstance(existing_payload, dict):
            return False
        if existing_payload == target_payload:
            return True
        if existing_payload.keys() != target_payload.keys():
            return False
        return all(
            key == 'source_revision' or existing_payload[key] == target_payload[key]
            for key in target_payload
        )

    def _ensure_payload_indexes(self, collection):
        from qdrant_client.models import PayloadSchemaType

        if not os.getenv('QDRANT_URL') or collection in self._indexes_ensured:
            return
        self.client.create_payload_index(
            collection, field_name='source_id', field_schema=PayloadSchemaType.INTEGER, wait=True,
        )
        if not self._is_remote_client():
            self._indexes_ensured.add(collection)
            return
        all_ok = True
        for field_name, schema in (
            ('source_type', PayloadSchemaType.KEYWORD),
            ('category', PayloadSchemaType.KEYWORD),
            ('kind', PayloadSchemaType.KEYWORD),
            ('published', PayloadSchemaType.BOOL),
        ):
            try:
                self.client.create_payload_index(
                    collection, field_name=field_name, field_schema=schema, wait=True,
                )
            except Exception as exc:  # noqa: BLE001 - best-effort secondary payload index on remote Qdrant
                all_ok = False
                logger.warning('Could not create payload index %s on %s: %s', field_name, collection, type(exc).__name__)
        if all_ok:
            self._indexes_ensured.add(collection)

    def _sync_alias(self, namespace, collection):
        if not self._use_aliases():
            return
        alias = self._alias(namespace)
        try:
            from qdrant_client.models import (
                CreateAlias,
                CreateAliasOperation,
                DeleteAlias,
                DeleteAliasOperation,
            )
            current = self.client.get_aliases()
            existing_target = next(
                (entry.collection_name for entry in getattr(current, 'aliases', ()) if entry.alias_name == alias),
                None,
            )
            if existing_target == collection:
                return
            ops = []
            if existing_target is not None:
                ops.append(DeleteAliasOperation(delete_alias=DeleteAlias(alias_name=alias)))
            ops.append(CreateAliasOperation(create_alias=CreateAlias(collection_name=collection, alias_name=alias)))
            self.client.update_collection_aliases(change_aliases_operations=ops)
        except Exception as exc:  # noqa: BLE001 - alias updates must never abort an otherwise completed rebuild
            logger.warning('Could not update alias %s -> %s: %s', alias, collection, type(exc).__name__)

    def _chunks_for(self, row, namespace):
        if namespace == 'books' and self._use_compact_books():
            return compact_book_chunks(row)
        return knowledge_chunks(row)

    def _meta_db_path(self):
        if getattr(self, 'shared', False):
            return None
        data_dir = getattr(self.settings, 'data_dir', None)
        if not data_dir:
            return None
        path = data_dir / 'library.sqlite3'
        return path if path.is_file() else None

    def _read_catalog_revision(self, db):
        try:
            row = db.execute('SELECT value FROM catalog_revision WHERE id=1').fetchone()
            return int(row[0]) if row is not None else None
        except sqlite3.Error:
            return None

    def _pg_store(self):
        store = getattr(self, 'store', None)
        return store if getattr(store, 'postgres', False) else None

    def _read_persisted_sync(self, collection, namespace=None):
        pg_store = self._pg_store()
        if pg_store is not None:
            try:
                row = pg_store.query_one(
                    'SELECT collection, corpus_hash, item_count, chunk_count, synced_revision '
                    'FROM vector_sync_state WHERE collection=?',
                    (collection,),
                )
                if row is None:
                    return None
                data = {
                    'collection': row['collection'],
                    'corpus_hash': row['corpus_hash'],
                    'item_count': int(row['item_count']),
                    'chunk_count': int(row['chunk_count']),
                    'catalog_revision': int(row['synced_revision']) if namespace == 'books' else None,
                }
                if namespace == 'books':
                    rev = pg_store.query_one('SELECT value FROM catalog_revision WHERE id=1')
                    data['_current_catalog_revision'] = int(rev[0]) if rev is not None else None
                return data
            except Exception as exc:  # noqa: BLE001 - fall back to full scan if sync metadata unavailable
                logger.warning('Could not read PostgreSQL vector sync state for %s: %s', collection, type(exc).__name__)
                return None
        db_path = self._meta_db_path()
        if db_path is None:
            return None
        try:
            with closing(sqlite3.connect(str(db_path), timeout=5)) as db:
                row = db.execute('SELECT value FROM meta WHERE key=?', (f'vector_sync:{collection}',)).fetchone()
                if row is None:
                    return None
                data = json.loads(row[0])
                if not isinstance(data, dict):
                    return None
                data['_current_catalog_revision'] = self._read_catalog_revision(db)
                return data
        except (sqlite3.Error, ValueError, TypeError):
            return None

    def _write_persisted_sync(self, collection, fingerprint, item_count, chunk_count, namespace):
        pg_store = self._pg_store()
        if pg_store is not None:
            try:
                with pg_store.connect() as db:
                    rev_row = db.execute(
                        'SELECT value FROM catalog_revision WHERE id=1'
                        if namespace == 'books'
                        else 'SELECT value FROM knowledge_revision WHERE id=1'
                    ).fetchone()
                    synced_rev = int(rev_row[0]) if rev_row is not None else 0
                    db.execute(
                        'INSERT INTO vector_sync_state(namespace, collection, alias, corpus_hash, item_count, chunk_count, synced_revision, updated_at) '
                        'VALUES (?, ?, ?, ?, ?, ?, ?, now()) '
                        'ON CONFLICT (namespace) DO UPDATE SET '
                        'collection=excluded.collection, alias=excluded.alias, corpus_hash=excluded.corpus_hash, '
                        'item_count=excluded.item_count, chunk_count=excluded.chunk_count, '
                        'synced_revision=excluded.synced_revision, updated_at=now()',
                        (namespace, collection, self._alias(namespace), fingerprint, int(item_count), int(chunk_count), synced_rev),
                    )
            except Exception as exc:  # noqa: BLE001
                logger.warning('Could not persist PostgreSQL vector sync state for %s: %s', collection, type(exc).__name__)
            return
        db_path = self._meta_db_path()
        if db_path is None:
            return
        try:
            with closing(sqlite3.connect(str(db_path), timeout=5)) as db:
                db.execute('CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
                db.execute('BEGIN IMMEDIATE')
                cat_rev = self._read_catalog_revision(db) if namespace == 'books' else None
                payload = json.dumps({
                    'collection': collection,
                    'corpus_hash': fingerprint,
                    'item_count': item_count,
                    'chunk_count': chunk_count,
                    'catalog_revision': cat_rev,
                }, separators=(',', ':'))
                db.execute('INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)', (f'vector_sync:{collection}', payload))
                db.commit()
        except sqlite3.Error as exc:
            logger.warning('Could not persist vector sync metadata for %s: %s', collection, type(exc).__name__)

    def _clear_persisted_sync_collections(self, collections):
        if not collections:
            return
        pg_store = self._pg_store()
        if pg_store is not None:
            try:
                with pg_store.connect() as db:
                    for col in collections:
                        db.execute('DELETE FROM vector_sync_state WHERE collection=?', (col,))
            except Exception as exc:  # noqa: BLE001 - best-effort sync metadata cleanup
                logger.warning('Could not clear PostgreSQL vector sync state: %s', type(exc).__name__)
            return
        db_path = self._meta_db_path()
        if db_path is None:
            return
        try:
            with closing(sqlite3.connect(str(db_path), timeout=5)) as db:
                for col in collections:
                    db.execute('DELETE FROM meta WHERE key=?', (f'vector_sync:{col}',))
                db.commit()
        except sqlite3.Error:
            pass

    def _clear_persisted_sync(self, namespace=None):
        targets = [self._collection(namespace)] if namespace else [self._collection('knowledge'), self._collection('books')]
        self._clear_persisted_sync_collections(targets)

    def _try_persisted_fast_path(self, collection, fingerprint, item_count, namespace):
        persisted = self._read_persisted_sync(collection, namespace=namespace)
        if not persisted:
            return None
        if (persisted.get('collection') != collection
                or persisted.get('corpus_hash') != fingerprint
                or persisted.get('item_count') != item_count):
            return None
        if namespace == 'books':
            saved_rev = persisted.get('catalog_revision')
            current_rev = persisted.get('_current_catalog_revision')
            if saved_rev is not None and current_rev is not None and saved_rev != current_rev:
                return None
        expected_chunks = persisted.get('chunk_count')
        if not isinstance(expected_chunks, int) or expected_chunks < 0:
            return None
        if item_count > 0 and expected_chunks == 0:
            return None
        try:
            info = self.client.get_collection(collection)
            points_count = getattr(info, 'points_count', None)
        except Exception as exc:  # noqa: BLE001 - fall back to full scan on any vector backend error
            logger.warning('Persisted vector check failed for %s (%s); falling back to full scan', collection, type(exc).__name__)
            return None
        if points_count != expected_chunks:
            return None
        return points_count

    def _init(self, model=True):
        if self.client is None:
            from qdrant_client import QdrantClient
            url = os.getenv('QDRANT_URL', '').strip()
            self.client = (
                QdrantClient(url=url, api_key=os.getenv('QDRANT_API_KEY') or None, timeout=5, check_compatibility=False)
                if url
                else QdrantClient(path=str(self.settings.data_dir / 'vectors'))
            )
        if model and self.model is None:
            threads = _configured_fastembed_threads(self.settings)
            if self.local_export:
                from .embedding_model import load_local_model
                self.model = load_local_model(self.local_export, threads=threads)
            else:
                from fastembed import TextEmbedding
                self.model = TextEmbedding(model_name=self.model_name, cache_dir=str(self.settings.data_dir / 'models'), threads=threads)

    @contextmanager
    def _read_access(self):
        if not self.lock.acquire(blocking=False):
            raise IndexBusy('Vector index is busy')
        try:
            limit = 4 if os.getenv('QDRANT_URL') else 1
            with self.reader_state:
                if self.closing.is_set() or self.active_readers >= limit:
                    raise IndexBusy('Vector index is busy')
                self.active_readers += 1
        finally:
            self.lock.release()
        try:
            yield
        finally:
            with self.reader_state:
                self.active_readers -= 1
                if self.active_readers == 0:
                    self.reader_state.notify_all()

    @contextmanager
    def _write_access(self, *, blocking=True):
        if not self.lock.acquire(blocking=blocking):
            raise IndexBusy('Vector index is busy')
        try:
            # Holding the writer lock stops new admissions while existing reads drain.
            with self.reader_state:
                if not blocking and self.active_readers:
                    raise IndexBusy('Vector index is busy')
                self.reader_state.wait_for(lambda: self.active_readers == 0)
            yield
        finally:
            self.lock.release()

    def invalidate(self, namespace=None):
        with self._write_access():
            if namespace is None:
                self.fingerprints.clear()
                self.fingerprint = None
                with self.book_lock:
                    self.knowledge_retry_at = 0
                for status in self.namespaces.values():
                    status['ready'] = False
                self._clear_persisted_sync()
                return
            collection = self._collection(namespace)
            self.fingerprints.pop(collection, None)
            if namespace == 'knowledge':
                with self.book_lock:
                    self.knowledge_retry_at = 0
            elif namespace == 'books':
                with self.book_lock:
                    self.book_revision += 1
            if namespace in self.namespaces:
                self.namespaces[namespace]['ready'] = False
            if not self.fingerprints:
                self.fingerprint = None
            self._clear_persisted_sync(namespace)

    def invalidate_books(self):
        with self.book_lock:
            self.book_revision += 1
        self._clear_persisted_sync('books')

    def is_namespace_synced(self, namespace):
        collection = self._collection(namespace)
        return collection in self.fingerprints or bool(self.namespaces.get(namespace, {}).get('ready'))

    def sync_incremental(self, namespace, rows):
        """Refresh in-memory fingerprint and persisted sync state after outbox drains cleanly."""
        with self._write_access():
            collection = self._collection(namespace)
            self._init(model=False)
            corpus = rows if isinstance(rows, VectorDocuments) else VectorDocuments(rows)
            exists = self.client.collection_exists(collection)
            if not exists:
                if len(corpus) > 0:
                    return False
                points_count = 0
            else:
                info = self.client.get_collection(collection)
                points_count = getattr(info, 'points_count', None)
                if not isinstance(points_count, int):
                    return False
            self.fingerprints[collection] = corpus.fingerprint
            self.fingerprint = corpus.fingerprint
            self.error = None
            self.namespaces[namespace] = {'sources': len(corpus), 'chunks': points_count, 'ready': True}
            with self.book_lock:
                if namespace == 'books':
                    self.book_ready_revision = self.book_revision
                    self.book_retry_at = 0
                elif namespace == 'knowledge':
                    self.knowledge_retry_at = 0
            if exists or len(corpus) == 0:
                self._write_persisted_sync(collection, corpus.fingerprint, len(corpus), points_count, namespace)
            return True

    def _local_collections_root(self):
        if os.getenv('QDRANT_URL', '').strip():
            return None
        inner = getattr(self.client, '_client', None)
        location = getattr(inner, 'location', None)
        if location == ':memory:':
            return None
        if isinstance(location, (str, os.PathLike)) and str(location).strip():
            vectors_dir = Path(location)
        else:
            data_dir = getattr(self.settings, 'data_dir', None)
            if not data_dir:
                return None
            vectors_dir = Path(data_dir) / 'vectors'
        root = (vectors_dir / 'collection').resolve()
        return root if root.is_dir() else None

    def _close_local_collection(self, name):
        inner = getattr(self.client, '_client', None)
        collections = getattr(inner, 'collections', None)
        if not isinstance(collections, dict):
            return
        local_col = collections.get(name)
        close = getattr(local_col, 'close', None)
        if callable(close):
            try:
                close()
            except Exception as exc:  # noqa: BLE001 - best-effort handle release before deletion
                logger.warning('Could not close local collection %s before deletion: %s', name, type(exc).__name__)

    def prune_legacy_collections(self):
        """Remove obsolete library collections and local orphan folders while preserving active collections."""
        with self._write_access():
            self._init(model=False)
            active = {self._collection('knowledge'), self._collection('books')}
            is_local = not os.getenv('QDRANT_URL', '').strip()
            removed = set()
            for col in self.client.get_collections().collections:
                name = col.name
                if name in active:
                    continue
                if name.startswith(('knowledge_', 'books_')):
                    if is_local:
                        self._close_local_collection(name)
                    self.client.delete_collection(name)
                    removed.add(name)
            if is_local:
                gc.collect()
                collections_root = self._local_collections_root()
                if collections_root is not None:
                    live = {col.name for col in self.client.get_collections().collections}
                    keep = active | live
                    for entry in sorted(collections_root.iterdir(), key=lambda path: path.name):
                        if entry.is_symlink() or not entry.is_dir():
                            continue
                        try:
                            resolved = entry.resolve()
                        except OSError:
                            continue
                        if resolved.parent != collections_root or entry.name in keep:
                            continue
                        try:
                            shutil.rmtree(resolved)
                            removed.add(entry.name)
                        except OSError as exc:
                            logger.warning('Could not remove orphan local collection %s: %s', entry.name, type(exc).__name__)
            pruned = sorted(removed)
            if pruned:
                self._clear_persisted_sync_collections(pruned)
                logger.info('Pruned legacy vector collections: %s', ', '.join(pruned))
            return pruned

    def prepare_knowledge(self, load_rows):
        with self.book_lock:
            if self.closing.is_set():
                return 'unavailable'
            if self.knowledge_job is not None and not self.knowledge_job.done():
                return 'preparing'
            if self.namespaces.get('knowledge', {}).get('ready') and self.model is not None:
                return 'ready'
            self.knowledge_job = self.book_pool.submit(self._prepare_knowledge, load_rows)
            return 'preparing'

    def _prepare_knowledge(self, load_rows):
        with self._write_access():
            try:
                if self.closing.is_set():
                    return
                rows = load_rows()
                self.rebuild(rows)
                if rows and not self.closing.is_set():
                    self._init()
                with self.book_lock:
                    self.knowledge_retry_at = 0
            except Exception as exc:  # noqa: BLE001 - isolate background warmup failures and record error
                logger.warning('Knowledge vector warmup failed: %s', type(exc).__name__, extra={'error_type': type(exc).__name__})
                self.error = type(exc).__name__
                with self.book_lock:
                    if os.getenv('QDRANT_URL', '').strip() and not getattr(self.settings, 'testing', False):
                        self.knowledge_retry_at = monotonic() + 30
                self.namespaces.setdefault('knowledge', {'sources': 0, 'chunks': 0})['ready'] = False

    def prepare_books(self, load_rows):
        with self.book_lock:
            if self.closing.is_set() or monotonic() < self.book_retry_at:
                return 'unavailable'
            if self.book_job is not None and not self.book_job.done():
                return 'preparing'
            if self.book_ready_revision == self.book_revision and self.namespaces.get('books', {}).get('ready'):
                return 'ready'
            self.book_job = self.book_pool.submit(self._prepare_books, load_rows, self.book_revision)
            return 'preparing'

    def _prepare_books(self, load_rows, revision):
        try:
            rows = load_rows()
            with self._write_access():
                self.rebuild(rows, 'books')
                if rows and not self.closing.is_set():
                    self._init()
        except Exception as exc:  # noqa: BLE001 - isolate background warmup failures and back off retry
            logger.warning('Book vector warmup failed: %s', type(exc).__name__, extra={'error_type': type(exc).__name__})
            with self.book_lock:
                self.book_retry_at = monotonic() + 30
                self.namespaces.setdefault('books', {'sources': 0, 'chunks': 0})['ready'] = False
                self.error = type(exc).__name__
        else:
            with self.book_lock:
                self.book_ready_revision = revision
                self.book_retry_at = 0

    def _embed_batch(self, texts):
        """Retry smaller ONNX inputs only after releasing the failed batch's traceback."""
        try:
            vectors = list(self.model.embed(texts))
        except MemoryError:
            if len(texts) <= 1:
                raise
        else:
            if len(vectors) != len(texts):
                raise ValueError('Incomplete embedding batch')
            return vectors
        middle = len(texts) // 2
        return self._embed_batch(texts[:middle]) + self._embed_batch(texts[middle:])

    def rebuild(self, rows, namespace='knowledge', *, metadata_by_id=None):
        from qdrant_client.models import (
            PointIdsList,
            PointStruct,
        )
        with self._write_access():
            try:
                collection = self._collection(namespace)
                self._init(model=False)
                corpus = rows if isinstance(rows, VectorDocuments) else VectorDocuments(rows)
                effective_meta = metadata_by_id if metadata_by_id is not None else getattr(corpus, 'metadata_by_id', None)
                row_hashes, fingerprint = corpus.row_hashes, corpus.fingerprint
                exists = self.client.collection_exists(collection)
                if exists and fingerprint == self.fingerprints.get(collection):
                    self.error = None
                    self.namespaces[namespace]['ready'] = True
                    self._sync_alias(namespace, collection)
                    return len(rows)
                if exists:
                    fast_chunks = self._try_persisted_fast_path(collection, fingerprint, len(rows), namespace)
                    if fast_chunks is not None:
                        self.fingerprints[collection] = fingerprint
                        self.fingerprint, self.error = fingerprint, None
                        self.namespaces[namespace] = {'sources': len(rows), 'chunks': fast_chunks, 'ready': True}
                        # A collection built ahead of a model change is complete, but the alias still names the old one.
                        self._sync_alias(namespace, collection)
                        return len(rows)
                documents = {}
                for row in rows:
                    row_hash = row_hashes[row['id']]
                    meta = effective_meta.get(row['id']) if effective_meta else None
                    for number, text in enumerate(self._chunks_for(row, namespace)):
                        chunk_id = str(uuid5(NAMESPACE_URL, f'{collection}:{row["id"]}:{row_hash}:{number}'))
                        documents[chunk_id] = self._build_payload(
                            row, row_hash, number, text, namespace, meta=meta, source_revision=0,
                        )
                total = len(documents)
                obsolete, offset = [], None
                if exists:
                    from qdrant_client.models import (
                        OverwritePayloadOperation,
                        SetPayload,
                    )
                    remote = self._is_remote_client()
                    self.namespaces[namespace] = {'sources': len(rows), 'chunks': 0,
                                                  'target_chunks': total, 'ready': False}
                    while True:
                        if self.closing.is_set():
                            raise RuntimeError('Index is shutting down')
                        # Compare one page at a time. Local Qdrant sorts all IDs per page.
                        page, offset = self.client.scroll(collection, offset=offset, limit=256 if remote else 4096,
                                                          with_payload=True, with_vectors=False)
                        updates = []
                        for point in page:
                            key = str(point.id)
                            target = documents.get(key)
                            if target is None:
                                obsolete.append(point.id)
                            elif self._payload_equivalent(point.payload, target):
                                del documents[key]
                            elif (remote and namespace == 'books' and point.payload
                                  and point.payload.keys() == {'source_id', 'row_hash', 'chunk_index', 'text'}
                                  and all(target[k] == v for k, v in point.payload.items())):
                                # Same model collection, deterministic ID, source and text.
                                # Upgrade legacy metadata without running ONNX again.
                                updates.append(OverwritePayloadOperation(
                                    overwrite_payload=SetPayload(payload=target, points=[point.id])))
                                del documents[key]
                        for start in range(0, len(updates), 64):
                            self.client.batch_update_points(collection, update_operations=updates[start:start + 64], wait=True)
                        self.namespaces[namespace]['chunks'] = total - len(documents)
                        if offset is None:
                            break
                changed = list(documents.items())
                if changed:
                    self.namespaces[namespace] = {'sources': len(rows), 'chunks': total - len(changed),
                                                  'target_chunks': total, 'ready': False}
                    self._init()
                    counts = Counter(payload['text'] for _, payload in changed)
                    shared = OrderedDict()
                    batch_size = 16 if namespace == "books" else 64
                    for start in range(0, len(changed), batch_size):
                        if self.closing.is_set():
                            raise RuntimeError('Index is shutting down')
                        batch = changed[start:start + batch_size]
                        texts = list(dict.fromkeys(payload['text'] for _, payload in batch if payload['text'] not in shared))
                        vectors = self._embed_batch(texts) if texts else []
                        by_text = dict(zip(texts, vectors))
                        shared.update((text, vector) for text, vector in by_text.items() if counts[text] > 1)
                        batch_vectors = [shared[text] if text in shared else by_text[text]
                                         for text in (payload['text'] for _, payload in batch)]
                        if not exists:
                            self._indexes_ensured.discard(collection)
                            self._create_collection(collection, len(batch_vectors[0]))
                            self._ensure_payload_indexes(collection)
                            exists = True
                        self.client.upsert(collection, points=[PointStruct(id=chunk_id, vector=vector.tolist(), payload=payload)
                                           for (chunk_id, payload), vector in zip(batch, batch_vectors)], wait=True)
                        self.namespaces[namespace]['chunks'] += len(batch)
                        while len(shared) > 512:
                            shared.popitem(last=False)
                for start in range(0, len(obsolete), 512):
                    self.client.delete(collection, points_selector=PointIdsList(points=obsolete[start:start + 512]), wait=True)
                self.fingerprints[collection] = fingerprint
                self.fingerprint, self.error = fingerprint, None
                if namespace == 'knowledge':
                    with self.book_lock:
                        self.knowledge_retry_at = 0
                self.namespaces[namespace] = {'sources': len(rows), 'chunks': total, 'ready': True}
                if namespace == 'books' and exists:
                    self._kind_payload_ready[collection] = True
                if exists:
                    self._ensure_payload_indexes(collection)
                    self._sync_alias(namespace, collection)
                if exists or not total:
                    self._write_persisted_sync(collection, fingerprint, len(rows), total, namespace)
                return len(rows)
            except Exception as exc:
                self.error = type(exc).__name__
                self.fingerprints.pop(self._collection(namespace), None)
                self.namespaces.setdefault(namespace, {'sources': 0, 'chunks': 0})['ready'] = False
                self._clear_persisted_sync(namespace)
                raise

    def _create_collection(self, collection, vector_size):
        from qdrant_client.models import (
            Distance,
            HnswConfigDiff,
            OptimizersConfigDiff,
            VectorParams,
        )

        on_disk_env = os.getenv('QDRANT_ON_DISK', '').strip().lower()
        if on_disk_env in ('0', 'false', 'no'):
            self.client.create_collection(
                collection,
                vectors_config=VectorParams(size=vector_size, distance=Distance.COSINE, on_disk=False),
                hnsw_config=HnswConfigDiff(on_disk=False),
                optimizers_config=OptimizersConfigDiff(memmap_threshold=0),
            )
            return
        self.client.create_collection(
            collection,
            vectors_config=VectorParams(size=vector_size, distance=Distance.COSINE),
        )

    def query_vector(self, question):
        # Cache embeddings, never retrieved rows. Filters and source validity are
        # reevaluated even on a hit. Keep raw questions out of cache keys.
        key = hashlib.sha256(question.encode('utf-8')).digest()
        model = self.model
        with self._vector_lock:
            if self._vector_model is not model:
                self._query_vectors.clear()
                self._vector_model = model
            hit = self._query_vectors.get(key)
            if hit and hit[0] > monotonic():
                self._query_vectors.move_to_end(key)
                return list(hit[1])
        vector = next(model.query_embed(question)).tolist()
        cache_ttl = clamped_int('RAG_QUERY_VECTOR_CACHE_TTL', 120, 30, 3600)
        cache_max = clamped_int('RAG_QUERY_VECTOR_CACHE_SIZE', 128, 64, 4096)
        with self._vector_lock:
            if model is self._vector_model:
                self._query_vectors[key] = (monotonic() + cache_ttl, tuple(vector))
                self._query_vectors.move_to_end(key)
                if len(self._query_vectors) > cache_max:
                    self._query_vectors.popitem(last=False)
        return vector

    def upsert_source(self, namespace, document, *, meta=None, source_revision=0):
        """Incrementally replace all vector points for one published source."""
        from qdrant_client.models import (
            FieldCondition,
            Filter,
            FilterSelector,
            MatchValue,
            PointStruct,
        )
        source_id = document['id']
        row_hash = row_fingerprint(document)
        chunks = self._chunks_for(document, namespace)
        with self._write_access():
            collection = self._collection(namespace)
            self._init(model=bool(chunks))
            exists = self.client.collection_exists(collection)
            points = []
            if chunks:
                vectors = self._embed_batch(chunks)
                if not exists:
                    self._indexes_ensured.discard(collection)
                    self._create_collection(collection, len(vectors[0]))
                    self._ensure_payload_indexes(collection)
                    self._sync_alias(namespace, collection)
                    exists = True
                for number, (text, vector) in enumerate(zip(chunks, vectors)):
                    chunk_id = str(uuid5(NAMESPACE_URL, f'{collection}:{source_id}:{row_hash}:{number}'))
                    payload = self._build_payload(
                        document, row_hash, number, text, namespace, meta=meta, source_revision=source_revision,
                    )
                    points.append(PointStruct(id=chunk_id, vector=vector.tolist(), payload=payload))
            if exists:
                self.client.delete(
                    collection,
                    points_selector=FilterSelector(
                        filter=Filter(must=[FieldCondition(key='source_id', match=MatchValue(value=source_id))])
                    ),
                    wait=True,
                )
            if points:
                self.client.upsert(collection, points=points, wait=True)
                if namespace == 'books':
                    self._kind_payload_ready[collection] = True
            self.fingerprints.pop(collection, None)
            self._clear_persisted_sync(namespace)
            return len(points)

    def delete_source(self, namespace, source_id):
        """Remove all vector points belonging to a withdrawn or deleted source."""
        from qdrant_client.models import (
            FieldCondition,
            Filter,
            FilterSelector,
            MatchValue,
        )
        with self._write_access():
            collection = self._collection(namespace)
            self._init(model=False)
            if not self.client.collection_exists(collection):
                return
            self.client.delete(
                collection,
                points_selector=FilterSelector(
                    filter=Filter(must=[FieldCondition(key='source_id', match=MatchValue(value=source_id))])
                ),
                wait=True,
            )
            self.fingerprints.pop(collection, None)
            self._clear_persisted_sync(namespace)

    def collection_source_ids(self, namespace):
        """Return the set of distinct source_id values currently stored in Qdrant."""
        collection = self._collection(namespace)
        if self.client is None:
            with self._write_access():
                self._init(model=False)
        with self._read_access():
            if self.client is None or not self.client.collection_exists(collection):
                return set()
            ids = set()
            offset = None
            while True:
                page, offset = self.client.scroll(
                    collection, offset=offset, limit=4096,
                    with_payload=['source_id'], with_vectors=False,
                )
                for point in page:
                    sid = (point.payload or {}).get('source_id')
                    if isinstance(sid, int):
                        ids.add(sid)
                if offset is None:
                    break
            return ids

    def _has_kind_payload(self, collection):
        cached = self._kind_payload_ready.get(collection)
        if cached is not None:
            return cached
        if not self._is_remote_client():
            self._kind_payload_ready[collection] = False
            return False
        try:
            sample, _ = self.client.scroll(collection, limit=10, with_payload=['kind'], with_vectors=False)
            ready = bool(sample) and all(bool((pt.payload or {}).get('kind')) for pt in sample)
        except Exception:  # noqa: BLE001 - fall back safely if kind probe fails
            ready = False
        self._kind_payload_ready[collection] = ready
        return ready

    def embed_texts(self, texts: list[str]):
        """Serialize ONNX/fastembed encoding under VectorIndex.lock for admin utilities."""
        if not texts:
            return []
        with self.lock:
            model = self.model
            if model is None:
                return None
            return list(model.embed(texts))

    def _query_collection_chunks(self, question, corpus, namespace, collection, *, source_ids=None, kind=None, limit=None):
        from qdrant_client.models import FieldCondition, Filter, MatchAny, MatchValue

        vector = self.query_vector(question)
        allowed_ids = None
        if (
            namespace == 'books'
            and kind in ('books', 'digital')
            and self._is_remote_client()
            and self._has_kind_payload(collection)
        ):
            # Use indexed KEYWORD payload filter instead of serializing 14k+ IDs into MatchAny.
            query_filter = Filter(must=[FieldCondition(key='kind', match=MatchValue(value=kind))])
        elif source_ids is None:
            query_filter = None
        elif len(source_ids) > 128:
            # Avoid huge MatchAny payload scans (local O(points*ids) and legacy remote 14k-ID JSON).
            allowed_ids = source_ids if isinstance(source_ids, (set, frozenset)) else set(source_ids)
            query_filter = None
        else:
            query_filter = Filter(must=[FieldCondition(key='source_id', match=MatchAny(any=list(source_ids)))])
        top_k = clamped_int('RAG_VECTOR_TOP_K', 6, 1, 50) if limit is None else max(1, min(50, int(limit)))
        query_options = {'query': vector, 'query_filter': query_filter, 'limit': top_k, 'score_threshold': 0.45}
        if allowed_ids is not None:
            by_source = {}
            hits = []
            for candidate_limit in (max(192, top_k * 16), 1024):
                candidates = self.client.query_points(collection, **{**query_options, 'limit': candidate_limit}).points
                if namespace == 'books':
                    by_source.clear()
                    for point in candidates:
                        sid = (point.payload or {}).get('source_id')
                        if sid in allowed_ids:
                            by_source.setdefault(sid, point)
                            if len(by_source) >= top_k:
                                break
                    hits = list(by_source.values())[:top_k]
                else:
                    hits = [point for point in candidates if (point.payload or {}).get('source_id') in allowed_ids][:top_k]
                if len(hits) >= top_k or len(candidates) < candidate_limit:
                    break
        elif namespace == 'books':
            # A slightly larger chunk pool usually gives top_k distinct sources in one query.
            pool_limit = max(18, top_k * 3)
            candidates = self.client.query_points(collection, **{**query_options, 'limit': pool_limit}).points
            by_source = {}
            for point in candidates:
                by_source.setdefault((point.payload or {}).get('source_id'), point)
            if len(by_source) < top_k and len(candidates) == pool_limit:
                groups = self.client.query_points_groups(collection, group_by='source_id', group_size=1,
                                                         **query_options).groups
                hits = [group.hits[0] for group in groups if group.hits]
            else:
                hits = list(by_source.values())[:top_k]
        else:
            hits = self.client.query_points(collection, **query_options).points
        matches = []
        for hit in hits:
            payload = hit.payload or {}
            source_id = payload.get('source_id')
            if source_id in corpus.by_id and payload.get('row_hash') == corpus.row_hashes[source_id]:
                matches.append({'row': corpus.by_id[source_id], 'text': payload['text'],
                                'score': float(hit.score), 'chunk_id': str(hit.id)})
        return matches

    def search_chunks(self, question, rows, namespace='knowledge', source_ids=None, *, ready_only=False, limit=None, kind=None):
        if len(question.encode('utf-8')) > 384:
            raise ValueError('Embedding query exceeds 384 UTF-8 bytes')
        if namespace == 'knowledge' and not ready_only and os.getenv('QDRANT_URL', '').strip() and not getattr(self.settings, 'testing', False):
            with self.book_lock:
                if monotonic() < self.knowledge_retry_at:
                    raise IndexBusy('Vector index cooling down after previous error')
        collection = self._collection(namespace)
        corpus = rows if isinstance(rows, VectorDocuments) else VectorDocuments(rows)
        # Fast-path under shared _read_access() when the index is already warm and matches
        # the current fingerprint, avoiding exclusive write-lock serialization on FAQ searches.
        if not ready_only:
            with self._read_access():
                if self.closing.is_set():
                    raise IndexBusy('Vector index is shutting down')
                if (
                    self.client is not None
                    and self.model is not None
                    and corpus.fingerprint == self.fingerprints.get(collection)
                ):
                    if not rows or (source_ids is not None and not source_ids):
                        return []
                    try:
                        matches = self._query_collection_chunks(
                            question, corpus, namespace, collection,
                            source_ids=source_ids, kind=kind, limit=limit,
                        )
                        self.error = None
                        self.namespaces.setdefault(namespace, {'sources': len(corpus), 'chunks': 0})['ready'] = True
                        return matches
                    except IndexBusy:
                        raise
                    except Exception as exc:
                        self.error = type(exc).__name__
                        if namespace == 'knowledge' and os.getenv('QDRANT_URL', '').strip() and not getattr(self.settings, 'testing', False):
                            with self.book_lock:
                                self.knowledge_retry_at = monotonic() + 30
                        self.namespaces.setdefault(namespace, {'sources': 0, 'chunks': 0})['ready'] = False
                        raise
        access = self._read_access() if ready_only else self._write_access(blocking=False)
        with access:
            try:
                if self.closing.is_set():
                    raise IndexBusy('Vector index is shutting down')
                if ready_only:
                    if corpus.fingerprint != self.fingerprints.get(collection):
                        self.namespaces.setdefault(namespace, {'sources': 0, 'chunks': 0})['ready'] = False
                        raise IndexBusy('Book metadata changed since indexing')
                else:
                    self.rebuild(corpus, namespace)
                if not rows or (source_ids is not None and not source_ids):
                    return []
                if ready_only:
                    if self.client is None or self.model is None:
                        raise IndexBusy('Vector index is still preparing')
                else:
                    self._init()
                matches = self._query_collection_chunks(
                    question, corpus, namespace, collection,
                    source_ids=source_ids, kind=kind, limit=limit,
                )
                if not ready_only:
                    self.error = None
                    self.namespaces[namespace]['ready'] = True
                return matches
            except IndexBusy:
                raise
            except Exception as exc:
                self.error = type(exc).__name__
                if namespace == 'knowledge' and os.getenv('QDRANT_URL', '').strip() and not getattr(self.settings, 'testing', False):
                    with self.book_lock:
                        self.knowledge_retry_at = monotonic() + 30
                self.namespaces.setdefault(namespace, {'sources': 0, 'chunks': 0})['ready'] = False
                raise

    def search(self, question, rows, namespace='knowledge', source_ids=None, *, ready_only=False, limit=None, kind=None):
        results, seen = [], set()
        for match in self.search_chunks(
            question, rows, namespace, source_ids=source_ids, ready_only=ready_only, limit=limit, kind=kind,
        ):
            row = match['row']
            if row['id'] not in seen:
                results.append((row, match['score']))
                seen.add(row['id'])
        return results

    def close(self):
        with self.book_lock:
            self.closing.set()
        self.book_pool.shutdown(wait=True, cancel_futures=True)
        with self._write_access():
            self._query_vectors.clear()
            self._vector_model = None
            if self.client:
                self.client.close()
                self.client = None

    def status(self):
        namespaces = {name: dict(value) for name, value in self.namespaces.copy().items()}
        with self.book_lock:
            if self.knowledge_job is not None and not self.knowledge_job.done():
                knowledge = namespaces.setdefault('knowledge', {'sources': 0, 'chunks': 0, 'ready': False})
                knowledge['ready'] = False
            if self.book_job is not None:
                books = namespaces.setdefault('books', {'sources': 0, 'chunks': 0, 'ready': False})
                if not self.book_job.done() or self.book_ready_revision != self.book_revision:
                    books['ready'] = False
        local = self.local_export is not None
        quantization = self.local_export.get('quantization', 'fp32') if local else 'base'
        model_file = self.local_export.get('model_file', 'model.onnx') if local else None
        return {
            'configured': os.getenv('ENABLE_VECTORS', 'true').lower() == 'true',
            'storage': 'server' if os.getenv('QDRANT_URL', '').strip() else 'embedded',
            'ready': self.fingerprint is not None and self.error is None and all(value['ready'] for value in namespaces.values()),
            'model': self.model_name,
            'local_export': local,
            'quantization': quantization,
            'model_file': model_file,
            'compact_book_chunks': self._use_compact_books(),
            'error': self.error,
            'aliases': {
                'knowledge': self._alias('knowledge'),
                'books': self._alias('books'),
            },
            'namespaces': namespaces,
        }
