"""轻量数学验证码：题目与答案存签名 session，无图片、无第三方依赖。

触发条件由 duplicate 模块决定（异常频次或此前被拒）。
"""
import random


def generate_captcha(session) -> str:
    a = random.randint(1, 9)
    b = random.randint(1, 9)
    session["captcha_question"] = f"{a} + {b}"
    session["captcha_answer"] = str(a + b)
    session["captcha_required"] = True
    return session["captcha_question"]


def verify_captcha(session, user_answer) -> bool:
    expected = session.get("captcha_answer")
    if expected is None or user_answer in (None, ""):
        return False
    return str(user_answer).strip() == str(expected)


def clear_captcha(session) -> None:
    for key in ("captcha_question", "captcha_answer", "captcha_required"):
        session.pop(key, None)
