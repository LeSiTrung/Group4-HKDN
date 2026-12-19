"""Prevent direct-SQLite CLI access when shared PostgreSQL HA mode is active."""

import os
from pathlib import Path


def ensure_local_sqlite_safe(db_path: str | Path) -> None:
    """Abort if shared HA mode is enabled or db_path targets a shared projection directory."""
    path = Path(db_path).resolve()
    if os.getenv('UTH_POSTGRES_URL', '').strip() and os.getenv('UTH_DEFENSE_DEMO') != '1':
        raise SystemExit('Direct SQLite access is disabled while UTH_POSTGRES_URL is set.')
    if ((os.getenv('UTH_DATABASE_URL') or '').strip() or (os.getenv('UTH_NODE') or '').strip()) and os.getenv('UTH_DEFENSE_DEMO') != '1':
        raise SystemExit(
            'Refusing direct SQLite access while UTH_DATABASE_URL or UTH_NODE is set '
            '(shared HA mode). Use the shared PostgreSQL workflow or set UTH_DEFENSE_DEMO=1 for demo mode.'
        )
    if path.name == 'projection.sqlite3' or (path.parent / 'projection.sqlite3').exists():
        raise SystemExit(f'Refusing direct SQLite access to shared projection path: {path}')
