"""DuckDB 会话管理。

DuckDB 是嵌入式单写者数据库，这里做了三件事保证它不会报文件锁冲突：

1. 全局只有一个 SQLAlchemy Engine，统一管理连接；
2. 所有 Session 的取用都被同一个可重入锁串行化（单进程内排队，永不并发写）；
3. 连接用 NullPool，每次在调用线程里新建连接，规避跨线程复用同一个
   DuckDB connection 带来的线程亲和性问题。
"""
from __future__ import annotations

import logging
import threading
from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.db.models import Base

logger = logging.getLogger(__name__)

# 全库串行锁：读和写共用。
# 对 DuckDB 这种嵌入式 OLAP 库，串行化换取的是“永不冲突”，
# 教学/毕设场景的并发量完全承受得起。
_DB_LOCK = threading.RLock()

_engine = None
_SessionLocal: sessionmaker | None = None


def get_engine():
    global _engine
    if _engine is None:
        settings.ensure_dirs()
        _engine = create_engine(
            settings.db_url,
            poolclass=NullPool,
            future=True,
            connect_args={
                "config": {
                    "extension_directory": str(settings.extension_dir).replace("\\", "/"),
                    "threads": 2,
                }
            },
        )
        logger.info("DuckDB 已连接: %s", settings.db_path)
    return _engine


def get_sessionmaker() -> sessionmaker:
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(
            bind=get_engine(), autoflush=False, expire_on_commit=False, future=True
        )
    return _SessionLocal


@contextmanager
def db_session(write: bool = False) -> Iterator[Session]:
    """取一个 Session。write=True 时提交/回滚由这里统一负责。"""
    with _DB_LOCK:
        session = get_sessionmaker()()
        try:
            yield session
            if write:
                session.commit()
        except Exception:
            if write:
                session.rollback()
            raise
        finally:
            session.close()


@contextmanager
def db_write() -> Iterator[Session]:
    with db_session(write=True) as s:
        yield s


def init_schema() -> None:
    """幂等建表 + 预置管理员账号。"""
    settings.ensure_dirs()
    with _DB_LOCK:
        engine = get_engine()
        Base.metadata.create_all(engine)
        _bootstrap_admin()


def _bootstrap_admin() -> None:
    from app.core.security import hash_password
    from app.db.models import User

    with db_session(write=True) as s:
        exists = s.query(User).filter(User.username == "admin").first()
        if exists:
            return
        s.add(User(username="admin", password_hash=hash_password("admin123"),
                   real_name="系统管理员", role="admin"))
        s.add(User(username="tester", password_hash=hash_password("tester123"),
                   real_name="测试工程师", role="tester"))
        logger.info("已创建默认账号 admin/admin123, tester/tester123")


def checkpoint() -> None:
    """把 WAL 落盘。备份时直接拷贝 .duckdb 文件前建议先调一次。"""
    with _DB_LOCK:
        with get_engine().connect() as conn:
            conn.execute(text("CHECKPOINT"))
