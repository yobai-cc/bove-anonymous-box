"""BOVE 匿名意见箱 - 安全回归测试。"""
import re
from urllib.parse import parse_qs, urlparse

import pytest

HTML = {"Accept": "text/html"}
VALID = {"category": "工作环境", "title": "空调", "content": "办公区空调制冷效果不佳，希望安排检修。"}
FEEDBACK_NO_RE = re.compile(r"BOVE-\d{8}-(\d{6})")


def _q(location):
    return parse_qs(urlparse(location).query)


def _no(location):
    return _q(location)["no"][0]


def _key(location):
    return _q(location)["k"][0]


def _login(client):
    r = client.post(
        "/admin/login",
        data={"username": "admin", "password": "testpass123", "next": ""},
        headers=HTML,
    )
    assert r.status_code == 303


# ---------- #1 编号不可枚举 ----------

def test_enumeration_by_number_blocked(client):
    loc = client.post("/submit", data=VALID, headers=HTML).headers["location"]
    no = _no(loc)
    # 仅凭编号（枚举）查询 → 查不到
    r = client.post("/query", data={"k": no}, headers=HTML)
    assert "未找到" in r.text


# ---------- #2 删除后编号仍递增 ----------

def test_number_survives_delete(client):
    from fastapi.testclient import TestClient
    from app.main import app

    def _fresh_no(content):
        c = TestClient(app, follow_redirects=False)  # 新 cookie => 新匿名用户，避开 per-user 限频
        return _no(c.post("/submit", data={**VALID, "content": content}, headers=HTML).headers["location"])

    seqs = []
    for i in range(3):
        no = _fresh_no(f"第{i}条独立内容，长度足够独一无二{i}号")
        seqs.append(int(FEEDBACK_NO_RE.search(no).group(1)))
    _login(client)
    listing = client.get("/admin/feedback", headers=HTML).text
    fid = int(re.search(r"/admin/feedback/(\d+)", listing).group(1))
    client.post(f"/admin/feedback/{fid}/delete", data={}, headers=HTML)

    no4 = _fresh_no("第四条独立内容，长度足够独一无二四号")
    s4 = int(FEEDBACK_NO_RE.search(no4).group(1))
    # 计数表单调递增：删号后再提交 = 上一条 + 1，不回退、不重用被删号
    assert s4 == seqs[-1] + 1


# ---------- #3 默认/弱密钥拒绝 ----------

def test_secret_key_validation():
    from app.config import settings, validate_secret_key

    orig_key, orig_allow = settings.secret_key, settings.allow_insecure_secret
    try:
        settings.allow_insecure_secret = False
        settings.secret_key = "dev-insecure-change-me"
        with pytest.raises(RuntimeError):
            validate_secret_key()
        settings.secret_key = "short"
        with pytest.raises(RuntimeError):
            validate_secret_key()
        settings.secret_key = "please-change-me-to-a-long-random-string"
        with pytest.raises(RuntimeError):
            validate_secret_key()
        settings.secret_key = "x" * 40
        validate_secret_key()  # 强密钥放行
        settings.allow_insecure_secret = True
        settings.secret_key = "dev-insecure-change-me"
        validate_secret_key()  # 显式放行
    finally:
        settings.secret_key = orig_key
        settings.allow_insecure_secret = orig_allow


# ---------- #4 验证码不向客户端泄露明文 ----------

def test_captcha_no_plaintext():
    from app.services import captcha as cap

    session = {}
    question = cap.issue_captcha(session)
    assert "captcha_answer" not in session
    assert "captcha_question" not in session
    assert "captcha_nonce" in session and "captcha_tag" in session

    a, b = (int(x) for x in question.split("+"))
    assert cap.verify_captcha(session, str(a + b)) is True
    assert cap.verify_captcha(session, str(a + b + 1)) is False
    assert cap.verify_captcha({}, str(a + b)) is False  # 未签发


# ---------- #7 高流量升级验证，不封禁全站 ----------

def test_global_pressure_requires_captcha_but_allows_submit(client):
    from datetime import datetime

    from app.config import GLOBAL_CAPTCHA_PER_MIN
    from app.database import SessionLocal
    from app.models.feedback import Feedback
    from app.models.user import AnonymousUser
    import secrets as _s

    db = SessionLocal()
    anon = AnonymousUser(token_hash="g" * 64, submit_count=0)
    db.add(anon)
    db.flush()
    now = datetime.utcnow()
    for i in range(GLOBAL_CAPTCHA_PER_MIN):
        db.add(
            Feedback(
                feedback_no=f"BOVE-G-{i:06d}",
                query_token=_s.token_hex(8),
                anonymous_user_id=anon.id,
                category="其他",
                content="x" * 12,
                created_at=now,
            )
        )
    db.commit()
    db.close()

    r = client.post("/submit", data={**VALID, "content": "全新内容用于高流量验证测试" + "x" * 20}, headers=HTML)
    assert r.status_code == 200
    assert "当前提交较集中" in r.text

    match = re.search(r"请计算\s*<[^>]+>(\d+)\s*\+\s*(\d+)", r.text)
    assert match
    answer = str(int(match.group(1)) + int(match.group(2)))
    allowed = client.post(
        "/submit",
        data={**VALID, "content": "全新内容用于高流量验证测试" + "x" * 20, "captcha": answer},
        headers=HTML,
    )
    assert allowed.status_code == 303


