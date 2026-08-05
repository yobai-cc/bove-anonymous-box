"""BOVE 匿名意见箱 - FastAPI 应用入口。"""
import logging
import secrets
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from app.config import DATA_DIR, STATIC_DIR, settings, validate_secret_key
from app.database import SessionLocal, init_db
from app.models.admin import AdminUser
from app.security import hash_password

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("bove")


def bootstrap_admin() -> None:
    """首次启动若无管理员，则按环境变量创建（密码留空则自动生成强密码并落盘）。"""
    db = SessionLocal()
    try:
        existed = db.scalar(select(AdminUser).where(AdminUser.username == settings.admin_username))
        if existed:
            return
        password = (settings.admin_password or "").strip()
        generated = False
        if not password:
            password = secrets.token_urlsafe(16)
            generated = True
        db.add(AdminUser(username=settings.admin_username, password_hash=hash_password(password)))
        db.commit()

        if generated:
            pw_file = DATA_DIR / "admin_password.txt"
            pw_file.write_text(
                f"BOVE 匿名意见箱 - 初始管理员\n用户名: {settings.admin_username}\n密码: {password}\n"
                "请尽快登录后台并修改密码。\n",
                encoding="utf-8",
            )
            logger.warning("=" * 56)
            logger.warning("已自动生成管理员密码，详见 data/admin_password.txt")
            logger.warning("用户名: %s", settings.admin_username)
            logger.warning("=" * 56)
        else:
            logger.info("已根据环境变量创建管理员账号: %s", settings.admin_username)
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    validate_secret_key()
    init_db()
    bootstrap_admin()
    # 首次启动种子：默认反馈类型 + 示例精选反馈（仅在对应表为空时执行）
    from app.database import SessionLocal
    from app.seed import seed_if_empty

    db = SessionLocal()
    try:
        seed_if_empty(db)
    finally:
        db.close()
    yield


app = FastAPI(title="BOVE 匿名意见箱", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

app.add_middleware(
    SessionMiddleware,
    secret_key=settings.secret_key,
    session_cookie="bove_session",
    same_site="lax",
    https_only=settings.secure_cookies,
    max_age=14 * 24 * 3600,
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler_html(request: Request, exc: StarletteHTTPException):
    # 未登录的浏览器请求（含 admin 页面）重定向到登录页；接口请求返回标准 401
    if exc.status_code == 401 and "text/html" in request.headers.get("accept", ""):
        return RedirectResponse(url=f"/admin/login?next={request.url.path}", status_code=303)
    return await http_exception_handler(request, exc)


# 路由
from app.routers import admin, public  # noqa: E402

app.include_router(public.router)
app.include_router(admin.router)
