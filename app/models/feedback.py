"""反馈主表、内容哈希、AI 预留表。"""
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class Feedback(Base):
    __tablename__ = "feedback"

    id: Mapped[int] = mapped_column(primary_key=True)
    feedback_no: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    # 查询凭证：128-bit 随机 token，仅提交者持有；feedback_no 仅用于展示，不再用于查询
    query_token: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    anonymous_user_id: Mapped[int] = mapped_column(ForeignKey("anonymous_user.id"))
    category: Mapped[str] = mapped_column(String(32))
    title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    content: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    need_reply: Mapped[bool] = mapped_column(Boolean, default=False)
    reply: Mapped[str | None] = mapped_column(Text, nullable=True)
    suspicious: Mapped[bool] = mapped_column(Boolean, default=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    featured: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    featured_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ContentHash(Base):
    """用于内容查重，仅存哈希，不含原文。"""
    __tablename__ = "content_hash"

    id: Mapped[int] = mapped_column(primary_key=True)
    hash: Mapped[str] = mapped_column(String(64), index=True)
    feedback_id: Mapped[int] = mapped_column(
        ForeignKey("feedback.id", ondelete="CASCADE"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class FeedbackAI(Base):
    """AI 扩展预留表（本期建表，不写端点）。"""
    __tablename__ = "feedback_ai"

    id: Mapped[int] = mapped_column(primary_key=True)
    feedback_id: Mapped[int] = mapped_column(
        ForeignKey("feedback.id", ondelete="CASCADE"), unique=True
    )
    ai_category: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ai_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_sentiment: Mapped[str | None] = mapped_column(String(32), nullable=True)
    ai_priority: Mapped[str | None] = mapped_column(String(16), nullable=True)
    embedding: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class FeedbackSeq(Base):
    """每日反馈序号计数表。取号用原子 upsert，不受删除影响。"""
    __tablename__ = "feedback_seq"

    date: Mapped[str] = mapped_column(String(8), primary_key=True)
    next_val: Mapped[int] = mapped_column(Integer, default=1)
