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
    """创建所有表（导入 models 以注册到 Base.metadata），并补齐新增列以兼容旧库。"""
    from app import models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    _ensure_columns()


def _ensure_columns() -> None:
    """对已存在的旧库做轻量迁移（CREATE 不改既有表结构）。"""
    from sqlalchemy import inspect, text

    insp = inspect(engine)
    if "feedback" not in insp.get_table_names():
        return
    cols = {c["name"] for c in insp.get_columns("feedback")}
    with engine.begin() as conn:
        if "featured" not in cols:
            conn.execute(text("ALTER TABLE feedback ADD COLUMN featured BOOLEAN DEFAULT 0"))
        if "featured_at" not in cols:
            conn.execute(text("ALTER TABLE feedback ADD COLUMN featured_at DATETIME"))
