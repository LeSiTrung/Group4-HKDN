"""Run the admin browser suite against disposable loopback data only."""
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn


def main():
    for key in list(os.environ):
        if key.startswith(('UTH_', 'QDRANT', 'ZALO', 'SMTP', 'MAIL_', 'LLM_', 'CRAWL_', 'DATABASE_')):
            del os.environ[key]
    with TemporaryDirectory(prefix='uth-admin-') as directory:
        os.environ.update(
            PYTHON_DOTENV_DISABLED='1', DATA_DIR=directory, ENABLE_VECTORS='false',
            LLM_PROVIDER='none', COOKIE_SECURE='false', ENABLE_CIRCULATION='true',
            ALLOWED_ORIGINS='http://127.0.0.1:18137',
        )
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
        from app.api.auth import password_hash
        from app.database.connection import Store
        from app.main import app

        @app.middleware('http')
        async def identify_fixture(request, call_next):
            response = await call_next(request)
            response.headers['X-UTH-Fixture'] = 'admin-workspace'
            return response

        store = Store(Path(directory) / 'library.sqlite3')
        with store.connect() as db:
            for role, name in [('admin', 'Mai Anh'), ('librarian', 'Thủ thư thử nghiệm'), ('reader', 'Bạn đọc mẫu')]:
                db.execute(
                    'INSERT INTO users(email,name,password_hash,role,active) VALUES(?,?,?,?,1)',
                    (role + '@example.org', name, password_hash.hash('LibraryTest!2048'), role),
                )
            titles = ('Quản trị Logistics', 'Cấu trúc dữ liệu', 'Tiếng Anh hàng hải', 'Kế toán vận tải')
            db.executemany(
                'INSERT INTO books(title,author,kind,subjects,source_url,checked_at,published) VALUES(?,?,?,?,?,?,?)',
                [(f'{titles[i % 4]} · Tập {i}', 'Nguyễn Minh', 'books', 'Vận tải',
                  f'https://example.org/book/{i}', '2026-12-01', int(i % 19 != 0)) for i in range(28000)],
            )
        uvicorn.run(app, host='127.0.0.1', port=18137, access_log=False)


if __name__ == '__main__':
    main()
