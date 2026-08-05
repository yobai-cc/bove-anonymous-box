"""应用配置：从 .env 读取，并提供全局常量（类型/状态/防重阈值）。"""
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    # 会话签名密钥（务必在 .env 中改为 ≥32 位随机串）
    secret_key: str = "dev-insecure-change-me"
    # 仅本地开发/测试：放行默认或低强度密钥（生产务必保持 false）
    allow_insecure_secret: bool = False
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
# 启用 HTTPS 时置 true，session/匿名 cookie 自动 Secure
    secure_cookies: bool = False
    # 开源仓库地址（页脚展示，可换为你 fork 的地址）
    repo_url: str = "https://github.com/yobai-cc/bove-anonymous-box"
    # 是否写入演示反馈；生产默认关闭，开启后会显式标记为演示数据
    seed_demo_data: bool = False


settings = Settings()

# --- 路径 ---
BASE_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = BASE_DIR / "templates"
STATIC_DIR = BASE_DIR / "static"

DATA_DIR = Path(settings.data_dir).resolve()
DATA_DIR.mkdir(parents=True, exist_ok=True)
DATABASE_PATH = DATA_DIR / "database.db"
DATABASE_URL = f"sqlite:///{DATABASE_PATH.as_posix()}"

# --- 反馈类型（默认种子；运行时由管理员在后台增删改，存 category 表）---
DEFAULT_CATEGORIES = [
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
ANOMALY_MINUTES = 15
ANOMALY_THRESHOLD = 3          # 15 分钟内 ≥3 次标记异常（在冷却与日上限内可达）
DUPLICATE_HASH_DAYS = 30       # 内容 Hash 比对窗口

# --- 高流量验证码阈值（只提升验证强度，不硬性封禁全站）---
GLOBAL_CAPTCHA_PER_MIN = 10
GLOBAL_CAPTCHA_PER_HOUR = 100

# --- 密钥强度 ---
SECRET_KEY_MIN_LEN = 32
DEFAULT_SECRET_SENTINEL = "dev-insecure-change-me"
INSECURE_SECRET_VALUES = {
    DEFAULT_SECRET_SENTINEL,
    "please-change-me-to-a-long-random-string",
}

# --- 登录限流 ---
LOGIN_MAX_ATTEMPTS = 5     # 连续失败 N 次后锁定
LOGIN_COOLDOWN_MINUTES = 5 # 当前浏览器冷却时长
PASSWORD_MIN_LEN = 8       # 改密时新密码最小长度

# --- 内容长度 ---
CONTENT_MIN = 10
CONTENT_MAX = 5000

# --- 反馈编号 ---
FEEDBACK_NO_PREFIX = "BOVE"


def validate_secret_key() -> None:
    """生产启动校验：拒绝默认/空/低强度密钥（否则可伪造管理员 session）。"""
    key = settings.secret_key or ""
    ok = (
        key not in INSECURE_SECRET_VALUES
        and len(key) >= SECRET_KEY_MIN_LEN
    )
    if ok or settings.allow_insecure_secret:
        return
    raise RuntimeError(
        "SECRET_KEY 不安全（使用了默认值或不足 "
        f"{SECRET_KEY_MIN_LEN} 位）。请生成随机密钥写入 .env，"
        '或临时设置 ALLOW_INSECURE_SECRET=true 跳过（仅限开发/测试）。'
        ' 生成：python -c "import secrets;print(secrets.token_hex(32))"'
    )
