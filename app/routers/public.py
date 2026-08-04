"""员工端路由：首页提交 / 成功页 / 查询进度 / 健康检查。"""
from datetime import datetime

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import schemas
from app.config import CATEGORIES, CONTENT_MAX, FEEDBACK_NO_PREFIX, STATUS_LABELS
from app.database import get_db
from app.models.feedback import ContentHash, Feedback
from app.models.log import FeedbackLog
from app.models.user import AnonymousUser
from app.services import captcha as captcha_service
from app.services.anonymous import resolve_anonymous, set_anonymous_cookie
from app.services.duplicate import check_duplicate, hash_content
from app.templating import templates

router = APIRouter()


def _featured_items(db: Session, limit: int = 10):
    return db.scalars(
        select(Feedback)
        .where(Feedback.featured.is_(True))
        .order_by(Feedback.featured_at.desc())
        .limit(limit)
    ).all()


def _render_index(
    request: Request,
    db: Session,
    error: str | None = None,
    form: dict | None = None,
    show_captcha: bool = False,
):
    if show_captcha and not request.session.get("captcha_question"):
        captcha_service.generate_captcha(request.session)
    question = request.session.get("captcha_question") if show_captcha else None
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "categories": CATEGORIES,
            "content_max": CONTENT_MAX,
            "error": error,
            "form": form or {},
            "show_captcha": show_captcha,
            "captcha_question": question,
            "featured": _featured_items(db),
        },
    )


@router.get("/")
def index(request: Request, db: Session = Depends(get_db)):
    anon, token = resolve_anonymous(request, db)
    show_captcha = bool(request.session.get("captcha_required"))
    resp = _render_index(request, db, show_captcha=show_captcha)
    return set_anonymous_cookie(resp, token)


@router.get("/wall")
def wall(request: Request, db: Session = Depends(get_db)):
    """全屏大屏：轮播展示管理员精选反馈与回复（适合办公室电视展示）。"""
    anon, token = resolve_anonymous(request, db)
    items = _featured_items(db, limit=50)
    resp = templates.TemplateResponse(request, "wall.html", {"items": items})
    return set_anonymous_cookie(resp, token)


@router.post("/submit")
def submit(
    request: Request,
    category: str = Form(...),
    title: str = Form(""),
    content: str = Form(...),
    need_reply: bool = Form(False),
    captcha: str = Form(""),
    db: Session = Depends(get_db),
):
    title = (title or "").strip()
    content = content or ""
    anon, token = resolve_anonymous(request, db)
    form = {"category": category, "title": title, "content": content, "need_reply": need_reply}
    show_captcha = bool(request.session.get("captcha_required"))

    # 1) 基本校验
    err = schemas.validate_submission(category, title, content)
    if err:
        return set_anonymous_cookie(_render_index(request, db, error=err, form=form, show_captcha=show_captcha), token)

    # 2) 四级防重复
    result = check_duplicate(db, anon, title, content, request.session, captcha)
    if not result.allowed:
        return set_anonymous_cookie(
            _render_index(request, db, error=result.reason, form=form, show_captcha=result.require_captcha or show_captcha),
            token,
        )

    # 3) 生成反馈编号并入库（带唯一冲突重试，应对并发）
    anon_id = anon.id
    today = datetime.utcnow().strftime("%Y%m%d")
    base = f"{FEEDBACK_NO_PREFIX}-{today}-"
    feedback = None
    feedback_no = None
    for _ in range(5):
        existing = (
            db.scalar(select(func.count(Feedback.id)).where(Feedback.feedback_no.like(base + "%")))
            or 0
        )
        candidate = f"{base}{existing + 1:06d}"
        feedback = Feedback(
            feedback_no=candidate,
            anonymous_user_id=anon_id,
            category=category,
            title=title or None,
            content=content,
            need_reply=need_reply,
            suspicious=result.suspicious,
        )
        db.add(feedback)
        try:
            db.flush()
            feedback_no = candidate
            break
        except IntegrityError:
            db.rollback()
            feedback = None
            continue

    if feedback is None or feedback_no is None:
        db.rollback()
        return set_anonymous_cookie(
            _render_index(request, db, error="系统繁忙，请稍后重试", form=form, show_captcha=show_captcha),
            token,
        )

    # 4) 更新匿名用户统计 + 写内容哈希 + 写日志
    anon_obj = db.get(AnonymousUser, anon_id)
    anon_obj.submit_count = (anon_obj.submit_count or 0) + 1
    anon_obj.last_submit_at = datetime.utcnow()
    db.add(ContentHash(hash=hash_content(title, content), feedback_id=feedback.id))
    db.add(FeedbackLog(feedback_id=feedback.id, operator="system", action="created", remark=category))
    db.commit()

    captcha_service.clear_captcha(request.session)
    return set_anonymous_cookie(
        RedirectResponse(url=f"/success?no={feedback_no}", status_code=303), token
    )


@router.get("/success")
def success(request: Request, no: str = ""):
    return templates.TemplateResponse(request, "success.html", {"no": (no or "").upper()})


@router.get("/query")
def query_form(request: Request, no: str = ""):
    return templates.TemplateResponse(
        request, "query.html", {"no": (no or "").upper(), "error": None}
    )


@router.post("/query")
def query_submit(
    request: Request,
    no: str = Form(...),
    db: Session = Depends(get_db),
):
    no = (no or "").strip().upper()
    feedback = db.scalar(select(Feedback).where(Feedback.feedback_no == no))
    if not feedback:
        return templates.TemplateResponse(
            request, "query.html", {"no": no, "error": "未找到该编号的反馈，请检查后重输"}
        )
    return templates.TemplateResponse(
        request,
        "query_result.html",
        {
            "no": no,
            "feedback": feedback,
            "status_label": STATUS_LABELS.get(feedback.status, feedback.status),
        },
    )


@router.get("/health")
def health():
    return {"status": "ok"}
