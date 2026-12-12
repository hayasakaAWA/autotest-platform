"""全局配置。

全部路径都落在项目目录内，保证“拷贝文件夹就能跑”，不依赖系统任何位置。
"""
from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/app/core/config.py -> backend
BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="AUTOTEST_",
        env_file=str(PROJECT_ROOT / ".env"),
        extra="ignore",
    )

    app_name: str = "Python 自动化测试用例管理与批量执行平台"
    api_prefix: str = "/api"
    debug: bool = True

    # ---- 数据库 ----
    data_dir: Path = PROJECT_ROOT / "data"
    db_file: str = "autotest.duckdb"
    # DuckDB 扩展默认装到 ~/.duckdb，某些环境会因权限失败；
    # 放到项目内还能做到“离线打包，现场断网也能读 Excel”。
    extension_dir: Path = PROJECT_ROOT / ".duckdb_ext"

    # ---- 运行时目录 ----
    runtime_dir: Path = PROJECT_ROOT / "runtime"
    upload_dir: Path = PROJECT_ROOT / "uploads"
    workspace_dir: Path = PROJECT_ROOT / "runtime" / "workspace"
    report_dir: Path = PROJECT_ROOT / "runtime" / "reports"

    # ---- 认证 ----
    secret_key: str = "autotest-platform-dev-secret-change-me"
    token_expire_minutes: int = 60 * 12

    # ---- 执行引擎 ----
    # DuckDB 单文件只允许一个写进程；平台固定单进程运行，
    # 同一时刻只允许一个批次在跑，避免结果写入互相打架。
    max_concurrent_runs: int = 1
    case_timeout_seconds: int = 60
    run_timeout_seconds: int = 3600
    pytest_bin: str = ""  # 留空则用当前解释器 -m pytest

    @property
    def db_path(self) -> Path:
        return self.data_dir / self.db_file

    @property
    def db_url(self) -> str:
        # duckdb-engine 的 URL 形如 duckdb:///绝对路径
        return "duckdb:///" + str(self.db_path).replace("\\", "/")

    def ensure_dirs(self) -> None:
        for p in (
            self.data_dir,
            self.extension_dir,
            self.runtime_dir,
            self.upload_dir,
            self.workspace_dir,
            self.report_dir,
        ):
            p.mkdir(parents=True, exist_ok=True)


settings = Settings()
