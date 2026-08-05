"""首次启动种子：默认类型始终写入；演示反馈仅在显式开启时写入。

演示反馈带 is_demo 标记，默认关闭，不污染生产统计。
"""
import hashlib
import secrets
from datetime import datetime, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.config import DEFAULT_CATEGORIES, FEEDBACK_NO_PREFIX, settings
from app.models.category import Category
from app.models.feedback import ContentHash, Feedback
from app.models.log import FeedbackLog
from app.models.user import AnonymousUser
from app.services.duplicate import hash_content

# 固定演示匿名身份（token_hash 仅作占位，不对应任何真实 cookie）
_DEMO_TOKEN_HASH = hashlib.sha256(b"bove-demo-seed-anonymous").hexdigest()

_SAMPLES = [
    ("业务流程优化", "报销流程电子化",
     "现在报销要纸质单据层层签字，平均一周才下来。建议上线电子报销，发票自动识别、审批线上走。",
     "已立项电子报销模块，财务正在选型，预计下季度试点，感谢建议。"),
    ("工作环境", "三楼茶水间热水",
     "三楼茶水间的饮水机经常没热水，下午想泡杯茶都难，希望换成大容量设备或加一台。",
     "行政已采购新设备，本周内安装到位。"),
    ("福利建议", "每周下午茶",
     "建议每周三加一次下午茶，既是小确幸，也能让跨部门同事打个照面。",
     "本月起每周三 15:00 在共享区提供下午茶，欢迎来坐坐。"),
    ("团队建设", "季度跨部门活动",
     "平时各忙各的，希望能季度组织一次轻量活动，运动日或桌游夜都好。",
     "HR 正在排季度活动方案，欢迎报名筹备小组。"),
    ("管理改善建议", "周会更聚焦",
     "周会时长偏长、信息有重复。建议精简议程、提前共享文档、只过待决策项。",
     "已更新周会议程模板，会议控制在 30 分钟以内。"),
    ("创新建议", "内部知识库",
     "很多流程文档散在各处，新人反复问。建议搭一个可搜索的内部知识库。",
     "已纳入下半年规划，预计下季度上线 MVP 版本。"),
    ("工作环境", "工位绿植",
     "办公区绿植偏少，多一些绿植会让心情好不少，也更像家。",
     "行政两周内为各楼层补充一批绿植。"),
    ("业务流程优化", "ERP 审批提速",
     "ERP 里一笔采购要过 5 级，平均 3 天。建议设超时自动升级或合并部分节点。",
     "与软件部对接中，下月试点合并审批节点。"),
]


def seed_if_empty(db: Session) -> None:
    seed_categories_if_empty(db)
    if settings.seed_demo_data:
        seed_samples_if_empty(db)


def seed_categories_if_empty(db: Session) -> None:
    if db.scalar(select(func.count(Category.id))) or 0:
        return
    for i, name in enumerate(DEFAULT_CATEGORIES):
        db.add(Category(name=name, sort_order=i))
    db.commit()


def _next_feedback_no(db: Session, today: str) -> str:
    seq = db.execute(
        text(
            "INSERT INTO feedback_seq (date, next_val) VALUES (:d, 1) "
            "ON CONFLICT(date) DO UPDATE SET next_val = next_val + 1 "
            "RETURNING next_val"
        ),
        {"d": today},
    ).scalar_one()
    return f"{FEEDBACK_NO_PREFIX}-{today}-{seq:06d}"


def seed_samples_if_empty(db: Session) -> None:
    if db.scalar(select(func.count(Feedback.id))) or 0:
        return  # 已有（真实）数据，不写入示例

    anon = db.scalar(select(AnonymousUser).where(AnonymousUser.token_hash == _DEMO_TOKEN_HASH))
    if anon is None:
        anon = AnonymousUser(token_hash=_DEMO_TOKEN_HASH, submit_count=len(_SAMPLES))
        db.add(anon)
        db.flush()

    today = datetime.utcnow().strftime("%Y%m%d")
    now = datetime.utcnow()
    anon_id = anon.id
    # 把演示数据分散在过去数天，不触发当前的高流量验证码阈值。
    spread = len(_SAMPLES)
    for i, (category, title, content, reply) in enumerate(_SAMPLES):
        when = now - timedelta(days=spread - i, hours=i)
        fb = Feedback(
            feedback_no=_next_feedback_no(db, today),
            query_token=secrets.token_hex(16),
            anonymous_user_id=anon_id,
            category=category,
            title=title,
            content=content,
            status="resolved",
            need_reply=True,
            reply=reply,
            featured=True,
            is_demo=True,
            featured_at=when,
            created_at=when,
            updated_at=when,
        )
        db.add(fb)
        db.flush()
        db.add(ContentHash(hash=hash_content(title, content), feedback_id=fb.id, created_at=when))
        db.add(FeedbackLog(feedback_id=fb.id, operator="system", action="created", remark=category))
    # 演示匿名用户的提交统计
    anon.last_submit_at = now
    db.commit()
