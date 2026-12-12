"""FastAPI 应用入口。

启动：uvicorn app.main:app --port 8000   （务必单进程，见 README）
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.v1 import auth, cases, projects, runs, schedules
from app.core.config import settings
from app.db.session import init_schema
from app.engine import scheduler

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("autotest")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.ensure_dirs()
    init_schema()
    scheduler.load_all()
    logger.info("平台启动完成，数据库: %s", settings.db_path)
    yield
    scheduler.shutdown()
    logger.info("平台已停止")


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="基于 pytest 的接口自动化测试用例管理与批量执行平台",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

api = APIRouter(prefix=settings.api_prefix)
api.include_router(auth.router)
api.include_router(projects.router)
api.include_router(cases.router)
api.include_router(runs.router)
api.include_router(schedules.router)


@api.get("/health", tags=["系统"], summary="健康检查")
def health() -> dict:
    return {
        "status": "ok",
        "app": settings.app_name,
        "db": str(settings.db_path),
        "db_exists": settings.db_path.exists(),
    }


app.include_router(api)

# ---------------------------------------------------------------- 前端静态资源
# 生产/演示时把前端打包产物挂到根路径，一个端口跑完整平台；
# 开发时前端走 vite dev server，不会用到这里。
_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if _DIST.exists():
    app.mount("/assets", StaticFiles(directory=_DIST / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        candidate = _DIST / full_path
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(_DIST / "index.html")
