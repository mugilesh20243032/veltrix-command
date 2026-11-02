"""
VELTRIX P1.8 — Migration Runner
Programmatic execution of Alembic migrations for P1.8 isolated persistence tables.
"""

import os
from typing import Optional
from loguru import logger
from sqlalchemy import Engine

from backend.app.config import settings
from backend.app.models.entities_p18 import p18_metadata


def get_alembic_config(database_url: Optional[str] = None):
    """Create Alembic Config pointing to backend/alembic.ini."""
    from alembic.config import Config
    # Locate alembic.ini
    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    ini_path = os.path.join(base_dir, "alembic.ini")
    
    if not os.path.exists(ini_path):
        raise FileNotFoundError(f"Alembic configuration not found at {ini_path}")
        
    cfg = Config(ini_path)
    
    effective_url = database_url or settings.DATABASE_URL
    if effective_url.startswith("postgres://"):
        effective_url = effective_url.replace("postgres://", "postgresql://", 1)
        
    cfg.set_main_option("sqlalchemy.url", effective_url)
    return cfg


def run_p18_migrations(database_url: Optional[str] = None, engine: Optional[Engine] = None) -> None:
    """
    Execute P1.8 migrations up to 'head'.
    Uses Alembic for PostgreSQL / standard connections.
    For in-memory SQLite test engines or environments without Alembic,
    creates p18_metadata tables directly.
    """
    effective_url = database_url or (str(engine.url) if engine else settings.DATABASE_URL)
    
    # If using in-memory or SQLite custom engine in tests
    if engine is not None and "sqlite" in str(engine.url):
        logger.info(f"Applying isolated P1.8 schema directly to SQLite test engine: {engine.url}")
        p18_metadata.create_all(engine)
        return

    try:
        from alembic import command
        logger.info(f"Running P1.8 Alembic migrations against {effective_url.split('@')[-1] if '@' in effective_url else effective_url}")
        cfg = get_alembic_config(effective_url)
        command.upgrade(cfg, "head")
        logger.info("P1.8 Alembic migrations completed successfully.")
    except ImportError:
        logger.warning("Alembic is not installed in this environment; creating P1.8 metadata directly via SQLAlchemy.")
        from sqlalchemy import create_engine
        eng = engine or create_engine(effective_url)
        p18_metadata.create_all(eng)
        logger.info("P1.8 SQLAlchemy metadata created successfully.")
    except Exception as e:
        logger.error(f"P1.8 migration execution failed: {e}")
        raise
