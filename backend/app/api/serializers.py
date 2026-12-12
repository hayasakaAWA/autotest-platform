"""ORM -> JSON 序列化。

全部在 Session 内调用（返回普通 dict），避免 Session 关闭后触发懒加载。
"""
from __future__ import annotations

import json

from app.db.models import (
    Dataset, Environment, Module, Project, Run, RunCase, Schedule, Suite, SuiteCase, TestCase,
)


def _dt(value):
    return value.isoformat(sep=" ", timespec="seconds") if value else None


def project_out(p: Project) -> dict:
    return {
        "id": p.id, "name": p.name, "code": p.code or "",
        "description": p.description or "", "owner_id": p.owner_id or 0,
        "created_at": _dt(p.created_at),
    }


def module_out(m: Module) -> dict:
    return {
        "id": m.id, "project_id": m.project_id, "parent_id": m.parent_id or 0,
        "name": m.name, "sort": m.sort or 0, "created_at": _dt(m.created_at),
    }


def env_out(e: Environment) -> dict:
    return {
        "id": e.id, "project_id": e.project_id, "name": e.name,
        "base_url": e.base_url or "",
        "headers": json.loads(e.headers or "{}"),
        "variables": json.loads(e.variables or "{}"),
        "is_default": bool(e.is_default), "created_at": _dt(e.created_at),
    }


def dataset_out(d: Dataset) -> dict:
    return {
        "id": d.id, "project_id": d.project_id, "name": d.name,
        "source_type": d.source_type or "excel",
        "file_path": d.file_path or "", "sheet": d.sheet or "",
        "sql_text": d.sql_text or "", "remark": d.remark or "",
        "created_at": _dt(d.created_at),
    }


def case_out(c: TestCase) -> dict:
    return {
        "id": c.id, "project_id": c.project_id, "module_id": c.module_id or 0,
        "name": c.name, "description": c.description or "",
        "method": c.method or "GET", "path": c.path or "/",
        "headers": json.loads(c.headers or "{}"),
        "query": json.loads(c.query or "{}"),
        "body": c.body or "", "body_type": c.body_type or "json",
        "assertions": json.loads(c.assertions or "[]"),
        "extracts": json.loads(c.extracts or "[]"),
        "dataset_id": c.dataset_id or 0,
        "priority": c.priority or "P2", "tags": c.tags or "",
        "enabled": bool(c.enabled),
        "created_by": c.created_by or 0,
        "created_at": _dt(c.created_at), "updated_at": _dt(c.updated_at),
    }


def suite_out(s: Suite, case_ids: list[int] | None = None) -> dict:
    data = {
        "id": s.id, "project_id": s.project_id, "name": s.name,
        "description": s.description or "", "created_at": _dt(s.created_at),
    }
    if case_ids is not None:
        data["case_ids"] = case_ids
        data["case_count"] = len(case_ids)
    return data


def suite_case_out(sc: SuiteCase) -> dict:
    return {"id": sc.id, "suite_id": sc.suite_id, "case_id": sc.case_id, "sort": sc.sort or 0}


def run_out(r: Run) -> dict:
    return {
        "id": r.id, "project_id": r.project_id, "suite_id": r.suite_id or 0,
        "environment_id": r.environment_id or 0, "name": r.name or "",
        "trigger_type": r.trigger_type or "manual", "status": r.status or "pending",
        "total": r.total or 0, "passed": r.passed or 0, "failed": r.failed or 0,
        "skipped": r.skipped or 0, "duration": round(float(r.duration or 0), 2),
        "operator_id": r.operator_id or 0,
        "case_ids": json.loads(r.case_ids or "[]"),
        "error": r.error or "",
        "started_at": _dt(r.started_at), "finished_at": _dt(r.finished_at),
        "created_at": _dt(r.created_at),
    }


def run_case_out(rc: RunCase) -> dict:
    return {
        "id": rc.id, "run_id": rc.run_id, "case_id": rc.case_id or 0,
        "case_name": rc.case_name or "", "module_name": rc.module_name or "",
        "status": rc.status or "pending", "method": rc.method or "",
        "url": rc.url or "",
        "request": json.loads(rc.request or "{}"),
        "response": json.loads(rc.response or "{}"),
        "assertions": json.loads(rc.assertions or "[]"),
        "error": rc.error or "", "duration": round(float(rc.duration or 0), 3),
        "created_at": _dt(rc.created_at),
    }


def schedule_out(s: Schedule) -> dict:
    return {
        "id": s.id, "project_id": s.project_id, "suite_id": s.suite_id or 0,
        "environment_id": s.environment_id or 0, "name": s.name or "",
        "cron": s.cron or "", "enabled": bool(s.enabled),
        "last_run_at": _dt(s.last_run_at), "last_run_id": s.last_run_id or 0,
    }
