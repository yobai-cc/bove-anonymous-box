"""管理后台路由：登录 / 仪表盘 / 列表 / 详情 / 状态·回复·删除。"""
from datetime import datetime

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.config import CATEGORIES, STATUSES
from app.database import get_db
from app.deps import require_admin, verify_same_origin
from app.models.feedback import Feedback
from app.models.log import FeedbackLog
from app.security import verify_password
from app.templating import templates

router = APIRouter(prefix="/admin")
PER_PAGE = 20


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
    if not admin or not verify_password(password, admin.password_hash):
        return templates.TemplateResponse(
            request, "admin/login.html", {"error": "用户名或密码错误", "next": next}
        )
    request.session["admin"] = admin.username
    target = next if next.startswith("/admin") else "/admin"
    return RedirectResponse(url=target, status_code=303)


@router.get("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse(url="/admin/login", status_code=303)


# ---------------- 仪表盘 ----------------

def _count_by_status(db: Session, status: str) -> int:
    return db.scalar(select(func.count(Feedback.id)).where(Feedback.status == status)) or 0


@router.get("")
@router.get("/")
def dashboard(request: Request, admin: str = Depends(require_admin), db: Session = Depends(get_db)):
    today_start = datetime.combine(datetime.utcnow().date(), datetime.min.time())
    stats = {
        "today": db.scalar(select(func.count(Feedback.id)).where(Feedback.created_at >= today_start)) or 0,
        "pending": _count_by_status(db, "pending"),
        "processing": _count_by_status(db, "processing"),
        "resolved": _count_by_status(db, "resolved"),
        "closed": _count_by_status(db, "closed"),
        "suspicious": db.scalar(select(func.count(Feedback.id)).where(Feedback.suspicious.is_(True))) or 0,
    }
    recent = db.scalars(
        select(Feedback).order_by(Feedback.created_at.desc()).limit(8)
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
            "categories": CATEGORIES,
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
