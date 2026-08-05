"""管理后台路由：登录 / 仪表盘 / 列表 / 详情 / 状态·回复·删除 / 改密。"""
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session

from app.config import DATA_DIR, LOGIN_COOLDOWN_MINUTES, LOGIN_MAX_ATTEMPTS, PASSWORD_MIN_LEN, STATUSES
from app.database import get_db
from app.deps import require_admin, verify_same_origin
from app.models.category import Category
from app.models.feedback import Feedback
from app.models.log import FeedbackLog
from app.security import hash_password, verify_password
from app.services.category import category_names
from app.templating import templates

router = APIRouter(prefix="/admin")
PER_PAGE = 20
_DUMMY_PASSWORD_HASH = hash_password("bove-dummy-password-never-used")


# ---------------- 登录 / 登出 ----------------

@router.get("/login")
def login_form(request: Request, next: str = ""):
    if request.session.get("admin"):
        return RedirectResponse(url="/admin", status_code=303)
    return templates.TemplateResponse(
        request, "admin/login.html", {"error": None, "next": next}
    )


@router.post("/login")
def login_submit(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    next: str = Form(""),
    _origin: None = Depends(verify_same_origin),
    db: Session = Depends(get_db),
):
    from app.models.admin import AdminUser

    admin = db.scalar(select(AdminUser).where(AdminUser.username == username.strip()))
    now = datetime.utcnow()

    # 冷却只绑定当前浏览器 session，避免匿名攻击者锁死全局管理员账号。
    cooldown_until = float(request.session.get("login_cooldown_until") or 0)
    if cooldown_until > now.timestamp():
        wait = int((cooldown_until - now.timestamp()) // 60) + 1
        return templates.TemplateResponse(
            request, "admin/login.html",
            {"error": f"当前浏览器尝试过多，请约 {wait} 分钟后再试", "next": next},
        )

    password_hash = admin.password_hash if admin else _DUMMY_PASSWORD_HASH
    if not admin or not verify_password(password, password_hash):
        attempts = int(request.session.get("login_failed_count") or 0) + 1
        if attempts >= LOGIN_MAX_ATTEMPTS:
            request.session["login_failed_count"] = 0
            request.session["login_cooldown_until"] = (
                now + timedelta(minutes=LOGIN_COOLDOWN_MINUTES)
            ).timestamp()
            return templates.TemplateResponse(
                request, "admin/login.html",
                {"error": f"当前浏览器连续失败次数过多，请 {LOGIN_COOLDOWN_MINUTES} 分钟后再试", "next": next},
            )
        request.session["login_failed_count"] = attempts
        return templates.TemplateResponse(
            request, "admin/login.html", {"error": "用户名或密码错误", "next": next}
        )

    # 成功：清除当前浏览器的失败状态，并绑定可撤销的会话版本。
    request.session.pop("login_failed_count", None)
    request.session.pop("login_cooldown_until", None)
    request.session["admin"] = admin.username
    request.session["admin_version"] = admin.session_version or 0
    target = next if next.startswith("/admin") else "/admin"
    return RedirectResponse(url=target, status_code=303)


@router.get("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse(url="/admin/login", status_code=303)


# ---------------- 改密 ----------------

@router.get("/password")
def password_form(request: Request, admin: str = Depends(require_admin)):
    return templates.TemplateResponse(
        request, "admin/password.html", {"error": None, "success": None, "admin": admin}
    )


@router.post("/password")
def password_change(
    request: Request,
    old_password: str = Form(...),
    new_password: str = Form(...),
    confirm: str = Form(...),
    admin: str = Depends(require_admin),
    _origin: None = Depends(verify_same_origin),
    db: Session = Depends(get_db),
):
    from app.models.admin import AdminUser

    user = db.scalar(select(AdminUser).where(AdminUser.username == admin))
    if not user or not verify_password(old_password, user.password_hash):
        return templates.TemplateResponse(
            request, "admin/password.html", {"error": "原密码错误", "success": None, "admin": admin}
        )
    if len(new_password) < PASSWORD_MIN_LEN:
        return templates.TemplateResponse(
            request, "admin/password.html",
            {"error": f"新密码至少 {PASSWORD_MIN_LEN} 位", "success": None, "admin": admin},
        )
    if new_password != confirm:
        return templates.TemplateResponse(
            request, "admin/password.html", {"error": "两次输入的新密码不一致", "success": None, "admin": admin}
        )

    user.password_hash = hash_password(new_password)
    user.session_version = (user.session_version or 0) + 1
    db.commit()
    # 当前改密会话升级到新版本；其他浏览器中的旧版本会立即失效。
    request.session["admin_version"] = user.session_version
    # 改密成功后删除初始明文密码文件（若存在）
    try:
        (DATA_DIR / "admin_password.txt").unlink()
    except FileNotFoundError:
        pass
    return templates.TemplateResponse(
        request, "admin/password.html", {"error": None, "success": "密码已更新", "admin": admin}
    )


# ---------------- 仪表盘 ----------------

def _count_by_status(db: Session, status: str) -> int:
    return db.scalar(
        select(func.count(Feedback.id)).where(
            Feedback.status == status,
            Feedback.is_demo.is_(False),
        )
    ) or 0


@router.get("")
@router.get("/")
def dashboard(request: Request, admin: str = Depends(require_admin), db: Session = Depends(get_db)):
    today_start = datetime.combine(datetime.utcnow().date(), datetime.min.time())
    stats = {
        "today": db.scalar(select(func.count(Feedback.id)).where(
            Feedback.created_at >= today_start,
            Feedback.is_demo.is_(False),
        )) or 0,
        "pending": _count_by_status(db, "pending"),
        "processing": _count_by_status(db, "processing"),
        "resolved": _count_by_status(db, "resolved"),
        "closed": _count_by_status(db, "closed"),
        "suspicious": db.scalar(select(func.count(Feedback.id)).where(
            Feedback.suspicious.is_(True),
            Feedback.is_demo.is_(False),
        )) or 0,
    }
    recent = db.scalars(
        select(Feedback)
        .where(Feedback.is_demo.is_(False))
        .order_by(Feedback.created_at.desc())
        .limit(8)
    ).all()
    return templates.TemplateResponse(
        request, "admin/dashboard.html", {"stats": stats, "recent": recent, "admin": admin}
    )


# ---------------- 列表 ----------------

@router.get("/feedback")
def feedback_list(
    request: Request,
    admin: str = Depends(require_admin),
    status: str = "",
    category: str = "",
    q: str = "",
    featured: str = "",
    page: int = 1,
    db: Session = Depends(get_db),
):
    page = max(1, page or 1)
    q = (q or "").strip()

    stmt = select(Feedback)
    if status:
        stmt = stmt.where(Feedback.status == status)
    if category:
        stmt = stmt.where(Feedback.category == category)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Feedback.title.ilike(like), Feedback.content.ilike(like)))
    if featured == "1":
        stmt = stmt.where(Feedback.featured.is_(True))

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(
        stmt.order_by(Feedback.created_at.desc()).offset((page - 1) * PER_PAGE).limit(PER_PAGE)
    ).all()
    pages = max(1, (total + PER_PAGE - 1) // PER_PAGE)

    return templates.TemplateResponse(
        request,
        "admin/list.html",
        {
            "items": items,
            "categories": category_names(db),
            "statuses": STATUSES,
            "filters": {"status": status, "category": category, "q": q, "featured": featured},
            "page": page,
            "pages": pages,
            "total": total,
            "admin": admin,
        },
    )


# ---------------- 详情 ----------------

@router.get("/feedback/{fid}")
def feedback_detail(
    request: Request,
    fid: int,
    admin: str = Depends(require_admin),
    db: Session = Depends(get_db),
):
    fb = db.get(Feedback, fid)
    if not fb:
        raise HTTPException(status_code=404, detail="反馈不存在")
    logs = db.scalars(
        select(FeedbackLog).where(FeedbackLog.feedback_id == fid).order_by(FeedbackLog.created_at)
    ).all()
    return templates.TemplateResponse(
        request, "admin/detail.html", {"feedback": fb, "logs": logs, "statuses": STATUSES, "admin": admin}
    )


# ---------------- 操作 ----------------

@router.post("/feedback/{fid}/status")
def change_status(
    request: Request,
    fid: int,
    status: str = Form(...),
    admin: str = Depends(require_admin),
    _origin: None = Depends(verify_same_origin),
    db: Session = Depends(get_db),
):
    if status not in STATUSES:
        raise HTTPException(status_code=400, detail="非法状态")
    fb = db.get(Feedback, fid)
    if not fb:
        raise HTTPException(status_code=404, detail="反馈不存在")
    old = fb.status
    fb.status = status
    fb.updated_at = datetime.utcnow()
    db.add(FeedbackLog(feedback_id=fid, operator=admin, action="status", remark=f"{old} -> {status}"))
    db.commit()
    return RedirectResponse(url=f"/admin/feedback/{fid}", status_code=303)


@router.post("/feedback/{fid}/reply")
def reply(
    request: Request,
    fid: int,
    reply: str = Form(...),
    admin: str = Depends(require_admin),
    _origin: None = Depends(verify_same_origin),
    db: Session = Depends(get_db),
):
    reply = (reply or "").strip()
    if not reply:
        raise HTTPException(status_code=400, detail="回复内容不能为空")
    if len(reply) > 5000:
        raise HTTPException(status_code=400, detail="回复内容过长")
    fb = db.get(Feedback, fid)
    if not fb:
        raise HTTPException(status_code=404, detail="反馈不存在")
    fb.reply = reply
    fb.updated_at = datetime.utcnow()
    db.add(FeedbackLog(feedback_id=fid, operator=admin, action="reply"))
    db.commit()
    return RedirectResponse(url=f"/admin/feedback/{fid}", status_code=303)


@router.post("/feedback/{fid}/delete")
def delete(
    request: Request,
    fid: int,
    admin: str = Depends(require_admin),
    _origin: None = Depends(verify_same_origin),
    db: Session = Depends(get_db),
):
    fb = db.get(Feedback, fid)
    if not fb:
        raise HTTPException(status_code=404, detail="反馈不存在")
    # 外键 ondelete=CASCADE 会连带清理 content_hash / feedback_log / feedback_ai
    db.delete(fb)
    db.commit()
    return RedirectResponse(url="/admin/feedback", status_code=303)


@router.post("/feedback/{fid}/feature")
def toggle_feature(
    request: Request,
    fid: int,
    admin: str = Depends(require_admin),
    _origin: None = Depends(verify_same_origin),
    db: Session = Depends(get_db),
):
    """加入/取消 精选（首页大屏展示）。"""
    fb = db.get(Feedback, fid)
    if not fb:
        raise HTTPException(status_code=404, detail="反馈不存在")
    fb.featured = not fb.featured
    fb.featured_at = datetime.utcnow() if fb.featured else None
    db.add(FeedbackLog(
        feedback_id=fid, operator=admin,
        action="feature" if fb.featured else "unfeature",
    ))
    db.commit()
    return RedirectResponse(url=f"/admin/feedback/{fid}", status_code=303)


# ---------------- 反馈类型管理 ----------------

def _category_counts(db: Session) -> dict:
    rows = db.execute(
        select(Feedback.category, func.count(Feedback.id)).group_by(Feedback.category)
    ).all()
    return {cat: cnt for cat, cnt in rows}


@router.get("/categories")
def categories_page(
    request: Request,
    admin: str = Depends(require_admin),
    db: Session = Depends(get_db),
):
    cats = db.scalars(select(Category).order_by(Category.sort_order, Category.name)).all()
    return templates.TemplateResponse(
        request, "admin/categories.html",
        {"categories": cats, "counts": _category_counts(db), "error": None, "admin": admin},
    )


@router.post("/categories/add")
def category_add(
    request: Request,
    name: str = Form(...),
    admin: str = Depends(require_admin),
    _origin: None = Depends(verify_same_origin),
    db: Session = Depends(get_db),
):
    name = (name or "").strip()
    cats = db.scalars(select(Category).order_by(Category.sort_order, Category.name)).all()
    if not name or len(name) > 32:
        return _categories_response(request, db, cats, "类型名不能为空且不超过 32 字", admin)
    if any(c.name == name for c in cats):
        return _categories_response(request, db, cats, "该类型已存在", admin)
    db.add(Category(name=name, sort_order=(cats[-1].sort_order if cats else 0) + 1))
    db.commit()
    return RedirectResponse(url="/admin/categories", status_code=303)


@router.post("/categories/{cid}/edit")
def category_edit(
    request: Request,
    cid: int,
    name: str = Form(...),
    admin: str = Depends(require_admin),
    _origin: None = Depends(verify_same_origin),
    db: Session = Depends(get_db),
):
    new = (name or "").strip()
    cat = db.get(Category, cid)
    cats = db.scalars(select(Category).order_by(Category.sort_order, Category.name)).all()
    if not cat:
        raise HTTPException(status_code=404, detail="类型不存在")
    if not new or len(new) > 32:
        return _categories_response(request, db, cats, "类型名不能为空且不超过 32 字", admin)
    if any(c.name == new and c.id != cid for c in cats):
        return _categories_response(request, db, cats, "该类型已存在", admin)
    old = cat.name
    cat.name = new
    if old != new:
        # 同步历史反馈，避免成孤儿
        db.execute(text("UPDATE feedback SET category = :new WHERE category = :old"), {"new": new, "old": old})
    db.commit()
    return RedirectResponse(url="/admin/categories", status_code=303)


@router.post("/categories/{cid}/delete")
def category_delete(
    request: Request,
    cid: int,
    admin: str = Depends(require_admin),
    _origin: None = Depends(verify_same_origin),
    db: Session = Depends(get_db),
):
    cat = db.get(Category, cid)
    cats = db.scalars(select(Category).order_by(Category.sort_order, Category.name)).all()
    if not cat:
        raise HTTPException(status_code=404, detail="类型不存在")
    in_use = db.scalar(select(func.count(Feedback.id)).where(Feedback.category == cat.name)) or 0
    if in_use:
        return _categories_response(
            request, db, cats,
            f"该类型下有 {in_use} 条反馈，无法删除（请先在列表中改这些反馈的类型或删除）", admin,
        )
    db.delete(cat)
    db.commit()
    return RedirectResponse(url="/admin/categories", status_code=303)


def _categories_response(request, db, cats, error, admin):
    return templates.TemplateResponse(
        request, "admin/categories.html",
        {"categories": cats, "counts": _category_counts(db), "error": error, "admin": admin},
    )
