"""四级防重复：token 限频 + 内容哈希查重 + 异常检测 + 验证码。"""
import hashlib
import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import (
    ANOMALY_HOURS,
    ANOMALY_THRESHOLD,
    DUPLICATE_HASH_DAYS,
    RATE_LIMIT_HOURS,
    RATE_LIMIT_MINUTES,
    RATE_LIMIT_PER_DAY,
    RATE_LIMIT_PER_WINDOW,
)
from app.models.feedback import ContentHash, Feedback
from app.models.user import AnonymousUser
from app.services import captcha as captcha_service


@dataclass
class CheckResult:
    allowed: bool = False
    reason: str = ""
    suspicious: bool = False
    require_captcha: bool = False


def normalize_content(title: str, content: str) -> str:
    """去空白、小写，作为查重规范化的基础。"""
    s = (title or "") + (content or "")
    s = re.sub(r"\s+", "", s)
    return s.strip().lower()


def hash_content(title: str, content: str) -> str:
    return hashlib.sha256(normalize_content(title, content).encode("utf-8")).hexdigest()


def _count_since(db: Session, user: AnonymousUser, *, hours: int | None = None, minutes: int | None = None) -> int:
    cutoff = datetime.utcnow() - (
        timedelta(minutes=minutes) if minutes is not None else timedelta(hours=hours)
    )
    return (
        db.scalar(
            select(func.count(Feedback.id)).where(
                Feedback.anonymous_user_id == user.id,
                Feedback.created_at >= cutoff,
            )
        )
        or 0
    )


def check_duplicate(
    db: Session,
    user: AnonymousUser,
    title: str,
    content: str,
    session,
    captcha_answer,
) -> CheckResult:
    """依次执行四级检查，返回 CheckResult。"""
    # --- 规则4 前置：是否需要验证码（异常频次 或 此前被拒）---
    hourly = _count_since(db, user, hours=ANOMALY_HOURS)
    require_captcha = bool(session.get("captcha_required")) or hourly > ANOMALY_THRESHOLD
    if require_captcha:
        if not captcha_service.verify_captcha(session, captcha_answer):
            captcha_service.generate_captcha(session)  # 刷新题目
            return CheckResult(False, "请先完成下方验证码后再提交", require_captcha=True)

    # --- 规则1：token 限频 ---
    if _count_since(db, user, minutes=RATE_LIMIT_MINUTES) >= RATE_LIMIT_PER_WINDOW:
        session["captcha_required"] = True
        return CheckResult(False, f"提交过于频繁，请 {RATE_LIMIT_MINUTES} 分钟后再试")
    if _count_since(db, user, hours=RATE_LIMIT_HOURS) >= RATE_LIMIT_PER_DAY:
        session["captcha_required"] = True
        return CheckResult(False, "今日提交次数已达上限，请明天再试")

    # --- 规则2：内容哈希查重（30 天窗口）---
    h = hash_content(title, content)
    cutoff = datetime.utcnow() - timedelta(days=DUPLICATE_HASH_DAYS)
    dup = db.scalar(
        select(func.count(ContentHash.id)).where(
            ContentHash.hash == h, ContentHash.created_at >= cutoff
        )
    )
    if dup:
        session["captcha_required"] = True
        return CheckResult(False, "检测到与近 30 天反馈内容重复，请勿重复提交")

    # --- 规则3：异常检测（仅标记，不拦截）---
    return CheckResult(allowed=True, suspicious=hourly > ANOMALY_THRESHOLD, require_captcha=require_captcha)
