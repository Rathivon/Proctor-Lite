import os
import tempfile
import pytest

# Force isolated local SQLite + in-memory cache/storage during pytest collection & execution
# so tests never read or mutate cloud Supabase, Upstash Redis, or Cloudflare R2 resources.
_TEST_TMP_DIR = tempfile.mkdtemp(prefix="proctorlite_pytest_")
_DEFAULT_TEST_DB_URL = f"sqlite:///{os.path.join(_TEST_TMP_DIR, 'pytest_v3.db').replace(chr(92), '/')}"
_DEFAULT_TEST_DB_PATH = os.path.join(_TEST_TMP_DIR, "pytest_legacy.db")

os.environ.setdefault("ENVIRONMENT", "development")
os.environ["DATABASE_URL"] = _DEFAULT_TEST_DB_URL
os.environ["DB_PATH"] = _DEFAULT_TEST_DB_PATH
os.environ["REDIS_URL"] = ""
os.environ["STORAGE_BACKEND"] = "local"
os.environ["EVIDENCE_DIR"] = os.path.join(_TEST_TMP_DIR, "evidence")


def pytest_sessionstart(session):
    """Initialize unified ORM tables and seed enterprise demo data once for all test modules."""
    from backend.app.core.database import init_db_models
    from backend.app.core.seed import seed_enterprise_data
    from backend.app.db import init_db

    init_db_models()
    seed_enterprise_data()
    init_db()


@pytest.fixture(autouse=True)
def _restore_test_env_after_each_test():
    """Prevent individual test files that mutate DB_PATH / DATABASE_URL from leaking into later tests."""
    prev_url = os.environ.get("DATABASE_URL", _DEFAULT_TEST_DB_URL)
    prev_path = os.environ.get("DB_PATH", _DEFAULT_TEST_DB_PATH)
    yield
    os.environ["DATABASE_URL"] = prev_url
    os.environ["DB_PATH"] = prev_path
