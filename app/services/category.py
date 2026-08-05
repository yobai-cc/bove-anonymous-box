"""反馈类型查询辅助。"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.category import Category


def category_names(db: Session) -> list[str]:
    """返回当前全部类型名（按 sort_order、name 排序），供表单/校验/筛选复用。"""
    return list(db.scalars(select(Category.name).order_by(Category.sort_order, Category.name)).all())
