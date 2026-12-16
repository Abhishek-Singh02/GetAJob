import logging
import os
import threading
from pathlib import Path

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import declarative_base, sessionmaker

logger = logging.getLogger(__name__)

_REPO_ROOT = Path(__file__).resolve().parents[2]
_DATA_DIR = _REPO_ROOT / "data"
_DATA_DIR.mkdir(parents=True, exist_ok=True)

# Use a specific DB for tests via DATABASE_URL; otherwise a repo-relative path
# so the app and Alembic agree regardless of the working directory.
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{_DATA_DIR / 'jobapply.db'}")

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

@event.listens_for(engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    if "sqlite" in DATABASE_URL:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.close()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


_schema_lock = threading.Lock()
_schema_ready = False


def schema_drift() -> list[str]:
    """Columns the models expect but the database does not have."""
    from backend.app import models  # noqa: F401

    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    missing: list[str] = []
    for table in Base.metadata.sorted_tables:
        if table.name not in tables:
            continue
        existing = {col["name"] for col in inspector.get_columns(table.name)}
        for column in table.columns:
            if column.name not in existing:
                missing.append(f"{table.name}.{column.name}")
    return missing


def ensure_schema() -> bool:
    """
    Add the columns the app expects when the database is missing them.

    A scrape that reads a column the database does not have fails the whole
    run, so a stale database is patched on the spot instead of waiting for
    someone to run the migrations by hand.
    """
    global _schema_ready
    if _schema_ready:
        return True
    with _schema_lock:
        if _schema_ready:
            return True
        try:
            Base.metadata.create_all(bind=engine)
            for name in schema_drift():
                table, column = name.split(".", 1)
                column_type = _column_sql_type(table, column)
                with engine.begin() as conn:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {column_type}"))
                logger.info("Added missing column %s", name)
        except Exception as e:  # noqa: BLE001
            logger.warning("Could not verify the database schema: %s", e)
            return False
        _schema_ready = True
        return True


def _column_sql_type(table: str, column: str) -> str:
    """The SQL type for a missing column, taken from the model."""
    from backend.app import models  # noqa: F401

    for meta_table in Base.metadata.sorted_tables:
        if meta_table.name != table:
            continue
        for meta_column in meta_table.columns:
            if meta_column.name != column:
                continue
            try:
                return meta_column.type.compile(engine.dialect)
            except Exception:  # noqa: BLE001
                return "TEXT"
    return "TEXT"

