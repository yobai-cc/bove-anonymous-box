"""汇总导入所有模型，确保 Base.metadata.create_all 能发现全部表。"""
from app.models.admin import AdminUser
from app.models.feedback import ContentHash, Feedback, FeedbackAI, FeedbackSeq
from app.models.log import FeedbackLog
from app.models.user import AnonymousUser

__all__ = [
    "AnonymousUser",
    "AdminUser",
    "Feedback",
    "ContentHash",
    "FeedbackLog",
    "FeedbackAI",
    "FeedbackSeq",
]
