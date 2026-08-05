"""BOVE 匿名意见箱 - 功能与匿名性测试。"""
import re
from urllib.parse import parse_qs, urlparse

FEEDBACK_NO_RE = re.compile(r"BOVE-\d{8}-\d{6}")
HTML = {"Accept": "text/html"}

VALID = {"category": "工作环境", "title": "空调", "content": "办公区空调制冷效果不佳，希望安排检修。"}


def _q(location: str):
    return parse_qs(urlparse(location).query)


def _extract_no(location: str) -> str:
    return _q(location)["no"][0]


def _extract_key(location: str) -> str:
    return _q(location)["k"][0]


# ---------- 基础 ----------

def test_index_and_health(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "匿名意见箱" in r.text
    assert "匿名表达，认真倾听" in r.text
    assert "查看 GitHub 开源仓库" in r.text
    assert client.get("/health").json() == {"status": "ok"}


def test_content_too_short(client):
    r = client.post(
        "/submit",
        data={"category": "工作环境", "title": "", "content": "太短"},
        headers=HTML,
    )
    assert r.status_code == 200
    assert "至少" in r.text


# ---------- 提交与编号 ----------

def test_submit_success_and_number_format(client):
    loc = client.post("/submit", data=VALID, headers=HTML).headers["location"]
    assert loc.startswith("/success?no=")
    no = _extract_no(loc)
    assert FEEDBACK_NO_RE.fullmatch(no), no
    assert _extract_key(loc)  # 必带查询码

    s = client.get(f"/success?no={no}&k={_extract_key(loc)}")
    assert s.status_code == 200
    assert no in s.text


# ---------- 防重复：5 分钟限频 ----------

def test_rate_limit_5min(client):
    r1 = client.post("/submit", data=VALID, headers=HTML)
    assert r1.status_code == 303
    r2 = client.post("/submit", data=VALID, headers=HTML)  # 同一匿名用户，立即再次提交
    assert r2.status_code == 200
    assert "频繁" in r2.text


# ---------- 防重复：内容查重（换一个匿名用户）----------

def test_content_duplicate_across_users(client):
    from fastapi.testclient import TestClient
    from app.main import app

    client.post("/submit", data=VALID, headers=HTML)  # 用户 A 提交

    fresh = TestClient(app, follow_redirects=False)  # 全新 cookie => 新匿名用户
    r = fresh.post("/submit", data=VALID, headers=HTML)  # 相同内容
    assert r.status_code == 200
    assert "重复" in r.text


# ---------- 查询（凭查询码，编号不可枚举）----------

def test_query_flow(client):
    loc = client.post("/submit", data=VALID, headers=HTML).headers["location"]
    key = _extract_key(loc)
    no = _extract_no(loc)

    # 凭查询码查询 → 命中
    r = client.post("/query", data={"k": key}, headers=HTML)
    assert r.status_code == 200
    assert VALID["content"] in r.text

    # 仅凭反馈编号（枚举）→ 查不到
    enum = client.post("/query", data={"k": no}, headers=HTML)
    assert "未找到" in enum.text

    # 错误查询码 → 查不到
    miss = client.post("/query", data={"k": "deadbeefdeadbeef"}, headers=HTML)
    assert "未找到" in miss.text


# ---------- 管理后台 ----------

def test_admin_requires_login(client):
    r = client.get("/admin", headers=HTML)
    assert r.status_code == 303
    assert "/admin/login" in r.headers["location"]


def _login(client):
    r = client.post(
        "/admin/login",
        data={"username": "admin", "password": "testpass123", "next": ""},
        headers=HTML,
    )
    assert r.status_code == 303
    assert r.headers["location"] == "/admin"


def test_admin_login_dashboard_and_reply(client):
    _login(client)
    assert client.get("/admin", headers=HTML).status_code == 200
    assert client.get("/admin/feedback", headers=HTML).status_code == 200

    loc = client.post("/submit", data=VALID, headers=HTML).headers["location"]
    key = _extract_key(loc)
    listing = client.get("/admin/feedback", headers=HTML).text
    fid = int(re.search(r"/admin/feedback/(\d+)", listing).group(1))

    client.post(
        f"/admin/feedback/{fid}/reply",
        data={"reply": "已安排物业检修，感谢反馈。"},
        headers=HTML,
    )
    client.post(f"/admin/feedback/{fid}/status", data={"status": "resolved"}, headers=HTML)

    # 员工端凭查询码可见回复与新状态
    q = client.post("/query", data={"k": key}, headers=HTML).text
    assert "已安排物业检修" in q
    assert "已完成" in q


# ---------- 精选大屏 ----------

def test_featured_showcase_and_wall(client):
    _login(client)
    client.post("/submit", data=VALID, headers=HTML)
    listing = client.get("/admin/feedback", headers=HTML).text
    fid = int(re.search(r"/admin/feedback/(\d+)", listing).group(1))

    client.post(f"/admin/feedback/{fid}/reply", data={"reply": "感谢建议，已采纳。"}, headers=HTML)
    client.post(f"/admin/feedback/{fid}/feature", data={}, headers=HTML)  # 加入精选

    home = client.get("/", headers=HTML).text
    assert "idea-bubble" in home  # 首页浮动点子场已渲染
    assert VALID["content"] in home
    assert "感谢建议，已采纳" in home

    wall = client.get("/wall", headers=HTML).text
    assert VALID["content"] in wall
    assert "管理员回复" in wall

    # 取消精选后首页不再展示
    client.post(f"/admin/feedback/{fid}/feature", data={}, headers=HTML)
    home2 = client.get("/", headers=HTML).text
    assert VALID["content"] not in home2


# ---------- 匿名性核验：数据库无身份字段 ----------

def test_no_identity_columns_in_schema(client):
    from app.database import engine
    from sqlalchemy import inspect

    inspector = inspect(engine)
    # 仅核查「提交者相关」表不得包含任何身份字段；admin_user 表存管理员账号，属正常
    submitter_tables = {"anonymous_user", "feedback", "content_hash"}
    forbidden = {"ip", "user_agent", "useragent", "account", "username", "device"}
    for table in inspector.get_table_names():
        if table not in submitter_tables:
            continue
        cols = {c["name"].lower() for c in inspector.get_columns(table)}
        hits = forbidden & cols
        assert not hits, f"表 {table} 出现疑似身份字段: {hits}"
