"""套件、批量执行、实时日志、报告统计。"""
from __future__ import annotations

import json
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, text

from app.api.deps import get_current_user, get_user_from_query
from app.api.serializers import run_case_out, run_out, suite_out
from app.core.config import settings
from app.db.models import Environment, Run, RunCase, Suite, SuiteCase, TestCase
from app.db.session import db_session, db_write
from app.engine import runner
from app.engine.broker import broker
from app.schemas import RunIn, SuiteIn

router = APIRouter(tags=["执行"])


# ================================================================== 套件
@router.get("/projects/{project_id}/suites", summary="套件列表")
def list_suites(project_id: int, _: dict = Depends(get_current_user)) -> list[dict]:
    with db_session() as s:
        suites = s.query(Suite).filter(Suite.project_id == project_id).all()
        out = []
        for su in suites:
            ids = [sc.case_id for sc in s.query(SuiteCase).filter(SuiteCase.suite_id == su.id).all()]
            out.append(suite_out(su, ids))
        return out


@router.post("/suites", status_code=status.HTTP_201_CREATED, summary="新建套件")
def create_suite(payload: SuiteIn, _: dict = Depends(get_current_user)) -> dict:
    with db_write() as s:
        su = Suite(project_id=payload.project_id, name=payload.name,
                   description=payload.description)
        s.add(su)
        s.flush()
        for idx, cid in enumerate(payload.case_ids):
            s.add(SuiteCase(suite_id=su.id, case_id=cid, sort=idx))
        return suite_out(su, payload.case_ids)


@router.get("/suites/{suite_id}", summary="套件详情（含用例）")
def get_suite(suite_id: int, _: dict = Depends(get_current_user)) -> dict:
    with db_session() as s:
        su = s.query(Suite).filter(Suite.id == suite_id).first()
        if not su:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "套件不存在")
        links = (s.query(SuiteCase).filter(SuiteCase.suite_id == suite_id)
                 .order_by(SuiteCase.sort).all())
        ids = [l.case_id for l in links]
        cases = {c.id: c for c in s.query(TestCase).filter(TestCase.id.in_(ids)).all()} if ids else {}
        data = suite_out(su, ids)
        data["cases"] = [
            {"id": cid, "name": cases[cid].name if cid in cases else "(已删除)",
             "method": cases[cid].method if cid in cases else "",
             "path": cases[cid].path if cid in cases else ""}
            for cid in ids
        ]
        return data


@router.put("/suites/{suite_id}", summary="修改套件")
def update_suite(suite_id: int, payload: SuiteIn, _: dict = Depends(get_current_user)) -> dict:
    with db_write() as s:
        su = s.query(Suite).filter(Suite.id == suite_id).first()
        if not su:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "套件不存在")
        su.name = payload.name
        su.description = payload.description
        s.query(SuiteCase).filter(SuiteCase.suite_id == suite_id).delete()
        for idx, cid in enumerate(payload.case_ids):
            s.add(SuiteCase(suite_id=suite_id, case_id=cid, sort=idx))
        return suite_out(su, payload.case_ids)


@router.delete("/suites/{suite_id}", summary="删除套件")
def delete_suite(suite_id: int, _: dict = Depends(get_current_user)) -> dict:
    with db_write() as s:
        su = s.query(Suite).filter(Suite.id == suite_id).first()
        if not su:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "套件不存在")
        s.query(SuiteCase).filter(SuiteCase.suite_id == suite_id).delete()
        s.delete(su)
    return {"ok": True}


# ================================================================== 执行
def _resolve_case_ids(project_id: int, payload: RunIn) -> list[int]:
    if payload.case_ids:
        return list(dict.fromkeys(payload.case_ids))
    if payload.suite_id:
        with db_session() as s:
            links = (s.query(SuiteCase).filter(SuiteCase.suite_id == payload.suite_id)
                     .order_by(SuiteCase.sort).all())
            return [l.case_id for l in links]
    with db_session() as s:
        rows = (s.query(TestCase)
                .filter(TestCase.project_id == project_id, TestCase.enabled == True)  # noqa: E712
                .order_by(TestCase.id).all())
        return [c.id for c in rows]


