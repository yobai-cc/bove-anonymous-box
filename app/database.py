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
    import secrets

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
        if "query_token" not in cols:
            # 新增查询凭证列，并为历史行回填随机 token（使旧数据仍可凭码查询）
            conn.execute(text("ALTER TABLE feedback ADD COLUMN query_token VARCHAR(64)"))
            row_ids = conn.execute(text("SELECT id FROM feedback WHERE query_token IS NULL")).all()
            for (fid,) in row_ids:
                conn.execute(
                    text("UPDATE feedback SET query_token = :t WHERE id = :id"),
                    {"t": secrets.token_hex(16), "id": fid},
                )

    # admin_user：登录限流相关列
    if "admin_user" in insp.get_table_names():
        a_cols = {c["name"] for c in insp.get_columns("admin_user")}
        with engine.begin() as conn:
            if "failed_login_count" not in a_cols:
                conn.execute(text("ALTER TABLE admin_user ADD COLUMN failed_login_count INTEGER DEFAULT 0"))
            if "locked_until" not in a_cols:
                conn.execute(text("ALTER TABLE admin_user ADD COLUMN locked_until DATETIME"))
