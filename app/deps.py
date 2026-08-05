"""FastAPI 共享依赖。"""
from urllib.parse import urlparse

from fastapi import HTTPException, Request, status


def require_admin(request: Request) -> str:
    """要求已登录管理员；未登录抛 401（由异常处理器把 HTML 请求重定向到登录页）。"""
    admin = request.session.get("admin")
    if not admin:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="未登录")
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
