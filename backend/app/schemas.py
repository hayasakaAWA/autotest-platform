"""请求/响应模型。"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


# ------------------------------------------------------------------ 认证
class LoginIn(BaseModel):
    username: str
    password: str


class LoginOut(BaseModel):
    token: str
    user: dict


# ------------------------------------------------------------------ 项目
class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    code: str = ""
    description: str = ""


class ModuleIn(BaseModel):
    project_id: int
    parent_id: int = 0
    name: str = Field(min_length=1, max_length=128)
    sort: int = 0


# ------------------------------------------------------------------ 环境
class EnvIn(BaseModel):
    project_id: int
    name: str = Field(min_length=1, max_length=64)
    base_url: str = ""
    headers: dict[str, Any] = Field(default_factory=dict)
    variables: dict[str, Any] = Field(default_factory=dict)
    is_default: bool = False


# ------------------------------------------------------------------ 数据集
class DatasetIn(BaseModel):
    project_id: int
    name: str = Field(min_length=1, max_length=128)
    source_type: str = "excel"
    file_path: str = ""
    sheet: str = ""
    sql_text: str = ""
    remark: str = ""


# ------------------------------------------------------------------ 用例
class AssertionRule(BaseModel):
    type: str = "status_code"
    path: str = ""
    op: str = "eq"
    value: Any = None


class ExtractRule(BaseModel):
    name: str = ""
    from_: str = Field(default="", alias="from")

    model_config = {"populate_by_name": True}


class CaseIn(BaseModel):
    project_id: int
    module_id: int = 0
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    method: str = "GET"
    path: str = "/"
    headers: dict[str, Any] = Field(default_factory=dict)
    query: dict[str, Any] = Field(default_factory=dict)
    body: str = ""
    body_type: str = "json"
    assertions: list[AssertionRule] = Field(default_factory=list)
    extracts: list[ExtractRule] = Field(default_factory=list)
    dataset_id: int = 0
    priority: str = "P2"
    tags: str = ""
    enabled: bool = True


# ------------------------------------------------------------------ 套件
class SuiteIn(BaseModel):
    project_id: int
    name: str = Field(min_length=1, max_length=128)
    description: str = ""
    case_ids: list[int] = Field(default_factory=list)


# ------------------------------------------------------------------ 执行
class RunIn(BaseModel):
    project_id: int
    case_ids: list[int] = Field(default_factory=list)
    suite_id: int = 0
    environment_id: int = 0
    name: str = ""


# ------------------------------------------------------------------ 定时任务
class ScheduleIn(BaseModel):
    project_id: int
    suite_id: int = 0
    environment_id: int = 0
    name: str = ""
    cron: str = "0 9 * * *"
    enabled: bool = True