@router.post("/runs", status_code=status.HTTP_201_CREATED, summary="创建并触发批量执行")
def create_run(payload: RunIn, user: dict = Depends(get_current_user)) -> dict:
    case_ids = _resolve_case_ids(payload.project_id, payload)
    if not case_ids:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "没有可执行的用例")

    env_id = payload.environment_id
    if not env_id:
        with db_session() as s:
            env = (s.query(Environment)
                   .filter(Environment.project_id == payload.project_id,
                           Environment.is_default == True)  # noqa: E712
                   .first())
            env_id = env.id if env else 0
    if not env_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "项目还没有配置环境，请先添加一个环境")

    run_id = runner.create_run(
        project_id=payload.project_id, case_ids=case_ids, environment_id=env_id,
        suite_id=payload.suite_id, name=payload.name,
        operator_id=user.get("uid") or 0, trigger_type="manual",
    )
    runner.dispatch(run_id)
    return {"run_id": run_id, "total": len(case_ids)}


@router.get("/runs", summary="执行批次列表")
def list_runs(project_id: int = Query(default=0), page: int = Query(default=1, ge=1),
              size: int = Query(default=20, ge=1, le=200),
              _: dict = Depends(get_current_user)) -> dict:
    with db_session() as s:
        q = s.query(Run)
        if project_id:
            q = q.filter(Run.project_id == project_id)
        total = q.count()
        rows = q.order_by(Run.id.desc()).offset((page - 1) * size).limit(size).all()
        return {"total": total, "page": page, "size": size,
                "items": [run_out(r) for r in rows]}


@router.get("/runs/{run_id}", summary="批次详情")
def get_run(run_id: int, _: dict = Depends(get_current_user)) -> dict:
    with db_session() as s:
        r = s.query(Run).filter(Run.id == run_id).first()
        if not r:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "批次不存在")
        return run_out(r)


@router.get("/runs/{run_id}/cases", summary="批次内用例结果")
def get_run_cases(run_id: int, _: dict = Depends(get_current_user)) -> list[dict]:
    with db_session() as s:
        rows = (s.query(RunCase).filter(RunCase.run_id == run_id)
                .order_by(RunCase.id).all())
        return [run_case_out(r) for r in rows]


@router.get("/runs/{run_id}/stream", summary="实时执行日志（SSE）")
def stream_run(run_id: int, user: dict = Depends(get_user_from_query)) -> StreamingResponse:
    def event_source():
        yield "retry: 3000\n\n"
        for ev in broker.stream(run_id):
            if ev is None:
                yield ": keep-alive\n\n"
                continue
            yield f"data: {json.dumps(ev, ensure_ascii=False, default=str)}\n\n"

    return StreamingResponse(
        event_source(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/runs/{run_id}/log", summary="读取完整执行日志")
def get_run_log(run_id: int, _: dict = Depends(get_current_user)) -> dict:
    path = settings.report_dir / f"run_{run_id}.log"
    if not path.exists():
        return {"content": "", "exists": False}
    content = path.read_text(encoding="utf-8", errors="replace")
    return {"content": content[-200_000:], "exists": True, "size": path.stat().st_size}


@router.get("/runs/{run_id}/code", summary="查看本次批次生成的 pytest 工程")
def get_run_code(run_id: int, _: dict = Depends(get_current_user)) -> dict:
    ws = settings.workspace_dir / f"run_{run_id}"
    target = ws / "test_generated.py"
    if not target.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "该批次没有生成代码")
    return {
        "workspace": str(ws),
        "files": sorted(p.name for p in ws.iterdir() if p.is_file()),
        "code": target.read_text(encoding="utf-8"),
    }


@router.post("/runs/{run_id}/cancel", summary="终止执行")
def cancel_run(run_id: int, _: dict = Depends(get_current_user)) -> dict:
    ok = runner.cancel(run_id)
    return {"ok": ok}


@router.delete("/runs/{run_id}", summary="删除批次")
def delete_run(run_id: int, _: dict = Depends(get_current_user)) -> dict:
    with db_write() as s:
        r = s.query(Run).filter(Run.id == run_id).first()
        if not r:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "批次不存在")
        s.query(RunCase).filter(RunCase.run_id == run_id).delete()
        s.delete(r)
    return {"ok": True}


