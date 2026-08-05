"""单一 Jinja2Templates 实例：注册全局变量与过滤器，供各路由复用。"""
from fastapi.templating import Jinja2Templates

from app.config import STATUS_LABELS, TEMPLATES_DIR, settings
from urllib.parse import urlencode

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


def fmt_dt(value, fmt: str = "%Y-%m-%d %H:%M"):
    if not value:
        return ""
    try:
        return value.strftime(fmt)
    except Exception:
        return str(value)


_STATUS_CLASS = {
    "pending": "st-pending",
    "processing": "st-processing",
    "resolved": "st-resolved",
    "closed": "st-closed",
}


def status_badge_class(status: str) -> str:
    return _STATUS_CLASS.get(status, "st-pending")


templates.env.filters["fmt_dt"] = fmt_dt
templates.env.globals["STATUS_LABELS"] = STATUS_LABELS
templates.env.globals["status_badge_class"] = status_badge_class
templates.env.globals["REPO_URL"] = settings.repo_url


def _query_string(filters: dict, page: int) -> str:
    """保留筛选条件生成分页查询串。"""
    params = {"page": max(1, int(page))}
    for key in ("status", "category", "q", "featured"):
        val = (filters or {}).get(key)
        if val:
            params[key] = val
    return urlencode(params)


templates.env.globals["_qs"] = _query_string
