"""Run the guest load probes against a disposable, loopback-only catalog."""
import argparse
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import ExitStack
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--postgres', action='store_true', help='Use disposable PostgreSQL via UTH_TEST_PG')
    args = parser.parse_args()
    os.environ.update(
        PYTHON_DOTENV_DISABLED='1', UTH_DATABASE_URL='', UTH_POSTGRES_URL='', UTH_NODE='', ENABLE_VECTORS='false',
        LLM_PROVIDER='none', CRAWL_INTERVAL_HOURS='0', ENABLE_CIRCULATION_OPAC_SYNC='false',
        QDRANT_URL='', UTH_ORIGIN_SECRET='', UTH_DEFENSE_DEMO='0',
    )
    sys.path.insert(0, str(ROOT / 'backend'))
    import uvicorn
    from app.main import create_app
    from app.services.catalog import BookInput, save_book

    with tempfile.TemporaryDirectory() as directory, socket.socket() as sock, ExitStack() as stack:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
        url = f'http://127.0.0.1:{port}'
        os.environ['ALLOWED_ORIGINS'] = url
        dsn = None
        if args.postgres:
            from _postgres_test import postgres_fixture
            dsn = stack.enter_context(postgres_fixture(directory))
        app = create_app(directory, testing=True, postgres_url=dsn)
        server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=port, access_log=False))
        worker = threading.Thread(target=server.run, kwargs={'sockets': [sock]})
        worker.start()
        try:
            deadline = time.monotonic() + 60
            while not server.started:
                if not worker.is_alive() or time.monotonic() > deadline:
                    raise RuntimeError('Test application failed to start')
                time.sleep(0.05)
            with app.state.db() as db:
                for index in range(2500):
                    topic = 'Python' if index % 10 == 1 else 'Logistics'
                    title = f'{topic} Study Handbook {index}' if index else 'A Guide to Advanced Java JAV0081'
                    save_book(db, BookInput(
                        title=title, author='Demo Author', year='2010', kind='books',
                        subjects='Learning', description='Local benchmark', published=True,
                        source_url=f'https://example.org/books/{index}', checked_at='2026-10-28',
                    ))
            return subprocess.call([
                sys.executable, str(ROOT / 'scripts/benchmark_load.py'), '--base-url', url,
                '--concurrency', '10', '50', '--requests', '50', '--output', str(args.output),
            ])
        finally:
            server.should_exit = True
            worker.join()


if __name__ == '__main__':
    raise SystemExit(main())
