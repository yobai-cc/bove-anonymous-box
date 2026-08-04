# BOVE 匿名意见箱

面向公司内部的**匿名**意见反馈与闭环管理平台。不记录任何身份信息（姓名 / 账号 / IP / 设备），仅以匿名 token 区分会话，配套四级防刷屏策略与管理后台。

- 后端：Python 3.12 · FastAPI · SQLAlchemy
- 数据库：SQLite（已为未来迁移 PostgreSQL 预留）
- 前端：Jinja2 + Bootstrap 5（本地托管，离线可用）
- 部署：Docker Compose（app + nginx）

---

## 一、快速部署（Docker）

> 需要部署服务器已安装 Docker 与 Docker Compose。

```bash
# 1. 克隆 / 拷贝项目到服务器
cd bove-anonymous-box

# 2. 准备环境变量
cp .env.example .env
#   编辑 .env：
#   - SECRET_KEY         改为随机长串（生成：python -c "import secrets;print(secrets.token_hex(32))"）
#   - ADMIN_USERNAME     管理员用户名（默认 admin）
#   - ADMIN_PASSWORD     留空则首次启动自动生成强密码（见下方）

# 3. 构建并启动
docker compose up -d --build
```

启动后：

| 角色 | 地址 |
|------|------|
| 员工 | http://feedback.bove.local （或服务器 IP） |
| 管理员 | http://feedback.bove.local/admin |

> 停止：`docker compose down`　·　查看日志：`docker compose logs -f app`

### 内网域名（可选）

若希望使用 `feedback.bove.local`，在内网 DNS 或员工机器的 `hosts` 中添加：

```
<服务器IP>  feedback.bove.local
```

未配置域名时，直接用服务器 IP 访问同样可用（nginx 已接受任意主机名）。

### 初始管理员密码

- 若 `.env` 中设置了 `ADMIN_PASSWORD`，则以该值登录。
- 若留空，应用**首次启动**会自动生成强随机密码，写入挂载卷内的 `data/admin_password.txt`：

```bash
cat data/admin_password.txt
# 或在容器内：
docker compose exec app cat /app/data/admin_password.txt
```

> 请登录后台后尽快修改密码（重新设置 `ADMIN_PASSWORD` 后需删除现有 `admin_user` 记录或换用户名才会重建）。

---

## 二、本地开发（无 Docker）

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate   |  Linux: source .venv/bin/activate
pip install -r requirements.txt

# 可选：复制并编辑 .env
cp .env.example .env

# 启动开发服务器
uvicorn app.main:app --reload --port 8000
```

访问 http://127.0.0.1:8000 ，接口文档已关闭（可通过去除 `main.py` 中的 `docs_url=None` 重新开启）。

---

## 三、运行测试

```bash
pip install -r requirements.txt pytest httpx
pytest -q
```

覆盖：匿名提交、反馈编号格式、5 分钟限频、跨用户内容查重、编号查询、管理员登录/回复/状态流转，以及**匿名性核验**（提交相关表不得包含 IP/UA/账号等字段）。

---

## 四、功能与机制

### 员工端
- `/` 匿名提交（类型 / 标题 / 内容 10~5000 字 / 是否需回复）
- 提交成功获得反馈编号 `BOVE-YYYYMMDD-NNNNNN`
- `/query` 凭编号查询状态与管理员回复

### 匿名机制
- 浏览器保存匿名 cookie `bove_anonymous_token`（256-bit 随机 token，365 天）
- 数据库**只存** `SHA256(token)`，绝不存原 token / IP / UA / 账号

### 四级防刷屏
1. **token 限频**：同一匿名用户 5 分钟内最多 1 次、24 小时最多 5 次
2. **内容查重**：标题+内容规范化后哈希，命中近 30 天相同内容则拦截
3. **异常检测**：1 小时内 >10 次标记 `suspicious`
4. **验证码**：触发异常或被拒后，下一次提交需通过轻量数学验证码

### 管理后台（`/admin`）
- 仪表盘统计（今日 / 待处理 / 处理中 / 已完成 / 异常）
- 列表筛选（状态、类型、关键词、仅看精选）与分页
- 详情：改状态、回复、**加入/取消精选**、删除（带操作历史日志）

### 精选大屏（亮点）
- 管理员可将高质量反馈「加入精选」
- **首页**「精选反馈」轮播：公开展示精选意见 + 管理员回复
- **全屏大屏** [`/wall`](http://feedback.bove.local/wall)：深色全屏轮播 + 时钟，适合办公室电视展示，每 5 分钟自动刷新拉取新精选

---

## 五、安全说明

- nginx `access_log off`，且**不转发** `X-Forwarded-For` 等可识别头。
- uvicorn 启动带 `--no-access-log`，不记录访问日志。
- 数据库无任何提交者身份字段（`anonymous_user` 仅存 token 哈希）。
- 后台全部需登录，密码 bcrypt 存储；`SECRET_KEY` 用于签名会话，务必保密。

---

## 六、数据与备份

- 全部数据保存在 `data/` 目录（SQLite `database.db`）。
- 备份：直接拷贝 `data/database.db` 即可（建议停机或使用 SQLite 在线备份）。

---

## 七、后续扩展（V2 预留）

- 迁移到 PostgreSQL（建表改用 Alembic 迁移）。
- 接入 AI：已预留 `feedback_ai` 表（分类 / 摘要 / 情感 / 优先级 / 向量），可在此基础上实现自动分类、自动周报等。

---

## 目录结构

```
app/            FastAPI 应用（config / database / models / routers / services / templates / static）
data/           SQLite 与初始密码（运行时卷挂载）
nginx/          nginx 反向代理配置（access_log off）
tests/          pytest 测试
Dockerfile / docker-compose.yml / .env.example
```
