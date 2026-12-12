# ---------- 构建阶段：把 React 前端打成静态产物 ----------
FROM node:22-alpine AS frontend
WORKDIR /build

# 先只拷依赖清单，利用镜像层缓存：源码改动不会导致重新装依赖
COPY frontend/package.json ./
RUN npm install --no-audit --no-fund

COPY frontend/ ./
RUN npm run build


# ---------- 运行阶段：Python + 后端 + 前端产物 ----------
FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app/backend \
    TZ=Asia/Shanghai

WORKDIR /app

# 依赖单独一层，改代码不用重装依赖
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# 后端、脚本、容器入口
COPY backend/ ./backend/
COPY scripts/ ./scripts/
COPY docker/ ./docker/

# 前端构建产物：main.py 按 <项目根>/frontend/dist 查找，位置不能变
COPY --from=frontend /build/dist ./frontend/dist

# 数据目录（compose 里会挂卷覆盖，这里先建好保证目录存在）
RUN mkdir -p /app/data /app/uploads /app/runtime /app/.duckdb_ext

EXPOSE 8000

# 注意：必须单进程。DuckDB 是单写者数据库，多 worker 会争抢文件锁。
# 用 python 脚本做入口而不是 sh，避开 Windows 下 CRLF 换行问题。
CMD ["python", "docker/entrypoint.py"]
