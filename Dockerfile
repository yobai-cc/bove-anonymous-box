FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# 依赖单独一层，利用缓存
COPY requirements.txt .
RUN pip install -r requirements.txt

# 应用代码
COPY app ./app

# 数据目录（运行时由 compose 挂载卷覆盖）
RUN mkdir -p /app/data

EXPOSE 8000

# --no-access-log：不记录访问日志（含来源信息），强化匿名性
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
