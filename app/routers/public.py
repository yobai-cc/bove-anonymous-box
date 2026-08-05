"""员工端路由：首页提交 / 成功页 / 查询进度 / 健康检查。"""
import secrets
from datetime import datetime

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app import schemas
from app.config import CONTENT_MAX, FEEDBACK_NO_PREFIX, STATUS_LABELS
from app.database import get_db
from app.models.feedback import ContentHash, Feedback
from app.models.log import FeedbackLog
from app.models.user import AnonymousUser
from app.services import captcha as captcha_service
from app.services.anonymous import get_or_create_user, issue_token, set_anonymous_cookie
from app.services.category import category_names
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
    # 需要验证码时在此签发（nonce+tag 仅存 session，题目只传给模板）
    question = captcha_service.issue_captcha(request.session) if show_captcha else None
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "categories": category_names(db),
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
    token = issue_token(request)  # GET 不再创建匿名用户行
    show_captcha = bool(request.session.get("captcha_required"))
    resp = _render_index(request, db, show_captcha=show_captcha)
    return set_anonymous_cookie(resp, token)


@router.get("/wall")
def wall(request: Request, db: Session = Depends(get_db)):
    """全屏大屏：轮播展示管理员精选反馈与回复（适合办公室电视展示）。"""
    token = issue_token(request)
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
    token = issue_token(request)
    form = {"category": category, "title": title, "content": content, "need_reply": need_reply}
    show_captcha = bool(request.session.get("captcha_required"))

    # 1) 基本校验
    err = schemas.validate_submission(category, title, content, category_names(db))
    if err:
        anon = get_or_create_user(db, token)
        return set_anonymous_cookie(
            _render_index(request, db, error=err, form=form, show_captcha=show_captcha), token
        )

    # 2) 防刷屏（含高流量验证、内容查重、异常检测、验证码）
    anon = get_or_create_user(db, token)
    result = check_duplicate(db, anon, title, content, request.session, captcha)
    if not result.allowed:
        return set_anonymous_cookie(
            _render_index(
                request, db,
                error=result.reason, form=form,
                show_captcha=result.require_captcha or show_captcha,
            ),
            token,
        )

    # 3) 取号（独立计数表，原子 upsert，不受删除影响）
    today = datetime.utcnow().strftime("%Y%m%d")
    seq = db.execute(
        text(
            "INSERT INTO feedback_seq (date, next_val) VALUES (:d, 1) "
            "ON CONFLICT(date) DO UPDATE SET next_val = next_val + 1 "
            "RETURNING next_val"
        ),
        {"d": today},
    ).scalar_one()
    feedback_no = f"{FEEDBACK_NO_PREFIX}-{today}-{seq:06d}"

    feedback = Feedback(
        feedback_no=feedback_no,
        query_token=secrets.token_hex(16),
        anonymous_user_id=anon.id,
        category=category,
        title=title or None,
        content=content,
        need_reply=need_reply,
        suspicious=result.suspicious,
    )
    db.add(feedback)
    db.flush()  # 触发唯一约束等校验

    # 4) 更新匿名用户统计 + 写内容哈希 + 写日志
    anon_obj = db.get(AnonymousUser, anon.id)
    anon_obj.submit_count = (anon_obj.submit_count or 0) + 1
    anon_obj.last_submit_at = datetime.utcnow()
    db.add(ContentHash(hash=hash_content(title, content), feedback_id=feedback.id))
    db.add(FeedbackLog(feedback_id=feedback.id, operator="system", action="created", remark=category))
    db.commit()

    captcha_service.clear_captcha(request.session)
    return set_anonymous_cookie(
        RedirectResponse(url=f"/success?no={feedback_no}&k={feedback.query_token}", status_code=303),
        token,
    )


@router.get("/success")
def success(request: Request, no: str = "", k: str = ""):
    return templates.TemplateResponse(
        request,
        "success.html",
        {"no": (no or "").upper(), "key": (k or "").strip()},
    )


@router.get("/query")
def query_form(request: Request, k: str = ""):
    return templates.TemplateResponse(
        request, "query.html", {"key": (k or "").strip(), "error": None}
    )


@router.post("/query")
def query_submit(
    request: Request,
    k: str = Form(...),
    db: Session = Depends(get_db),
):
    key = (k or "").strip()
    feedback = db.scalar(select(Feedback).where(Feedback.query_token == key))
    if not feedback:
        return templates.TemplateResponse(
            request, "query.html", {"key": key, "error": "未找到该查询码对应的反馈，请检查后重输"}
        )
    return templates.TemplateResponse(
        request,
        "query_result.html",
        {
            "no": feedback.feedback_no,
            "feedback": feedback,
            "status_label": STATUS_LABELS.get(feedback.status, feedback.status),
        },
    )


@router.get("/health")
def health():
    return {"status": "ok"}
