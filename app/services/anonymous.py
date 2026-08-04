"""匿名 token：生成 / SHA256 哈希 / cookie 写入 / 匿名用户 get_or_create。

安全要点：只保存 token 的 SHA256；从不记录原 token、IP、UA 或任何身份信息。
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


def resolve_anonymous(request: Request, db: Session) -> tuple[AnonymousUser, str]:
    """读取/创建匿名用户，返回 (用户, 原始 token)。cookie 由调用方写回最终响应。"""
    token = request.cookies.get(COOKIE_NAME)
    user = None
    if token:
        user = db.scalar(
            select(AnonymousUser).where(AnonymousUser.token_hash == hash_token(token))
        )
    if user is None:
        token = generate_token()
        user = AnonymousUser(token_hash=hash_token(token), submit_count=0)
        db.add(user)
        db.commit()
        db.refresh(user)
    return user, token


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
        secure=False,
    )
    return response
