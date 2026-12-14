"""Small, idempotent schema upgrades for databases created before a column existed.

``SQLModel.metadata.create_all`` creates missing tables but never adds a column to an existing one, so a database that
predates per-user ownership would break the moment a query mentions ``user_id``. Everything here is safe to run on every
start-up: it only adds what is missing, and existing rows become the local owner's ("local").
"""
import logging

from sqlalchemy import inspect, text

logger = logging.getLogger(__name__)

# Tables whose rows belong to one user.
OWNED_TABLES = ("tasks", "agent_memories", "meetings", "reports", "research_runs", "knowledge_items")
OWNER_DEFAULT = "local"


def upgrade_schema(engine) -> list:
    """Add the ownership column to every owned table that lacks it. Returns the tables changed."""
    changed = []
    inspector = inspect(engine)
    existing = set(inspector.get_table_names())
    for table in OWNED_TABLES:
        if table not in existing:
            continue
        if any(col["name"] == "user_id" for col in inspector.get_columns(table)):
            continue
        with engine.begin() as conn:
            conn.execute(text(f"ALTER TABLE {table} ADD COLUMN user_id VARCHAR NOT NULL DEFAULT '{OWNER_DEFAULT}'"))
            conn.execute(text(f"CREATE INDEX IF NOT EXISTS ix_{table}_user_id ON {table} (user_id)"))
        changed.append(table)
        logger.info("Schema upgrade: added %s.user_id (existing rows belong to '%s').", table, OWNER_DEFAULT)
    if "knowledge_items" in existing:
        separate_platform_knowledge(engine)
    return changed


def separate_platform_knowledge(engine) -> int:
    """Background routines used to write their knowledge as "local", which was then shown to every account. They now
    write as the platform owner; move the old ones over once. Everything else "local" stays the local owner's, private."""
    with engine.begin() as conn:
        moved = conn.execute(text("UPDATE knowledge_items SET user_id = 'platform' WHERE user_id = 'local' "
                                  "AND source = 'Background routine (tool-backed)'")).rowcount
    if moved:
        logger.info("Schema upgrade: %s background-routine knowledge items now belong to the platform.", moved)
    return moved or 0
