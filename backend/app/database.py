"""
Database setup.

Default: local SQLite file (backend/backend.db) - zero config.
Set DATABASE_URL to a Postgres connection string to use Postgres instead;
SQLAlchemy handles both. Tables are created on startup; columns added to existing
tables after the first release are applied by `python -m app.migrate` (see app/migrate.py).
"""
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

from app.config import DATABASE_URL

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
