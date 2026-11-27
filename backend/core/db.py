import logging
import time
from typing import Callable, Generator, Optional
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session as DBSession, sessionmaker
from backend.core.config import get_settings

logger = logging.getLogger("mondroid.db")


def normalize_db_url(url: str) -> str:
    """Ensures PostgreSQL URLs use modern SQLAlchemy + psycopg driver syntax."""
    if not url:
        return url
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://"):]
    elif url.startswith("postgresql://") and not url.startswith("postgresql+"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def create_db_engine(url: Optional[str] = None, unpooled: bool = False) -> Engine:
    """
    Creates a SQLAlchemy engine.
    If unpooled=True, uses DATABASE_URL_UNPOOLED for migrations.
    Otherwise uses DATABASE_URL (-pooler host) for runtime queries.
    """
    settings = get_settings()
    
    if not url:
        if unpooled:
            url = settings.DATABASE_URL_UNPOOLED or settings.DATABASE_URL
        else:
            url = settings.DATABASE_URL

    if not url or not url.strip():
        # If in test mode with no explicit DB, allow in-memory sqlite
        if settings.APP_ENV == "test":
            url = "sqlite:///:memory:"
        elif settings.APP_ENV != "production":
            url = "sqlite:///./mondroid_local.db"
            logger.info("DATABASE_URL not set. Defaulting to local SQLite database: %s", url)
        else:
            raise ValueError("DATABASE_URL is not configured.")

    norm_url = normalize_db_url(url)
    connect_args = {}

    if "sqlite" in norm_url:
        connect_args["check_same_thread"] = False
    elif "postgresql" in norm_url:
        connect_args["connect_timeout"] = settings.DB_CONNECT_TIMEOUT_SECONDS

    engine = create_engine(
        norm_url,
        pool_pre_ping=True,
        pool_recycle=300,
        connect_args=connect_args,
    )
    return engine


_RUNTIME_ENGINE: Optional[Engine] = None
_SESSION_FACTORY: Optional[sessionmaker] = None


def get_runtime_engine() -> Engine:
    global _RUNTIME_ENGINE
    if _RUNTIME_ENGINE is None:
        _RUNTIME_ENGINE = create_db_engine(unpooled=False)
    return _RUNTIME_ENGINE


def get_session_factory() -> sessionmaker:
    global _SESSION_FACTORY
    if _SESSION_FACTORY is None:
        engine = get_runtime_engine()
        _SESSION_FACTORY = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    return _SESSION_FACTORY


def execute_with_cold_start_retry(fn: Callable, max_retries: int = 3, initial_delay: float = 1.0):
    """
    Executes a database callback with exponential backoff retry.
    Mitigates Neon 'scale-to-zero' cold starts where the initial connection takes ~1-3s.
    """
    delay = initial_delay
    last_exception = None

    for attempt in range(1, max_retries + 1):
        try:
            return fn()
        except OperationalError as exc:
            last_exception = exc
            err_msg = str(exc).lower()
            # Check for typical cold-start / connection drop indicators
            if attempt < max_retries and any(t in err_msg for t in ("timeout", "connection refused", "closed", "terminat", "could not connect")):
                logger.warning(
                    f"Neon cold-start connection delay detected on attempt {attempt}/{max_retries}. "
                    f"Retrying in {delay:.1f}s..."
                )
                time.sleep(delay)
                delay *= 2.0
            else:
                raise
        except Exception:
            raise

    raise last_exception


def check_database_connection(engine: Optional[Engine] = None) -> bool:
    """Executes 'SELECT 1' via the pooled connection with cold-start retry."""
    eng = engine or get_runtime_engine()

    def _query():
        with eng.connect() as conn:
            result = conn.execute(text("SELECT 1"))
            return result.scalar() == 1

    settings = get_settings()
    return execute_with_cold_start_retry(
        _query,
        max_retries=settings.DB_MAX_RETRIES,
        initial_delay=settings.DB_INITIAL_RETRY_DELAY_SECONDS
    )


def get_db() -> Generator[DBSession, None, None]:
    """FastAPI dependency yielding database session."""
    factory = get_session_factory()
    db = factory()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
