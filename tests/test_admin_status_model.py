"""Tests for Wave 2 /api/admin/status observability fields (search index, schema version, vector metadata)."""

from app.main import create_app
from fastapi.testclient import TestClient

PASSWORD = 'Admin-status-model-pw-123'


def _make_admin_client(client):
    res = client.post('/api/auth/register', json={'name': 'Admin', 'email': 'admin-status@ut.edu.vn', 'password': PASSWORD})
    assert res.status_code == 201
    with client.app.state.db() as db:
        db.execute("UPDATE users SET role='admin'")


def test_admin_status_reports_search_index_schema_version_and_vector_metadata(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    app = create_app(tmp_path, testing=True)
    with TestClient(app, headers={'X-Requested-With': 'LibraryAssistant'}) as client:
        _make_admin_client(client)
        with app.state.db() as db:
            db.execute(
                "INSERT INTO books(title,author,year,kind,subjects,description,source_url,checked_at,published) VALUES (?,?,?,?,?,?,?,?,TRUE)",
                (
                    'Hệ thống cơ sở dữ liệu phân tán',
                    'Nguyễn Văn Minh',
                    '2025',
                    'books',
                    'Cơ sở dữ liệu',
                    'Giáo trình hệ cơ sở dữ liệu.',
                    'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=99101',
                    '2026-11-20',
                ),
            )
            expected_books = db.execute('SELECT count(*) FROM books').fetchone()[0]

        custom_vector_status = {
            'configured': True,
            'ready': True,
            'model': 'local/uth-minilm-2026-11-26',
            'quantization': 'int8',
            'compact_book_chunks': True,
            'model_file': 'model_quantized.onnx',
            'local_export': True,
            'error': None,
            'namespaces': {
                'knowledge': {'sources': 34, 'chunks': 68, 'ready': True},
                'books': {'sources': expected_books, 'chunks': expected_books, 'ready': True},
            },
        }
        monkeypatch.setattr(app.state.vectors, 'status', lambda: dict(custom_vector_status))

        res = client.get('/api/admin/status')
        assert res.status_code == 200
        payload = res.json()

        for key in ('counts', 'drafts', 'vectors', 'llm', 'library', 'channels', 'audit', 'runtime'):
            assert key in payload
        assert payload['counts']['books'] == expected_books

        runtime = payload['runtime']
        assert runtime['resources']['cpus'] >= 1
        assert runtime['resources']['disk_total'] >= runtime['resources']['disk_free'] > 0
        database = payload['database']
        assert database['engine'] == 'postgresql' and database['indexed_books'] == expected_books
        assert database['schema_version'] == '0010_fee_payments'
        assert database['outbox']['pending'] >= 1 and database['outbox']['failed'] == 0

        # Verify all Wave 2 vector metadata fields pass through untouched.
        assert payload['vectors'] == custom_vector_status

        # Verify project monitoring overview aggregates.
        overview = payload['overview']
        assert overview['catalog']['total'] == expected_books
        assert overview['catalog']['published'] >= 1
        assert overview['catalog']['print_books'] >= 1
        assert overview['knowledge']['total'] == payload['counts']['knowledge']
        assert overview['operations']['users_total'] == 1
        assert overview['operations']['admins_count'] == 1
        assert 'assistant_messages' in overview['chatbot']
        assert 'by_mode' in overview['chatbot']
        assert 'by_status' in overview['chatbot']

