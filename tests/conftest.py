import os
import pytest

os.environ["APP_ENV"] = "test"
# Never let the test suite reach a real database. Environment variables take precedence over .env,
# so without this the tests that import server.app connected with the developer's DATABASE_URL
# (the production Neon database) whenever a .env file was present (audit 2026-12-02, finding TQ-01).
_TEST_DB_URL = os.environ.get("DOCSAGE_TEST_DATABASE_URL", "sqlite:///./.pytest_docsage.db")
for _var in ("DATABASE_URL", "DATABASE_URL_UNPOOLED"):
    os.environ[_var] = _TEST_DB_URL
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.testclient import TestClient

from backend.app import create_app
from backend.core.config import get_settings
from backend.core.db import get_db
from backend.models import Base
from backend.services.storage_service import _MOCK_STORAGE


@pytest.fixture(scope="function")
def test_db():
    """Provides a shared in-memory SQLite database with StaticPool for the test."""
    _MOCK_STORAGE.clear()
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture(scope="function")
def client(test_db):
    """Provides a TestClient with dependency override to the test_db."""
    _MOCK_STORAGE.clear()
    app = create_app(strict_env_validation=False)

    def override_get_db():
        try:
            yield test_db
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    test_client = TestClient(app, base_url="http://testserver")
    yield test_client
    app.dependency_overrides.clear()
