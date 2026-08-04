"""匿名用户表：只保存 token 的 SHA256，绝不存原 token / IP / UA / 账号。"""
from datetime import datetime

from sqlalchemy import DateTime, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class AnonymousUser(Base):
    __tablename__ = "anonymous_user"

    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    last_submit_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    submit_count: Mapped[int] = mapped_column(Integer, default=0)
