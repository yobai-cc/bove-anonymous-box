"""FastAPI 共享依赖。"""
from fastapi import HTTPException, Request, status


def require_admin(request: Request) -> str:
    """要求已登录管理员；未登录抛 401（由异常处理器把 HTML 请求重定向到登录页）。"""
    admin = request.session.get("admin")
    if not admin:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="未登录")
    return admin
