"""Test-suite safety net.

Several backend singletons (e.g. global_trajectory_persistence, the app engine in
backend/app/main.py) read DATABASE_URL once, at import time. If a test run inherits
the developer's .env, those singletons write into the real dev database. Pin the
URL here, before any `backend` import, and refuse to run against the dev database.
"""
import os

_TEST_DB = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql://postgres:postgres@localhost:5432/ai_org_test",
)

if _TEST_DB.rstrip("/").rsplit("/", 1)[-1].split("?")[0] == "ai_org":
    raise RuntimeError(
        "Refusing to run tests against the development database 'ai_org'. "
        "Set TEST_DATABASE_URL to a dedicated database (default: ai_org_test)."
    )

os.environ["DATABASE_URL"] = _TEST_DB

# The developer's .env may turn accounts on (AUTH_MODE=required, OWNER_EMAILS, closed sign-up). Tests must not inherit that:
# they assume the default, local single-user setup, and any test about accounts sets what it needs itself.
os.environ["AUTH_MODE"] = "off"
os.environ["ALLOW_REGISTRATION"] = "true"
os.environ["OWNER_EMAILS"] = ""
# Many tests run the whole pipeline without a reachable model and rely on the client's canned stand-in replies. Allow that here only;
# production says plainly when the model did not answer (tests/test_atlas_honesty.py switches it off to prove it).
os.environ["ALLOW_CANNED_LLM_FALLBACK"] = "true"

# Tools write real files (documents, audio, MIDI, SVG) and read the workspace. Tests must never touch the developer's own
# ./documents and ./workspace folders, so point both at a throw-away directory before any `backend` import.
import atexit
import shutil
import tempfile

_SCRATCH = tempfile.mkdtemp(prefix="veltrix_test_")
os.environ["DOCUMENTS_DIR"] = os.path.join(_SCRATCH, "documents")
os.environ["WORKSPACE_DIR"] = os.path.join(_SCRATCH, "workspace")
atexit.register(shutil.rmtree, _SCRATCH, True)


import pytest  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _test_database_schema():
    """The shared test database may predate a column (create_all never alters tables); bring it up to date once per run."""
    try:
        from sqlmodel import SQLModel
        from backend.app.main import engine
        from backend.app.models.schema_upgrade import upgrade_schema
        assert str(engine.url.database).endswith("_test"), "refusing to touch a non-test database"
        SQLModel.metadata.create_all(engine)
        upgrade_schema(engine)
    except Exception as exc:  # noqa: BLE001 - tests that need no database must still run
        if "refusing" in str(exc):
            raise
    yield
