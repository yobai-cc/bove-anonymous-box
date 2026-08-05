"""测试配置：用临时目录作数据目录、固定管理员凭据，并在每个用例前重置数据库。"""
import os

import pytest


@pytest.fixture(scope="session", autouse=True)
def _configure_env(tmp_path_factory):
    data_dir = tmp_path_factory.mktemp("bove_data")
    # 必须在首次导入 app 之前设置，供 pydantic-settings 读取
    os.environ["DATA_DIR"] = str(data_dir)
    os.environ.setdefault("SECRET_KEY", "test-secret-key-0123456789")
    os.environ.setdefault("ALLOW_INSECURE_SECRET", "true")  # 测试放行弱密钥校验
    os.environ.setdefault("ADMIN_USERNAME", "admin")
    os.environ.setdefault("ADMIN_PASSWORD", "testpass123")
    yield


@pytest.fixture()
def client():
    from app import models  # noqa: F401  注册所有模型
    from app.database import Base, engine
    from app.main import app
    from fastapi.testclient import TestClient

    Base.metadata.drop_all(bind=engine)
    with TestClient(app, follow_redirects=False) as c:  # 进入时触发 lifespan：建表 + 创建管理员
        yield c
