"""
database.py — SQLAlchemy engine + session factory for SQLite.

SQLite is ideal for Raspberry Pi: zero config, single file, excellent
read-heavy performance, and trivially backed-up.
"""

import os
from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import get_settings

settings = get_settings()

# Ensure the data directory exists before SQLite tries to create the file
os.makedirs("data", exist_ok=True)

engine = create_engine(
    settings.DATABASE_URL,
    connect_args={"check_same_thread": False},  # Required for SQLite + FastAPI threads
    echo=settings.DEBUG,
)


# Enable WAL mode for better concurrent read performance on Pi
@event.listens_for(engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA synchronous=NORMAL")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    """Declarative base class for all ORM models."""
    pass


def get_db():
    """
    FastAPI dependency that yields a DB session and ensures it is
    closed even if an exception occurs during request handling.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
