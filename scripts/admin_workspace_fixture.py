"""Run the admin browser suite against disposable loopback data only."""
import os
from contextlib import closing
from tempfile import TemporaryDirectory

import uvicorn
from _postgres_test import postgres_fixture


def main():
    server = os.getenv('UTH_TEST_PG', '')
    for key in list(os.environ):
        if key.startswith(('UTH_', 'QDRANT', 'ZALO', 'SMTP', 'MAIL_', 'LLM_', 'CRAWL_', 'DATABASE_')):
            del os.environ[key]
    os.environ['UTH_TEST_PG'] = server
    with TemporaryDirectory(prefix='uth-admin-') as directory, postgres_fixture() as dsn:
        os.environ.update(
            UTH_POSTGRES_URL=dsn,
            PYTHON_DOTENV_DISABLED='1', DATA_DIR=directory, ENABLE_VECTORS='false',
            LLM_PROVIDER='none', COOKIE_SECURE='false', ENABLE_CIRCULATION='true',
            ALLOWED_ORIGINS='http://127.0.0.1:18137',
        )
        from app.api.auth import password_hash
        from app.database.postgres import open_store
        from app.main import app

        @app.middleware('http')
        async def identify_fixture(request, call_next):
            response = await call_next(request)
            response.headers['X-UTH-Fixture'] = 'admin-workspace'
            return response

        with closing(open_store(min_size=1, max_size=1)) as store, store.connect() as db:
            for role, name in [('admin', 'Mai Anh'), ('librarian', 'Thủ thư thử nghiệm'), ('reader', 'Bạn đọc mẫu')]:
                db.execute(
                    'INSERT INTO users(email,name,password_hash,role,active) VALUES(?,?,?,?,TRUE)',
                    (role + '@example.org', name, password_hash.hash('LibraryTest!2048'), role),
                )
            titles = ('Quản trị Logistics', 'Cấu trúc dữ liệu', 'Tiếng Anh hàng hải', 'Kế toán vận tải')
            db.executemany(
                'INSERT INTO books(title,author,kind,subjects,source_url,checked_at,published) VALUES(?,?,?,?,?,?,?)',
                [(f'{titles[i % 4]} · Tập {i}', 'Nguyễn Minh', 'books', 'Vận tải',
                  f'https://example.org/book/{i}', '2026-12-01', i % 19 != 0) for i in range(28000)],
            )
        uvicorn.run(app, host='127.0.0.1', port=18137, access_log=False)


if __name__ == '__main__':
    main()
