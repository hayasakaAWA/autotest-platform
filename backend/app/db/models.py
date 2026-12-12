"""ORM 模型。

设计取舍（要写进论文的“数据库设计”章节）：

1. 不建物理外键。DuckDB 是 OLAP 定位，外键约束对分析型查询没有收益，
   反而在批量插入时带来顺序依赖。关联由应用层保证，ER 图上照常标注。
2. JSON 结构一律存 TEXT。DuckDB 有原生 JSON 类型，但跨 ORM 方言不够稳定，
   存文本 + 应用层序列化最稳，也方便直接 grep 排查。
3. 主键用 DuckDB 的 Sequence 显式自增。duckdb-engine 不支持 SERIAL，
   必须显式声明 Sequence，否则建表会失败。
"""
from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, Double, Integer, Sequence, String, Text
from sqlalchemy.orm import declarative_base

Base = declarative_base()


def seq(table: str) -> Sequence:
    """DuckDB 自增主键所需的显式序列。"""
    return Sequence(f"{table}_id_seq")


def now() -> datetime:
    return datetime.now()


def dumps(value) -> str | None:
    if value is None:
        return None
    return json.dumps(value, ensure_ascii=False)


def loads(text_: str | None, default=None):
    if not text_:
        return default
    try:
        return json.loads(text_)
    except (TypeError, ValueError):
        return default


# --------------------------------------------------------------------------
# 用户与项目
# --------------------------------------------------------------------------
class User(Base):
    __tablename__ = "sys_user"

    id = Column(Integer, seq("sys_user"), primary_key=True)
    username = Column(String(64), nullable=False)
    password_hash = Column(String(256), nullable=False)
    real_name = Column(String(64), default="")
    role = Column(String(32), default="tester")  # admin / tester / guest
    enabled = Column(Boolean, default=True)
    created_at = Column(DateTime, default=now)


class Project(Base):
    __tablename__ = "project"

    id = Column(Integer, seq("project"), primary_key=True)
    name = Column(String(128), nullable=False)
    code = Column(String(64), default="")
    description = Column(Text, default="")
    owner_id = Column(Integer, default=0)
    created_at = Column(DateTime, default=now)


class Module(Base):
    """用例目录树，parent_id=0 表示根节点。"""

    __tablename__ = "module"

    id = Column(Integer, seq("module"), primary_key=True)
    project_id = Column(Integer, nullable=False)
    parent_id = Column(Integer, default=0)
    name = Column(String(128), nullable=False)
    sort = Column(Integer, default=0)
    created_at = Column(DateTime, default=now)


# --------------------------------------------------------------------------
# 环境与变量
# --------------------------------------------------------------------------
class Environment(Base):
    __tablename__ = "environment"

    id = Column(Integer, seq("environment"), primary_key=True)
    project_id = Column(Integer, nullable=False)
    name = Column(String(64), nullable=False)  # 测试环境 / 预发环境
    base_url = Column(String(512), default="")
    headers = Column(Text, default="{}")  # 全局请求头 JSON
    variables = Column(Text, default="{}")  # 环境变量 JSON
    is_default = Column(Boolean, default=False)
    created_at = Column(DateTime, default=now)

    @property
    def headers_dict(self) -> dict:
        return loads(self.headers, {}) or {}

    @property
    def variables_dict(self) -> dict:
        return loads(self.variables, {}) or {}


# --------------------------------------------------------------------------
# 数据集：直接挂 Excel / CSV
# --------------------------------------------------------------------------
class Dataset(Base):
    """数据集。

    source_type:
      - excel   本地 .xlsx（DuckDB excel 扩展直接读，零导入）
      - csv     本地 .csv
      - table   库内表 / 视图
    """

    __tablename__ = "dataset"

    id = Column(Integer, seq("dataset"), primary_key=True)
    project_id = Column(Integer, nullable=False)
    name = Column(String(128), nullable=False)
    source_type = Column(String(16), default="excel")
    file_path = Column(String(512), default="")  # 相对 uploads 的路径
    sheet = Column(String(128), default="")  # Excel 的 sheet 名
    sql_text = Column(Text, default="")  # 自定义 SQL
    remark = Column(Text, default="")
    created_at = Column(DateTime, default=now)


