from typing import Generator, Optional

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings


def build_engine(
    database_url: Optional[str] = None,
    *,
    echo: Optional[bool] = None,
) -> Engine:
    """Create a SQLAlchemy engine configured for PostgreSQL or isolated SQLite test databases."""
    settings: Settings = get_settings()
    url = database_url or settings.DATABASE_URL
    use_echo = settings.SQLALCHEMY_ECHO if echo is None else echo

    connect_args = {}
    engine_kwargs = {
        "echo": use_echo,
        "future": True,
        "pool_pre_ping": True,
    }
    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
    else:
        # Keep connection pools lean for constrained local environments
        engine_kwargs["pool_size"] = 5
        engine_kwargs["max_overflow"] = 5

    engine = create_engine(url, connect_args=connect_args, **engine_kwargs)

    if url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _enable_sqlite_foreign_keys(dbapi_conn, _connection_record):
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create a configured sessionmaker bound to the supplied engine."""
    return sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db(session_factory: Optional[sessionmaker[Session]] = None) -> Generator[Session, None, None]:
    """Yield a database session with guaranteed rollback on error and cleanup on exit."""
    factory = session_factory or create_session_factory(build_engine())
    db = factory()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
