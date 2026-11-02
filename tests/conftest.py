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
