"""表单校验辅助（HTML 场景，返回友好错误信息而非 422）。"""
from app.config import CONTENT_MAX, CONTENT_MIN


def validate_submission(category: str, title: str, content: str, categories: list[str]) -> str | None:
    """返回错误信息字符串；None 表示通过。categories 为当前允许的类型名集合。"""
    if category not in categories:
        return "请选择有效的反馈类型"
    content = content or ""
    if len(content.strip()) < CONTENT_MIN:
        return f"反馈内容至少 {CONTENT_MIN} 个字符"
    if len(content) > CONTENT_MAX:
        return f"反馈内容不能超过 {CONTENT_MAX} 个字符"
    if len(title) > 200:
        return "标题过长（最多 200 字符）"
    return None
