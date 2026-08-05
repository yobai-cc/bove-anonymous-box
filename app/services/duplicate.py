"""防刷屏：流量高峰验证码 + token 限频 + 内容哈希查重 + 异常检测。

全局流量只提升验证强度，不硬性封禁全站，避免共享配额被用于拒绝服务。
"""
import hashlib
import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import (
    ANOMALY_MINUTES,
    ANOMALY_THRESHOLD,
    DUPLICATE_HASH_DAYS,
    GLOBAL_CAPTCHA_PER_HOUR,
    GLOBAL_CAPTCHA_PER_MIN,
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
    s = (title or "") + (content or "")
    s = re.sub(r"\s+", "", s)
    return s.strip().lower()


def hash_content(title: str, content: str) -> str:
    return hashlib.sha256(normalize_content(title, content).encode("utf-8")).hexdigest()


def _user_count_since(db: Session, user: AnonymousUser, *, hours: int | None = None, minutes: int | None = None) -> int:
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


def _global_count_since(db: Session, *, minutes: int | None = None, hours: int | None = None) -> int:
    cutoff = datetime.utcnow() - (
        timedelta(minutes=minutes) if minutes is not None else timedelta(hours=hours)
    )
    return db.scalar(select(func.count(Feedback.id)).where(Feedback.created_at >= cutoff)) or 0


def check_duplicate(
    db: Session,
    user: AnonymousUser,
    title: str,
    content: str,
    session,
    captcha_answer,
) -> CheckResult:
    """依次执行各级检查，返回 CheckResult。"""

    # --- 规则0：全局流量升高时要求验证码，但不耗尽共享配额封禁全站。---
    global_pressure = (
        _global_count_since(db, minutes=1) >= GLOBAL_CAPTCHA_PER_MIN
        or _global_count_since(db, hours=1) >= GLOBAL_CAPTCHA_PER_HOUR
    )

    # 短窗口突发计数（用于异常判定；在冷却与日上限内可达）
    burst = _user_count_since(db, user, minutes=ANOMALY_MINUTES)

    # --- 规则4 前置：是否需要验证码（异常频次 或 此前被拒）---
    require_captcha = (
        bool(session.get("captcha_required"))
        or burst >= ANOMALY_THRESHOLD
        or global_pressure
    )
    if require_captcha:
        if not captcha_service.verify_captcha(session, captcha_answer):
            captcha_service.issue_captcha(session)  # 刷新题目（nonce+tag）
            reason = (
                "当前提交较集中，请完成下方验证码后继续"
                if global_pressure
                else "请先完成下方验证码后再提交"
            )
            return CheckResult(False, reason, require_captcha=True)

    # --- 规则1：token 限频 ---
    if _user_count_since(db, user, minutes=RATE_LIMIT_MINUTES) >= RATE_LIMIT_PER_WINDOW:
        session["captcha_required"] = True
        return CheckResult(False, f"提交过于频繁，请 {RATE_LIMIT_MINUTES} 分钟后再试")
    if _user_count_since(db, user, hours=RATE_LIMIT_HOURS) >= RATE_LIMIT_PER_DAY:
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
    suspicious = burst >= ANOMALY_THRESHOLD
    if suspicious:
        session["captcha_required"] = True  # 下次继续要求验证码
    return CheckResult(allowed=True, suspicious=suspicious, require_captcha=require_captcha)