# ================================================================== 报告
@router.get("/projects/{project_id}/stats", summary="项目概览统计")
def project_stats(project_id: int, _: dict = Depends(get_current_user)) -> dict:
    with db_session() as s:
        case_total = s.query(TestCase).filter(TestCase.project_id == project_id).count()
        run_total = s.query(Run).filter(Run.project_id == project_id).count()
        recent = (s.query(Run).filter(Run.project_id == project_id, Run.status != "pending")
                  .order_by(Run.id.desc()).limit(30).all())
        runs = [{"id": r.id, "status": r.status, "total": r.total or 0,
                 "passed": r.passed or 0, "failed": r.failed or 0,
                 "duration": round(float(r.duration or 0), 2),
                 "created_at": r.created_at.isoformat(sep=" ", timespec="seconds")
                 if r.created_at else None} for r in recent]

    total_cases = sum(r["total"] for r in runs)
    total_passed = sum(r["passed"] for r in runs)
    total_failed = sum(r["failed"] for r in runs)
    pass_rate = round(total_passed / total_cases * 100, 1) if total_cases else 0.0

    today = datetime.now().date()
    today_runs = [r for r in runs
                  if r["created_at"] and r["created_at"][:10] == str(today)]

    return {
        "case_total": case_total,
        "run_total": run_total,
        "pass_rate": pass_rate,
        "total_cases_executed": total_cases,
        "total_passed": total_passed,
        "total_failed": total_failed,
        "today_runs": len(today_runs),
        "last_run": runs[0] if runs else None,
        "recent_runs": runs[:10],
    }


@router.get("/projects/{project_id}/trend", summary="通过率趋势")
def project_trend(project_id: int, days: int = Query(default=14, ge=1, le=90),
                  _: dict = Depends(get_current_user)) -> dict:
    since = datetime.now() - timedelta(days=days)
    with db_session() as s:
        rows = (s.query(Run)
                .filter(Run.project_id == project_id, Run.created_at >= since,
                        Run.status != "pending")
                .order_by(Run.id).all())
        data = [{"id": r.id, "status": r.status, "total": r.total or 0,
                 "passed": r.passed or 0, "failed": r.failed or 0,
                 "created_at": r.created_at.isoformat(sep=" ", timespec="seconds")
                 if r.created_at else ""} for r in rows]

    buckets: dict[str, dict] = {}
    for r in data:
        day = r["created_at"][:10]
        b = buckets.setdefault(day, {"date": day, "runs": 0, "total": 0, "passed": 0, "failed": 0})
        b["runs"] += 1
        b["total"] += r["total"]
        b["passed"] += r["passed"]
        b["failed"] += r["failed"]

    points = []
    for day in sorted(buckets):
        b = buckets[day]
        rate = round(b["passed"] / b["total"] * 100, 1) if b["total"] else 0.0
        points.append({**b, "pass_rate": rate})
    return {"days": days, "points": points}


@router.get("/projects/{project_id}/top-failures", summary="失败最多的用例")
def top_failures(project_id: int, limit: int = Query(default=10, ge=1, le=50),
                 _: dict = Depends(get_current_user)) -> list[dict]:
    with db_session() as s:
        runs = s.query(Run.id).filter(Run.project_id == project_id).all()
        run_ids = [r[0] for r in runs]
        if not run_ids:
            return []
        rows = (s.query(RunCase.case_id, RunCase.case_name,
                        func.count().label("total"))
                .filter(RunCase.run_id.in_(run_ids), RunCase.status.in_(["failed", "error"]))
                .group_by(RunCase.case_id, RunCase.case_name)
                .order_by(func.count().desc())
                .limit(limit).all())
        return [{"case_id": cid, "case_name": cname, "fail_count": cnt}
                for cid, cname, cnt in rows]
