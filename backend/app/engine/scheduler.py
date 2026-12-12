"""定时任务调度（APScheduler + Cron）。

设计要点：
1. 用 BackgroundScheduler，跑在平台进程内的独立线程池里，不需要额外部署进程；
2. 每个 schedule 对应一个 job，id 固定为 `schedule_{id}`，改配置时先 remove 再 add，避免重复；
3. 到点触发时不直接跑用例，而是走 runner.create_run + dispatch，
   和执行页手动触发完全同一条链路 —— 这样定时执行的结果、日志、报告都能在页面上看到；
4. DuckDB 是单写者，调度线程写库会和请求线程竞争，靠 db_session 的全局锁串行化，
   并且 max_instances=1 保证同一个任务不会并发跑两份。
"""
from __future__ import annotations

import json
import logging
from datetime import datetime

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from app.db.models import Environment, Run, Schedule, Suite, SuiteCase, TestCase
from app.db.session import db_session, db_write
from app.engine import runner

logger = logging.getLogger(__name__)

_scheduler: BackgroundScheduler | None = None


def _job_id(schedule_id: int) -> str:
    return f"schedule_{schedule_id}"


def get_scheduler() -> BackgroundScheduler:
    global _scheduler
    if _scheduler is None:
        _scheduler = BackgroundScheduler(
            job_defaults={
                "coalesce": True,        # 堆积的多次触发只补一次
                "max_instances": 1,      # 同一任务不并发
                "misfire_grace_time": 300,
            }
        )
        _scheduler.start()
        logger.info("定时调度器已启动")
    return _scheduler


# --------------------------------------------------------------------------
# 触发执行
# --------------------------------------------------------------------------
def _resolve_case_ids(suite_id: int) -> list[int]:
    with db_session() as s:
        if suite_id:
            links = (s.query(SuiteCase).filter(SuiteCase.suite_id == suite_id)
                     .order_by(SuiteCase.sort).all())
            return [l.case_id for l in links]
        return []


def run_schedule(schedule_id: int, manual: bool = False) -> int | None:
    """到点执行一个定时任务，返回新建的批次 id。"""
    with db_session() as s:
        sch = s.query(Schedule).filter(Schedule.id == schedule_id).first()
        if not sch:
            logger.warning("定时任务 %s 不存在", schedule_id)
            return None
        if not sch.enabled and not manual:
            return None
        project_id = sch.project_id
        suite_id = sch.suite_id or 0
        env_id = sch.environment_id or 0
        name = sch.name or f"定时任务 #{schedule_id}"

    if not env_id:
        with db_session() as s:
            env = (s.query(Environment)
                   .filter(Environment.project_id == project_id,
                           Environment.is_default == True)  # noqa: E712
                   .first())
            env_id = env.id if env else 0

    case_ids = _resolve_case_ids(suite_id)
    if not case_ids:
        logger.warning("定时任务 %s 没有可用用例（套件 %s）", schedule_id, suite_id)
        return None

    run_id = runner.create_run(
        project_id=project_id, case_ids=case_ids, environment_id=env_id,
        suite_id=suite_id, name=f"{name} · {datetime.now():%m-%d %H:%M}",
        operator_id=0, trigger_type="schedule",
    )
    runner.dispatch(run_id)

    with db_write() as s:
        sch = s.query(Schedule).filter(Schedule.id == schedule_id).first()
        if sch:
            sch.last_run_at = datetime.now()
            sch.last_run_id = run_id

    logger.info("定时任务 %s 触发批次 %s（%s 条用例）", schedule_id, run_id, len(case_ids))
    return run_id


# --------------------------------------------------------------------------
# 任务注册
# --------------------------------------------------------------------------
def sync_job(schedule: Schedule) -> bool:
    """按数据库里的配置注册/更新 job。cron 非法时返回 False。"""
    sched = get_scheduler()
    job_id = _job_id(schedule.id)
    try:
        trigger = CronTrigger.from_crontab(schedule.cron or "0 9 * * *")
    except (ValueError, TypeError) as exc:
        logger.warning("定时任务 %s 的 cron 表达式非法(%s): %s", schedule.id, schedule.cron, exc)
        return False

    if sched.get_job(job_id):
        sched.remove_job(job_id)

    if not schedule.enabled:
        return True

    sched.add_job(
        run_schedule,
        trigger=trigger,
        id=job_id,
        args=[schedule.id],
        name=schedule.name or f"定时任务 {schedule.id}",
        replace_existing=True,
    )
    logger.info("已注册定时任务 %s -> %s", job_id, schedule.cron)
    return True


def remove_job(schedule_id: int) -> None:
    sched = get_scheduler()
    job_id = _job_id(schedule_id)
    if sched.get_job(job_id):
        sched.remove_job(job_id)


def next_run_time(schedule_id: int) -> str | None:
    job = get_scheduler().get_job(_job_id(schedule_id))
    if not job or not job.next_run_time:
        return None
    return job.next_run_time.strftime("%Y-%m-%d %H:%M:%S")


def load_all() -> int:
    """启动时把库里启用的定时任务全部注册进去。"""
    with db_session() as s:
        rows = s.query(Schedule).all()
        items = [(r.id, r.cron, r.enabled, r.name) for r in rows]
    count = 0
    for sid, cron, enabled, name in items:
        if not enabled:
            continue
        sched = get_scheduler()
        try:
            trigger = CronTrigger.from_crontab(cron or "0 9 * * *")
        except (ValueError, TypeError) as exc:
            logger.warning("cron 非法 schedule=%s (%s): %s", sid, cron, exc)
            continue
        sched.add_job(run_schedule, trigger=trigger, id=_job_id(sid), args=[sid],
                      name=name or f"定时任务 {sid}", replace_existing=True)
        count += 1
    logger.info("已加载 %s 个启用的定时任务", count)
    return count


def shutdown() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None
        logger.info("定时调度器已停止")


def jobs_snapshot() -> list[dict]:
    return [
        {
            "id": job.id,
            "name": job.name,
            "next_run_time": job.next_run_time.strftime("%Y-%m-%d %H:%M:%S")
            if job.next_run_time else None,
        }
        for job in get_scheduler().get_jobs()
    ]