# ---------- #7 GET 不再创建匿名行 ----------

def test_get_does_not_create_anon_user(client):
    from app.database import SessionLocal
    from app.models.user import AnonymousUser

    db = SessionLocal()
    before = db.query(AnonymousUser).count()
    db.close()

    client.get("/")
    client.get("/wall")

    db = SessionLocal()
    after = db.query(AnonymousUser).count()
    db.close()
    assert after == before  # GET 不新增匿名用户行（种子会预置一个演示用户，作为基线）


# ---------- #8 CSRF：错误 Origin 被拒 ----------

def test_admin_csrf_wrong_origin(client):
    _login(client)
    client.post("/submit", data=VALID, headers=HTML)
    listing = client.get("/admin/feedback", headers=HTML).text
    fid = int(re.search(r"/admin/feedback/(\d+)", listing).group(1))

    r = client.post(
        f"/admin/feedback/{fid}/status",
        data={"status": "resolved"},
        headers={**HTML, "Origin": "http://evil.example"},
    )
    assert r.status_code == 403


def test_admin_csrf_same_origin_ok(client):
    _login(client)
    client.post("/submit", data=VALID, headers=HTML)
    listing = client.get("/admin/feedback", headers=HTML).text
    fid = int(re.search(r"/admin/feedback/(\d+)", listing).group(1))

    r = client.post(
        f"/admin/feedback/{fid}/status",
        data={"status": "resolved"},
        headers={**HTML, "Origin": "http://testserver"},
    )
    assert r.status_code == 303


# ---------- 观察项：登录限流 ----------

def test_login_cooldown_does_not_lock_account_globally(client):
    from fastapi.testclient import TestClient
    from app.main import app

    for _ in range(5):
        r = client.post(
            "/admin/login",
            data={"username": "admin", "password": "wrong", "next": ""},
            headers=HTML,
        )
        assert r.status_code == 200
    # 当前浏览器进入冷却
    r = client.post(
        "/admin/login",
        data={"username": "admin", "password": "testpass123", "next": ""},
        headers=HTML,
    )
    assert r.status_code == 200
    assert "当前浏览器尝试过多" in r.text

    # 新浏览器使用正确密码仍可登录，攻击者不能锁死共享管理员账号
    with TestClient(app, follow_redirects=False) as fresh:
        ok = fresh.post(
            "/admin/login",
            data={"username": "admin", "password": "testpass123", "next": ""},
            headers=HTML,
        )
        assert ok.status_code == 303


# ---------- 观察项：后台改密 ----------

def test_password_change(client):
    _login(client)
    r = client.post(
        "/admin/password",
        data={"old_password": "testpass123", "new_password": "newpass8", "confirm": "newpass8"},
        headers=HTML,
    )
    assert r.status_code == 200
    assert "密码已更新" in r.text

    client.get("/admin/logout", headers=HTML)
    # 旧密码失败
    r = client.post(
        "/admin/login",
        data={"username": "admin", "password": "testpass123", "next": ""},
        headers=HTML,
    )
    assert "用户名或密码错误" in r.text
    # 新密码成功
    r = client.post(
        "/admin/login",
        data={"username": "admin", "password": "newpass8", "next": ""},
        headers=HTML,
    )
    assert r.status_code == 303


def test_password_change_revokes_other_sessions(client):
    from fastapi.testclient import TestClient
    from app.main import app

    _login(client)
    with TestClient(app, follow_redirects=False) as other:
        _login(other)
        changed = client.post(
            "/admin/password",
            data={"old_password": "testpass123", "new_password": "newpass8", "confirm": "newpass8"},
            headers=HTML,
        )
        assert "密码已更新" in changed.text
        assert client.get("/admin", headers=HTML).status_code == 200
        stale = other.get("/admin", headers=HTML)
        assert stale.status_code == 303
        assert "/admin/login" in stale.headers["location"]


def test_password_change_validates(client):
    _login(client)
    # 原密码错误
    r = client.post(
        "/admin/password",
        data={"old_password": "wrong", "new_password": "newpass8", "confirm": "newpass8"},
        headers=HTML,
    )
    assert "原密码错误" in r.text
    # 新密码过短
    r = client.post(
        "/admin/password",
        data={"old_password": "testpass123", "new_password": "123", "confirm": "123"},
        headers=HTML,
    )
    assert "至少" in r.text
    # 两次不一致
    r = client.post(
        "/admin/password",
        data={"old_password": "testpass123", "new_password": "newpass8", "confirm": "mismatch9"},
        headers=HTML,
    )
    assert "不一致" in r.text
