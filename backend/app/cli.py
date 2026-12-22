"""Operator commands. Run from backend: python -m app.cli --help."""
import argparse
import getpass
import json
import os
import sqlite3
from contextlib import closing, suppress
from pathlib import Path

from pydantic import ValidationError

from .api.auth import Registration, password_hash
from .config import ROOT, Settings
from .database.connection import Store
from .services import llm_service
from .services.knowledge import KnowledgeInput, insert_knowledge, published_rows, seed
from .services.rag_service import VectorDocuments, VectorIndex


def _is_shared_mode(data_dir: Path) -> bool:
    env_shared = (
        os.getenv('UTH_DEFENSE_DEMO') != '1'
        and bool(os.getenv('UTH_DATABASE_URL', '').strip() or (os.getenv('UTH_NODE', '').strip() and not _postgres_url()))
    )
    return env_shared or (data_dir / 'projection.sqlite3').exists()


def _sqlite_ro_uri(path: Path) -> str:
    return f'{path.resolve().as_uri()}?mode=ro'


def _published_book_documents(store: Store):
    from .services.catalog import book_documents, book_metadata_by_id, item
    with store.connect() as db:
        rows = [item(row) for row in db.execute('SELECT * FROM books_discovery WHERE published=TRUE ORDER BY id')]
    return VectorDocuments(book_documents(rows), metadata_by_id=book_metadata_by_id(rows))


def _inspect_local_vectors(vectors_dir: Path, active_collections: set[str]) -> dict:
    collections = {}
    meta_path = vectors_dir / 'meta.json'
    if not meta_path.is_file():
        return {'mode': 'local', 'collections': collections, 'error': None}
    try:
        meta = json.loads(meta_path.read_text(encoding='utf-8'))
        raw_cols = meta.get('collections') if isinstance(meta, dict) else {}
        if not isinstance(raw_cols, dict):
            raw_cols = {}
    except (OSError, ValueError, TypeError) as exc:
        return {'mode': 'local', 'collections': collections, 'error': type(exc).__name__}
    collections_root = (vectors_dir / 'collection').resolve()
    for name in sorted(raw_cols):
        if not isinstance(name, str) or not name:
            continue
        points = 0
        entry_error = None
        col_dir = (collections_root / name).resolve()
        if col_dir.parent == collections_root:
            storage = col_dir / 'storage.sqlite'
            if storage.is_file():
                try:
                    with closing(sqlite3.connect(_sqlite_ro_uri(storage), uri=True, timeout=2)) as db:
                        points = int(db.execute('SELECT count(*) FROM points').fetchone()[0])
                except sqlite3.Error as exc:
                    points = None
                    entry_error = type(exc).__name__
        entry = {'points': points, 'active': name in active_collections}
        if entry_error:
            entry['error'] = entry_error
        collections[name] = entry
    return {'mode': 'local', 'collections': collections, 'error': None}


def _inspect_remote_vectors(url: str, active_collections: set[str]) -> dict:
    collections = {}
    client = None
    try:
        from qdrant_client import QdrantClient
        client = QdrantClient(url=url, api_key=os.getenv('QDRANT_API_KEY') or None, timeout=3)
        for name in sorted(col.name for col in client.get_collections().collections):
            info = client.get_collection(name)
            collections[name] = {'points': getattr(info, 'points_count', None), 'active': name in active_collections}
        return {'mode': 'remote', 'collections': collections, 'error': None}
    except Exception as exc:  # noqa: BLE001 - report remote vector inspection error in status JSON
        return {'mode': 'remote', 'collections': collections, 'error': type(exc).__name__}
    finally:
        if client is not None:
            with suppress(Exception):
                client.close()


def _inspect_database(db_path: Path) -> dict:
    tables = ('books', 'book_marc', 'books_fts', 'knowledge')
    if not db_path.is_file():
        return {
            'exists': False,
            'user_version': None,
            'counts': {name: 0 for name in tables},
            'vector_sync': {},
            'error': None,
        }
    counts = {}
    vector_sync = {}
    try:
        with closing(sqlite3.connect(_sqlite_ro_uri(db_path), uri=True, timeout=5)) as db:
            user_version = int(db.execute('PRAGMA user_version').fetchone()[0])
            for name in tables:
                try:
                    counts[name] = int(db.execute(f'SELECT count(*) FROM {name}').fetchone()[0])
                except sqlite3.Error:
                    counts[name] = None
            try:
                for key, raw in db.execute("SELECT key, value FROM meta WHERE key LIKE 'vector_sync:%' ORDER BY key"):
                    col_name = key.removeprefix('vector_sync:')
                    try:
                        parsed = json.loads(raw)
                        if isinstance(parsed, dict):
                            vector_sync[col_name] = {
                                'item_count': parsed.get('item_count'),
                                'chunk_count': parsed.get('chunk_count'),
                                'catalog_revision': parsed.get('catalog_revision'),
                            }
                    except ValueError:
                        pass
            except sqlite3.Error:
                pass
        return {
            'exists': True,
            'user_version': user_version,
            'counts': counts,
            'vector_sync': vector_sync,
            'error': None,
        }
    except sqlite3.Error as exc:
        return {
            'exists': True,
            'user_version': None,
            'counts': {name: None for name in tables},
            'vector_sync': vector_sync,
            'error': type(exc).__name__,
        }


