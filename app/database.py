"""数据库引擎、会话与建表。"""
from sqlalchemy import create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker

from app.config import DATABASE_URL

# SQLite 在 FastAPI 多线程下需要关闭同线程检查
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args, future=True)


@event.listens_for(engine, "connect")
def _set_sqlite_pragma(dbapi_conn, _):  # noqa: D401
    """启用 SQLite 外键约束，使 ondelete=CASCADE 生效。"""
    if DATABASE_URL.startswith("sqlite"):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """按当前模型创建全新数据库表。项目未上线，不维护旧 schema 兼容层。"""
    from app import models  # noqa: F401

    Base.metadata.create_all(bind=engine)
