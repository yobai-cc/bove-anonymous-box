# 部署与更新说明

> 面向运维人员。代码根目录即项目目录（含 `app/`、`Dockerfile`、`docker-compose.yml`、`nginx/`、`.env.example`）。
> `bove-anonymous-box` 只是镜像/容器名，不是磁盘文件夹；部署目录叫什么均可。

---

## 一、首次部署

### 1. 拿到代码包

在开发机（项目根目录）执行，生成干净部署包（只含源文件，不含 `data/`、`.env`、`.venv`）：

```bash
cd <项目根目录>
git archive --format=tar.gz -o ../bove-anonymous-box.tar.gz HEAD
```

把 `bove-anonymous-box.tar.gz` 传到内网服务器（U 盘 / scp / 共享均可）。

### 2. 服务器解压

```bash
mkdir -p /opt/bove-anonymous-box
tar xzf bove-anonymous-box.tar.gz -C /opt/bove-anonymous-box
cd /opt/bove-anonymous-box
```

### 3. 配置 `.env`

```bash
cp .env.example .env
python3 -c "import secrets;print(secrets.token_hex(32))"   # 生成强密钥
```

编辑 `.env`，至少设置：

```ini
SECRET_KEY=<上面生成的 64 位随机串>   # 必须 ≥32 位，否则启动拒绝
ADMIN_USERNAME=admin
ADMIN_PASSWORD=<你的强密码>           # 留空则首启自动生成，写入 data/admin_password.txt
SECURE_COOKIES=false                  # 启用 HTTPS 后改 true
```

### 4. 构建并启动

```bash
docker compose up -d --build
```

### 5. 访问与初始密码

- 员工：`http://<服务器IP>`
- 管理员：`http://<服务器IP>/admin`
- 密码：`.env` 中设置的；若留空则 `cat data/admin_password.txt`。
- **登录后立即到「改密」修改初始密码**（改密成功会自动删除 `data/admin_password.txt`）。

---

## 二、更新（代码迭代后）

> 当前版本尚未正式上线，采用全新 schema，不维护旧数据库兼容层。首次正式部署前请使用空的 `data/`；
> 正式上线后如再调整模型，应先引入 Alembic 等版本化迁移，再执行生产更新。

### ⚠️ 本次升级：DB schema 变更（破坏性，需一次性处理）

本次版本新增 `feedback.is_demo`、`admin_user.session_version` 等列，且未带自动迁移。
**已部署的旧库直接升级会在访问后台/提交时报错**。一次性处理步骤：

```bash
cd /opt/bove-anonymous-box
docker compose down
cp data/database.db "data/database.db.bak-$(date +%F)"   # 备份（若已有真实反馈，务必先备份）
rm -f data/database.db                                    # 删除旧库，应用会按新 schema 重建
tar xzf bove-anonymous-box.tar.gz                         # 解压覆盖新代码
docker compose up -d --build
```

- 若旧库里**已有需保留的真实反馈**：先停止升级，单独处理迁移（例如手工 `ALTER TABLE`），**不要直接删库**。
- 若只是最初部署、还没收真实数据：直接删库重建即可，无数据损失。
- 重建后管理员账号仍按 `.env` 的 `ADMIN_USERNAME/ADMIN_PASSWORD` 自动创建。

### 1. 开发机：重新打包

本地改完代码并 `git commit` 后：

```bash
cd <项目根目录>
git archive --format=tar.gz -o ../bove-anonymous-box.tar.gz HEAD
```

> 建议同时保留一份带日期的旧包以便回滚：
> `cp ../bove-anonymous-box.tar.gz ../bove-anonymous-box.$(date +%F).tar.gz`

把新包传到服务器。

### 2. 服务器：解压覆盖代码

```bash
cd /opt/bove-anonymous-box
tar xzf bove-anonymous-box.tar.gz     # 仅覆盖 app/、Dockerfile、nginx/ 等代码文件
```

包内**不含** `.env`、`data/database.db`、`.venv`。尚未上线的开发环境若模型发生变化，
请备份后删除开发用 `data/database.db`，让应用按最新模型重新创建。

### 3. 重建并重启

```bash
docker compose up -d --build
```

- `--build` 会用新代码重建 app 镜像；`requirements.txt` 变化时自动重装依赖，未变则命中缓存秒过。
- 数据库卷 `./data` 原地保留。

### 4. 验证

```bash
docker compose logs --tail=50 app     # 检查启动日志（密钥校验、建表、无报错）
curl http://localhost/health          # {"status":"ok"}
```

浏览器确认功能正常即完成。

> 说明：只要 `.env` 的 `SECRET_KEY` 没变，旧登录 session 仍有效；若顺手换了密钥，所有人需重新登录（匿名提交不受影响）。

### 5. 清理旧镜像（可选，定期一次）

```bash
docker image prune -f
```

---

## 三、回滚

万一新版本有问题：

1. 保留过旧包（如 `bove-anonymous-box.<日期>.tar.gz`）。
2. 回滚前先备份数据库：`cp data/database.db data/database.db.bak`。
3. 解压旧包 + 重建：

   ```bash
   cd /opt/bove-anonymous-box
   tar xzf ../bove-anonymous-box.<日期>.tar.gz
   docker compose up -d --build
   ```

代码与数据库 schema 必须配套回滚；在正式引入版本化迁移前，请同时还原对应版本的数据库备份。

---

## 四、日常运维

```bash
docker compose logs -f app            # 实时日志（访问日志已关，仅错误）
docker compose restart app            # 改 .env 后重启生效
docker compose down                   # 停止服务
docker compose ps                     # 查看容器状态
cp data/database.db data/backup-$(date +%F).db    # 备份（直接拷 SQLite 文件）
```

---

## 五、启用 HTTPS（推荐）

内网默认 HTTP。如需对后台登录加密：

1. 在 nginx 配置 443 + 证书（自签或内部 CA）。
2. `.env` 设 `SECURE_COOKIES=true`（session 与匿名 cookie 自动 `Secure`）。
3. 加 HSTS：nginx 增加 `add_header Strict-Transport-Security "max-age=31536000" always;`。
4. `docker compose up -d --build` 生效。

---

## 附：用 git 更新（若服务器用 git 而非拷包）

```bash
cd /opt/bove-anonymous-box
git pull
docker compose up -d --build
```