# --------------------------------------------------------------------------
# 用例
# --------------------------------------------------------------------------
class TestCase(Base):
    """接口用例。

    request / assertions / extracts 都是 JSON 文本，执行时由渲染器翻译成 pytest 代码。
    """

    __tablename__ = "test_case"

    id = Column(Integer, seq("test_case"), primary_key=True)
    project_id = Column(Integer, nullable=False)
    module_id = Column(Integer, default=0)
    name = Column(String(200), nullable=False)
    description = Column(Text, default="")

    method = Column(String(10), default="GET")
    path = Column(String(1024), default="/")
    headers = Column(Text, default="{}")
    query = Column(Text, default="{}")
    body = Column(Text, default="")  # JSON 文本或原始字符串
    body_type = Column(String(16), default="json")  # json / form / raw / none

    assertions = Column(Text, default="[]")
    extracts = Column(Text, default="[]")
    setup_sql = Column(Text, default="")

    dataset_id = Column(Integer, default=0)  # >0 表示数据驱动
    priority = Column(String(8), default="P2")
    tags = Column(String(256), default="")
    enabled = Column(Boolean, default=True)

    created_by = Column(Integer, default=0)
    created_at = Column(DateTime, default=now)
    updated_at = Column(DateTime, default=now)

    @property
    def headers_dict(self) -> dict:
        return loads(self.headers, {}) or {}

    @property
    def query_dict(self) -> dict:
        return loads(self.query, {}) or {}

    @property
    def assertions_list(self) -> list:
        return loads(self.assertions, []) or []

    @property
    def extracts_list(self) -> list:
        return loads(self.extracts, []) or []


# --------------------------------------------------------------------------
# 套件 / 测试计划
# --------------------------------------------------------------------------
class Suite(Base):
    __tablename__ = "suite"

    id = Column(Integer, seq("suite"), primary_key=True)
    project_id = Column(Integer, nullable=False)
    name = Column(String(128), nullable=False)
    description = Column(Text, default="")
    created_at = Column(DateTime, default=now)


class SuiteCase(Base):
    __tablename__ = "suite_case"

    id = Column(Integer, seq("suite_case"), primary_key=True)
    suite_id = Column(Integer, nullable=False)
    case_id = Column(Integer, nullable=False)
    sort = Column(Integer, default=0)


# --------------------------------------------------------------------------
# 执行批次与结果
# --------------------------------------------------------------------------
class Run(Base):
    """一次批量执行。

    status: pending / running / passed / failed / error / canceled
    """

    __tablename__ = "run"

    id = Column(Integer, seq("run"), primary_key=True)
    project_id = Column(Integer, nullable=False)
    suite_id = Column(Integer, default=0)
    environment_id = Column(Integer, default=0)
    name = Column(String(200), default="")
    trigger_type = Column(String(16), default="manual")  # manual / schedule / api
    status = Column(String(16), default="pending")

    total = Column(Integer, default=0)
    passed = Column(Integer, default=0)
    failed = Column(Integer, default=0)
    skipped = Column(Integer, default=0)
    duration = Column(Double, default=0.0)

    operator_id = Column(Integer, default=0)
    case_ids = Column(Text, default="[]")  # 本次执行的用例 id 列表
    snapshot = Column(Text, default="{}")  # 执行时的用例快照，便于回溯

    log_file = Column(String(512), default="")
    error = Column(Text, default="")
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=now)


class RunCase(Base):
    """单条用例的执行结果。"""

    __tablename__ = "run_case"

    id = Column(Integer, seq("run_case"), primary_key=True)
    run_id = Column(Integer, nullable=False)
    case_id = Column(Integer, default=0)
    case_name = Column(String(200), default="")
    module_name = Column(String(128), default="")
    status = Column(String(16), default="pending")  # passed / failed / skipped / error

    method = Column(String(10), default="")
    url = Column(String(1024), default="")
    request = Column(Text, default="")
    response = Column(Text, default="")
    assertions = Column(Text, default="[]")
    error = Column(Text, default="")
    duration = Column(Double, default=0.0)
    created_at = Column(DateTime, default=now)

    @property
    def assertions_list(self) -> list:
        return loads(self.assertions, []) or []


# --------------------------------------------------------------------------
# 定时任务
# --------------------------------------------------------------------------
class Schedule(Base):
    __tablename__ = "schedule"

    id = Column(Integer, seq("schedule"), primary_key=True)
    project_id = Column(Integer, nullable=False)
    suite_id = Column(Integer, default=0)
    environment_id = Column(Integer, default=0)
    name = Column(String(128), default="")
    cron = Column(String(64), default="0 9 * * *")
    enabled = Column(Boolean, default=True)
    last_run_at = Column(DateTime, nullable=True)
    last_run_id = Column(Integer, default=0)
    created_at = Column(DateTime, default=now)
