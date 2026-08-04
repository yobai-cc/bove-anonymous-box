"""应用配置：从 .env 读取，并提供全局常量（类型/状态/防重阈值）。"""
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    # 会话签名密钥（务必在 .env 中改为随机串）
    secret_key: str = "dev-insecure-change-me"
    # 管理员
    admin_username: str = "admin"
    admin_password: str = ""  # 留空 -> 首次启动自动生成强密码
    # 数据目录
    data_dir: str = "./data"
    # 站点地址
    app_base_url: str = "http://feedback.bove.local"
    # 匿名 token cookie
    cookie_name: str = "bove_anonymous_token"
    # 按规格 HttpOnly=False；如更看重安全可改 True，不影响匿名性
    anon_cookie_httponly: bool = False


settings = Settings()

# --- 路径 ---
BASE_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = BASE_DIR / "templates"
STATIC_DIR = BASE_DIR / "static"

DATA_DIR = Path(settings.data_dir).resolve()
DATA_DIR.mkdir(parents=True, exist_ok=True)
DATABASE_PATH = DATA_DIR / "database.db"
DATABASE_URL = f"sqlite:///{DATABASE_PATH.as_posix()}"

# --- 反馈类型 ---
CATEGORIES = [
    "业务流程优化",
    "管理改善建议",
    "团队建设",
    "工作环境",
    "福利建议",
    "创新建议",
    "其他",
]

# --- 状态 ---
STATUS_PENDING = "pending"
STATUS_PROCESSING = "processing"
STATUS_RESOLVED = "resolved"
STATUS_CLOSED = "closed"
STATUSES = [STATUS_PENDING, STATUS_PROCESSING, STATUS_RESOLVED, STATUS_CLOSED]
STATUS_LABELS = {
    STATUS_PENDING: "待处理",
    STATUS_PROCESSING: "处理中",
    STATUS_RESOLVED: "已完成",
    STATUS_CLOSED: "已关闭",
}

# --- 防重复阈值 ---
RATE_LIMIT_MINUTES = 5
RATE_LIMIT_PER_WINDOW = 1      # 5 分钟内最多提交 1 次
RATE_LIMIT_HOURS = 24
RATE_LIMIT_PER_DAY = 5         # 24 小时最多 5 次
ANOMALY_HOURS = 1
ANOMALY_THRESHOLD = 10         # 1 小时 > 10 次标记异常
DUPLICATE_HASH_DAYS = 30       # 内容 Hash 比对窗口

# --- 内容长度 ---
CONTENT_MIN = 10
CONTENT_MAX = 5000

# --- 反馈编号 ---
FEEDBACK_NO_PREFIX = "BOVE"
