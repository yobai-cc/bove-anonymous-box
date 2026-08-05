"""轻量数学验证码：服务端只保存 nonce + HMAC(answer)，绝不向客户端暴露明文答案或题目。

客户端 session（仅签名、未加密）只存 captcha_nonce 与 captcha_tag；
题目由调用方渲染到模板上下文，不进 cookie。
触发条件由 duplicate 模块决定（异常频次或此前被拒）。
"""
import hmac
import random
import secrets
from hashlib import sha256

from app.config import settings


def _tag(nonce: str, answer: str) -> str:
    msg = f"{nonce}:{answer}".encode("utf-8")
    return hmac.new(settings.secret_key.encode("utf-8"), msg, sha256).hexdigest()


def issue_captcha(session) -> str:
    """生成题目，写入 nonce+tag 到 session，返回题目字符串（由模板渲染）。"""
    a = random.randint(1, 9)
    b = random.randint(1, 9)
    answer = str(a + b)
    nonce = secrets.token_hex(8)
    session["captcha_nonce"] = nonce
    session["captcha_tag"] = _tag(nonce, answer)
    session["captcha_required"] = True
    return f"{a} + {b}"


def verify_captcha(session, user_answer) -> bool:
    nonce = session.get("captcha_nonce")
    tag = session.get("captcha_tag")
    if not nonce or not tag or user_answer in (None, ""):
        return False
    expected = _tag(nonce, str(user_answer).strip())
    return hmac.compare_digest(expected, str(tag))


def clear_captcha(session) -> None:
    for key in ("captcha_nonce", "captcha_tag", "captcha_required"):
        session.pop(key, None)
