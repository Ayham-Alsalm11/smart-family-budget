"""المحرك (engine) ومصنع الجلسات لـ SQLite (§4)."""
from pathlib import Path

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import Base

_SQLITE_PREFIX = "sqlite:///"


def make_engine(url: str) -> Engine:
    """محرك للعنوان `url`. في حالة SQLite ينشئ مجلد الملف، ويسمح بالاستعمال من خيوط (threads) FastAPI، ويفعّل المفاتيح
    الأجنبية في كل اتصال (SQLite يتركها مطفأة).
    """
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
    """جلسات تبقى كائناتها قابلة للقراءة بعد commit (`expire_on_commit=False`)."""
    return sessionmaker(bind=engine, expire_on_commit=False)


def init_db(engine: Engine) -> None:
    """تنشئ الجداول غير الموجودة، ولا تغيّر الموجودة (لا يوجد نظام ترحيل (migrations))."""
    Base.metadata.create_all(engine)