def _model_status(settings: Settings) -> dict:
    active_collections = {}
    index = None
    try:
        index = VectorIndex(settings)
        status = index.status()
        active_collections = {
            'knowledge': index._collection('knowledge'),
            'books': index._collection('books'),
        }
        embedding = {
            'configured': status['configured'],
            'model': status['model'],
            'local_export': status['local_export'],
            'quantization': status['quantization'],
            'model_file': status['model_file'],
            'compact_book_chunks': status['compact_book_chunks'],
            'active_collections': active_collections,
            'error': None,
        }
    except Exception as exc:  # noqa: BLE001 - surface vector index init error in CLI status output
        embedding = {
            'configured': os.getenv('ENABLE_VECTORS', 'true').lower() == 'true',
            'model': os.getenv('EMBEDDING_MODEL', 'sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2'),
            'local_export': bool(os.getenv('EMBEDDING_EXPORT', '').strip()),
            'quantization': None,
            'model_file': None,
            'compact_book_chunks': os.getenv('COMPACT_BOOK_CHUNKS', 'false').strip().lower() == 'true',
            'active_collections': active_collections,
            'error': type(exc).__name__,
        }
    finally:
        if index is not None:
            index.close()
    active_set = set(active_collections.values())
    qdrant_url = os.getenv('QDRANT_URL', '').strip()
    vectors = (_inspect_remote_vectors(qdrant_url, active_set) if qdrant_url
               else _inspect_local_vectors(settings.data_dir / 'vectors', active_set))
    if _postgres_url():
        from .database.postgres import PostgresStore
        with closing(PostgresStore(_postgres_url())) as store, store.connect(read_only=True) as db:
            vector_sync = {}
            for row in db.execute(
                'SELECT collection, item_count, chunk_count, synced_revision FROM vector_sync_state ORDER BY namespace'
            ):
                vector_sync[row['collection']] = {
                    'item_count': int(row['item_count']),
                    'chunk_count': int(row['chunk_count']),
                    'catalog_revision': int(row['synced_revision']),
                }
            database = {
                'exists': True, 'engine': 'postgresql',
                'user_version': db.execute('SELECT version_num FROM alembic_version').fetchone()[0],
                'counts': {name: db.execute(f'SELECT count(*) FROM {name}').fetchone()[0]
                           for name in ('books', 'book_marc', 'knowledge')},
                'vector_sync': vector_sync, 'error': None,
            }
    else:
        db_name = 'projection.sqlite3' if _is_shared_mode(settings.data_dir) else 'library.sqlite3'
        database = _inspect_database(settings.data_dir / db_name)
    llm = llm_service.check_model()
    return {
        'embedding': embedding,
        'vectors': vectors,
        'database': database,
        'llm': llm,
    }


def _postgres_url():
    if os.getenv('UTH_DEFENSE_DEMO') != '1':
        return os.getenv('UTH_POSTGRES_URL')


