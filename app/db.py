from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import DATABASE_URL
from app.models import Base

engine = create_engine(DATABASE_URL, pool_pre_ping=True, future=True)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False, future=True)


def _migrate(engine) -> None:
    """create_all only creates missing tables, not columns/indexes added to
    an already-existing one - patch the `urls` table up by hand, idempotently.
    """
    inspector = inspect(engine)
    if "urls" not in inspector.get_table_names():
        return

    columns = {c["name"] for c in inspector.get_columns("urls")}
    if "parsed_at" not in columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE urls ADD COLUMN parsed_at DATETIME NULL"))

    indexes = {i["name"] for i in inspector.get_indexes("urls")}
    if "ix_urls_parse_queue" not in indexes:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "CREATE INDEX ix_urls_parse_queue "
                    "ON urls (domain_id, status, url_type, parsed_at)"
                )
            )


def init_db() -> None:
    Base.metadata.create_all(engine)
    _migrate(engine)


def get_session() -> Session:
    return SessionLocal()
