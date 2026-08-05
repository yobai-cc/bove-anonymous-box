"""FastAPI 共享依赖。"""
from urllib.parse import urlparse

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.admin import AdminUser


def require_admin(request: Request, db: Session = Depends(get_db)) -> str:
    """要求有效管理员会话；改密后旧 session_version 会立即失效。"""
    admin = request.session.get("admin")
    if not admin:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="未登录")
    user = db.scalar(select(AdminUser).where(AdminUser.username == admin))
    if not user or request.session.get("admin_version") != (user.session_version or 0):
        request.session.pop("admin", None)
        request.session.pop("admin_version", None)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="会话已失效，请重新登录")
    return admin


def verify_same_origin(request: Request) -> None:
    """CSRF 防护：对状态变更请求校验 Origin/Referer 与本站 Host 一致。

    现代浏览器对跨站 POST 会携带 Origin；不匹配则拒绝。缺失则放行
    （已由 SameSite=Lax cookie 兜底）。同站子域场景亦能覆盖。
    """
    origin = request.headers.get("origin") or request.headers.get("referer")
    host = request.headers.get("host")
    if not origin or not host:
        return
    netloc = urlparse(origin).netloc
    if netloc and netloc != host:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="跨站请求被拒绝")
