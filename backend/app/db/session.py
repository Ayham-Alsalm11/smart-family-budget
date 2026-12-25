"""Engine and session factory for SQLite (§4)."""
from pathlib import Path

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import Base

_SQLITE_PREFIX = "sqlite:///"


def make_engine(url: str) -> Engine:
    """An engine for `url`. For SQLite it creates the file's folder, allows use from FastAPI's threads, and turns on
    foreign keys on every connection (SQLite leaves them off)."""
    if not url.startswith(_SQLITE_PREFIX):
        return create_engine(url)

    path = url.removeprefix(_SQLITE_PREFIX)
    if path and path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(url, connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _enable_foreign_keys(dbapi_connection, _record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Sessions whose objects stay readable after a commit (`expire_on_commit=False`)."""
    return sessionmaker(bind=engine, expire_on_commit=False)


def init_db(engine: Engine) -> None:
    """Creates the tables that do not exist yet; existing ones are not changed (there are no migrations)."""
    Base.metadata.create_all(engine)