def main():
    parser=argparse.ArgumentParser(description='Library assistant operator tools')
    sub=parser.add_subparsers(dest='command',required=True)
    admin=sub.add_parser('create-admin')
    admin.add_argument('--email',required=True)
    admin.add_argument('--name',default='Quản trị viên')
    admin.add_argument('--role',choices=('admin','librarian'),default='admin')
    indexing=sub.add_parser('index')
    indexing.add_argument('--namespace',choices=('knowledge','books','all'),default='knowledge')
    indexing.add_argument('--prune-legacy',action='store_true')
    sub.add_parser('ai-check')
    sub.add_parser('ai-warmup')
    sub.add_parser('model-status')
    knowledge=sub.add_parser('import-knowledge')
    knowledge.add_argument('file',type=Path)
    backup=sub.add_parser('backup')
    backup.add_argument('directory',type=Path)
    args=parser.parse_args()
    if args.command=='ai-check':
        result=llm_service.check_model()
        print(json.dumps(result,ensure_ascii=False))
        raise SystemExit(0 if result['ready'] else 1)
    if args.command=='ai-warmup':
        result=llm_service.warm_model(Settings.load())
        print(json.dumps(result,ensure_ascii=False))
        raise SystemExit(0 if result['warmed'] else 1)
    if args.command=='model-status':
        settings=Settings.load()
        print(json.dumps(_model_status(settings),ensure_ascii=False))
        return
    entries = ()
    if args.command=='import-knowledge':
        try:
            raw=json.loads(args.file.read_text(encoding='utf-8'))
            if not isinstance(raw,list):
                raise TypeError
            entries=[KnowledgeInput.model_validate(row) for row in raw]
        except (OSError,ValueError,TypeError,RecursionError):
            parser.error('Knowledge pack must be a JSON list of valid, dated KnowledgeInput records; nothing was imported.')
    settings=Settings.load()
    if _is_shared_mode(settings.data_dir):
        parser.error('Direct CLI access to library.sqlite3 is disabled in shared mode; use scripts/ha.py instead.')
    if _postgres_url():
        if args.command == 'backup':
            parser.error('Use pg_dump for the PostgreSQL database.')
        from .database.postgres import PostgresStore
        with closing(PostgresStore(_postgres_url())) as store:
            return _run_database_command(parser, args, settings, store, entries)
    store=Store(settings.data_dir/'library.sqlite3')
    seed(store.connect,ROOT.parent/'data/faq/library.json')
    return _run_database_command(parser, args, settings, store, entries)


def _run_database_command(parser, args, settings, store, entries):
    if args.command=='create-admin':
        password=getpass.getpass(f'New {args.role} password (12+ characters): ')
        if password!=getpass.getpass('Confirm password: '):
            parser.error('Passwords do not match.')
        try:
            account=Registration(email=args.email,name=args.name,password=password)
        except ValidationError:
            parser.error('Invalid account details. Provide a valid email, non-empty name, and a password between 12 and 128 characters.')
        with store.connect() as db:
            if db.execute('SELECT 1 FROM users WHERE email=?',(account.email,)).fetchone():
                parser.error('Account already exists; no role or password was changed.')
            db.execute('INSERT INTO users(email,name,password_hash,role) VALUES (?,?,?,?)',(account.email,account.name,password_hash.hash(password),args.role))
        print(f'Account ({args.role}) created. No library credentials were configured.')
    elif args.command=='import-knowledge':
        imported=0
        with store.connect() as db:
            for entry in entries:
                if db.execute('SELECT 1 FROM knowledge WHERE question=? AND source_url=?',(entry.question,entry.source_url)).fetchone():
                    continue
                insert_knowledge(db,entry)
                imported+=1
            db.execute("INSERT INTO audit(action,target) VALUES ('knowledge.import',?)",(str(imported),))
        print(json.dumps({'imported':imported,'skipped':len(entries)-imported}))
    elif args.command=='index':
        index=VectorIndex(settings)
        if getattr(store, 'postgres', False):
            index.shared = True
            index.store = store
        try:
            if args.namespace=='all':
                knowledge_count=index.rebuild(published_rows(store.connect),namespace='knowledge')
                books_count=index.rebuild(_published_book_documents(store),namespace='books')
                output={'indexed':knowledge_count+books_count,
                        'indexed_by_namespace':{'knowledge':knowledge_count,'books':books_count},
                        'model':index.model_name,**index.status()}
            elif args.namespace=='books':
                count=index.rebuild(_published_book_documents(store),namespace='books')
                output={'indexed':count,'model':index.model_name,**index.status()}
            else:
                count=index.rebuild(published_rows(store.connect),namespace='knowledge')
                output={'indexed':count,'model':index.model_name,**index.status()}
            if args.prune_legacy:
                output['pruned']=index.prune_legacy_collections()
            print(json.dumps(output,ensure_ascii=False))
        finally:
            index.close()
    else:
        args.directory.mkdir(parents=True,exist_ok=True)
        target=args.directory/'library.sqlite3'
        if target.exists():
            parser.error('Backup already exists; choose a new directory.')
        with store.connect() as source, closing(sqlite3.connect(target)) as destination:
            source.backup(destination)
            destination.execute('PRAGMA journal_mode=DELETE')
            destination.execute('DELETE FROM sessions')
            destination.execute('DELETE FROM channel_tokens')
            destination.execute('UPDATE study_mail SET challenge=NULL, issued=0, attempts=0')
            destination.execute('DELETE FROM password_resets')
            destination.commit()
            destination.execute('VACUUM')
        if os.name=='posix':
            with suppress(OSError):
                os.chmod(target,0o600)
        print('SQLite backup created. Protect it as private data. Rebuild vector index after restore.')


if __name__=='__main__':
    main()
