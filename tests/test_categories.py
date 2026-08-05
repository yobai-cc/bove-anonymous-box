"""反馈类型（动态）与示例种子测试。"""
import re

from sqlalchemy import func, select

HTML = {"Accept": "text/html"}


def _login(client):
    r = client.post(
        "/admin/login",
        data={"username": "admin", "password": "testpass123", "next": ""},
        headers=HTML,
    )
    assert r.status_code == 303


def test_default_categories_seeded(client):
    r = client.get("/")
    assert "工作环境" in r.text
    assert "业务流程优化" in r.text


def test_submit_rejects_unknown_category(client):
    r = client.post(
        "/submit",
        data={"category": "不存在的类型XYZ", "title": "t", "content": "内容足够长用来做类型校验测试"},
        headers=HTML,
    )
    assert "请选择有效的反馈类型" in r.text


def test_category_crud(client):
    from app.database import SessionLocal
    from app.models.category import Category

    _login(client)
    # 新增
    assert client.post("/admin/categories/add", data={"name": "培训发展"}, headers=HTML).status_code == 303
    db = SessionLocal()
    cid = db.scalar(select(Category.id).where(Category.name == "培训发展"))
    db.close()
    assert cid is not None
    # 重命名
    assert client.post(f"/admin/categories/{cid}/edit", data={"name": "培训与发展"}, headers=HTML).status_code == 303
    db = SessionLocal()
    assert db.scalar(select(Category.name).where(Category.id == cid)) == "培训与发展"
    db.close()
    # 删除（无反馈引用）
    assert client.post(f"/admin/categories/{cid}/delete", data={}, headers=HTML).status_code == 303
    db = SessionLocal()
    assert db.get(Category, cid) is None
    db.close()


def test_category_delete_blocked_when_in_use(client):
    from app.database import SessionLocal
    from app.models.category import Category

    client.post(
        "/submit",
        data={"category": "工作环境", "title": "环境建议", "content": "这是一条用于验证类型引用关系的有效反馈内容。"},
        headers=HTML,
    )
    _login(client)
    db = SessionLocal()
    cid = db.scalar(select(Category.id).where(Category.name == "工作环境"))
    db.close()
    r = client.post(f"/admin/categories/{cid}/delete", data={}, headers=HTML)
    assert r.status_code == 200
    assert "无法删除" in r.text


def test_rename_syncs_feedback(client):
    from app.database import SessionLocal
    from app.models.category import Category
    from app.models.feedback import Feedback

    client.post(
        "/submit",
        data={"category": "工作环境", "title": "环境建议", "content": "这是一条用于验证类型重命名同步的有效反馈内容。"},
        headers=HTML,
    )
    _login(client)
    db = SessionLocal()
    cid = db.scalar(select(Category.id).where(Category.name == "工作环境"))
    db.close()
    # 已有真实反馈时，重命名应同步历史记录
    assert client.post(f"/admin/categories/{cid}/edit", data={"name": "办公环境"}, headers=HTML).status_code == 303
    db = SessionLocal()
    new_cnt = db.scalar(select(func.count(Feedback.id)).where(Feedback.category == "办公环境")) or 0
    old_cnt = db.scalar(select(func.count(Feedback.id)).where(Feedback.category == "工作环境")) or 0
    db.close()
    assert new_cnt >= 1 and old_cnt == 0


def test_demo_samples_are_opt_in_and_marked(client):
    """生产默认不伪造反馈；显式开启时，演示记录必须带标记。"""
    from app.config import settings
    from app.database import SessionLocal
    from app.models.feedback import Feedback
    from app.seed import seed_samples_if_empty

    db = SessionLocal()
    total = db.scalar(select(func.count(Feedback.id))) or 0
    assert total == 0

    original = settings.seed_demo_data
    try:
        settings.seed_demo_data = True
        seed_samples_if_empty(db)
    finally:
        settings.seed_demo_data = original

    total = db.scalar(select(func.count(Feedback.id))) or 0
    demos = db.scalar(select(func.count(Feedback.id)).where(Feedback.is_demo.is_(True))) or 0
    db.close()
    assert total >= 8 and demos == total

    home = client.get("/", headers=HTML).text
    assert "idea-bubble" in home
    wall = client.get("/wall", headers=HTML).text
    assert "wall-card" in wall
