"""Running migrations inside the app must not reconfigure the app's logging."""
import logging

from backend.app.config import settings
from backend.app.persistence.migrator import run_p18_migrations


def test_migrations_leave_root_logger_level_and_handlers_alone():
    root = logging.getLogger()
    marker = logging.NullHandler()
    root.addHandler(marker)           # simulates the app having configured logging already
    previous_level = root.level
    root.setLevel(logging.INFO)
    handlers_before = list(root.handlers)
    try:
        run_p18_migrations(settings.DATABASE_URL)

        assert root.level == logging.INFO          # alembic.ini would have set WARN
        assert root.handlers == handlers_before    # alembic.ini would have replaced them
        assert logging.getLogger("backend.app").isEnabledFor(logging.INFO)
    finally:
        root.removeHandler(marker)
        root.setLevel(previous_level)
