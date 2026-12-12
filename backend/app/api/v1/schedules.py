"""定时任务接口。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_current_user
from app.api.serializers import schedule_out
from app.db.models import Environment, Schedule, Suite
from app.db.session import db_session, db_write
from app.engine import scheduler
from app.schemas import ScheduleIn

router = APIRouter(tags=["定时任务"])


def _enrich(sch: Schedule, suite_name: str = "", env_name: str = "") -> dict:
    data = schedule_out(sch)
    data["suite_name"] = suite_name
    data["env_name"] = env_name
    data["next_run_time"] = scheduler.next_run_time(sch.id) if sch.enabled else None
    return data


@router.get("/projects/{project_id}/schedules", summary="定时任务列表")
def list_schedules(project_id: int, _: dict = Depends(get_current_user)) -> list[dict]:
    with db_session() as s:
        rows = s.query(Schedule).filter(Schedule.project_id == project_id).all()
        suite_names = {x.id: x.name for x in s.query(Suite).filter(Suite.project_id == project_id).all()}
        env_names = {x.id: x.name for x in s.query(Environment)
                     .filter(Environment.project_id == project_id).all()}
        return [_enrich(r, suite_names.get(r.suite_id or 0, ""), env_names.get(r.environment_id or 0, ""))
                for r in rows]


@router.post("/schedules", status_code=status.HTTP_201_CREATED, summary="新建定时任务")
def create_schedule(payload: ScheduleIn, _: dict = Depends(get_current_user)) -> dict:
    with db_write() as s:
        sch = Schedule(
            project_id=payload.project_id, suite_id=payload.suite_id,
            environment_id=payload.environment_id, name=payload.name,
            cron=payload.cron, enabled=payload.enabled,
        )
        s.add(sch)
        s.flush()
        ok = scheduler.sync_job(sch)
        data = schedule_out(sch)
    if not ok:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            f"cron 表达式不合法: {payload.cron}（示例：0 9 * * * 表示每天 9 点）")
    data["next_run_time"] = scheduler.next_run_time(data["id"])
    return data


@router.put("/schedules/{schedule_id}", summary="修改定时任务")
def update_schedule(schedule_id: int, payload: ScheduleIn,
                    _: dict = Depends(get_current_user)) -> dict:
    with db_write() as s:
        sch = s.query(Schedule).filter(Schedule.id == schedule_id).first()
        if not sch:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "定时任务不存在")
        sch.suite_id = payload.suite_id
        sch.environment_id = payload.environment_id
        sch.name = payload.name
        sch.cron = payload.cron
        sch.enabled = payload.enabled
        ok = scheduler.sync_job(sch)
        data = schedule_out(sch)
    if not ok:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"cron 表达式不合法: {payload.cron}")
    data["next_run_time"] = scheduler.next_run_time(schedule_id)
    return data


@router.delete("/schedules/{schedule_id}", summary="删除定时任务")
def delete_schedule(schedule_id: int, _: dict = Depends(get_current_user)) -> dict:
    with db_write() as s:
        sch = s.query(Schedule).filter(Schedule.id == schedule_id).first()
        if not sch:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "定时任务不存在")
        scheduler.remove_job(schedule_id)
        s.delete(sch)
    return {"ok": True}


@router.post("/schedules/{schedule_id}/run", summary="立即执行一次")
def run_now(schedule_id: int, _: dict = Depends(get_current_user)) -> dict:
    run_id = scheduler.run_schedule(schedule_id, manual=True)
    if not run_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "无法执行：任务不存在，或它绑定的套件里没有用例")
    return {"run_id": run_id}


@router.post("/schedules/{schedule_id}/toggle", summary="启用 / 停用")
def toggle(schedule_id: int, _: dict = Depends(get_current_user)) -> dict:
    with db_write() as s:
        sch = s.query(Schedule).filter(Schedule.id == schedule_id).first()
        if not sch:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "定时任务不存在")
        sch.enabled = not bool(sch.enabled)
        scheduler.sync_job(sch)
        data = schedule_out(sch)
    data["next_run_time"] = scheduler.next_run_time(schedule_id)
    return data


@router.get("/scheduler/jobs", summary="查看调度器里注册的 job（调试用）")
def jobs(_: dict = Depends(get_current_user)) -> list[dict]:
    return scheduler.jobs_snapshot()
