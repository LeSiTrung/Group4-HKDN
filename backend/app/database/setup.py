"""Creates the uth_library schema in an empty database or brings an older one up to date."""

from contextlib import contextmanager
from pathlib import Path

import psycopg
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

from .dsn import validate


@contextmanager
def migrations(dsn, *, dry_run=False):
    """An Alembic configuration on one transaction: the whole upgrade is applied, or nothing is."""
    engine = create_engine(
        "postgresql+psycopg://",
        poolclass=NullPool,
        creator=lambda: psycopg.connect(validate(dsn), connect_timeout=8),
    )
    with engine.begin() as connection:
        connection.exec_driver_sql("SELECT pg_advisory_xact_lock(417207)")
        connection.exec_driver_sql("CREATE SCHEMA IF NOT EXISTS uth_library")
        connection.exec_driver_sql("REVOKE ALL ON SCHEMA uth_library FROM PUBLIC")
        connection.exec_driver_sql("SET LOCAL search_path TO uth_library, pg_temp")
        connection.exec_driver_sql("SET LOCAL TIME ZONE 'UTC'")
        config = Config()
        config.set_main_option("script_location", str(Path(__file__).with_name("migrations")))
        config.attributes["connection"] = connection
        yield config, connection.connection.driver_connection
        if dry_run:
            connection.rollback()


def upgrade(dsn, revision="head", *, dry_run=False):
    with migrations(dsn, dry_run=dry_run) as (config, _):
        command.upgrade(config, revision)
