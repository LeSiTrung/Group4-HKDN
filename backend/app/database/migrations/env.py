"""Run migrations on the caller's transaction, including the initial import."""

from alembic import context

connection = context.config.attributes["connection"]
context.configure(connection=connection, version_table_schema="uth_library")
with context.begin_transaction():
    context.run_migrations()
