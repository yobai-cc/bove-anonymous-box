"""匿名 token：cookie 签发与匿名用户按需创建。

安全要点：只保存 token 的 SHA256；从不记录原 token、IP、UA 或任何身份信息。
为避免访客/爬虫造成数据库膨胀，匿名用户行只在「提交」时按需创建，
GET 页面只签发 cookie、不落库。
"""
import hashlib
import secrets

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models.user import AnonymousUser

COOKIE_NAME = settings.cookie_name


def generate_token() -> str:
    """256-bit 随机 token（64 个十六进制字符）。"""
    return secrets.token_hex(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def issue_token(request: Request) -> str:
    """读取或生成匿名 token（仅 cookie 层，不写库）。返回应写入 cookie 的 token。"""
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        token = generate_token()
    return token


def get_or_create_user(db: Session, token: str) -> AnonymousUser:
    """按 token 哈希查找匿名用户，不存在则创建（仅在提交时调用）。"""
    user = db.scalar(
        select(AnonymousUser).where(AnonymousUser.token_hash == hash_token(token))
    )
    if user is None:
        user = AnonymousUser(token_hash=hash_token(token), submit_count=0)
        db.add(user)
        db.commit()
        db.refresh(user)
    return user


def set_anonymous_cookie(response, token: str):
    """把匿名 cookie 写到「最终返回的」响应对象上。

    注意：FastAPI 在路由直接返回 Response（如 RedirectResponse/TemplateResponse）时，
    会忽略注入的 response 依赖上设置的 cookie，因此必须显式写在返回对象上。
    """
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=365 * 24 * 3600,
        httponly=settings.anon_cookie_httponly,
        samesite="lax",
        secure=settings.secure_cookies,
    )
    return response
