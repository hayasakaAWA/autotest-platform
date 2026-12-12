"""执行编排：把「一次批量执行」从创建跑成一份结果。

完整链路：

    create_run()           建批次记录（pending）
      └─ dispatch()        后台线程 + 信号量，保证同一时刻只有一个批次在跑
           └─ _execute()   取用例 → 数据驱动展开 → 渲染 pytest 工程
                ├─ execute_async()  起子进程跑 pytest，事件实时回调
                │      └─ broker.publish()  → SSE → 前端实时日志
                └─ 汇总 → 写 run_case 明细 → 更新 run 统计
"""
from __future__ import annotations

import json
import logging
import threading
import time
from datetime import datetime
from typing import Any

from app.core.config import settings
from app.db.models import Dataset, Environment, Run, RunCase, TestCase
from app.db.session import db_session, db_write
from app.engine import renderer
from app.engine.broker import broker
from app.engine.dataset_reader import DatasetError, load_rows
from app.engine.executor import execute_async

logger = logging.getLogger(__name__)

# DuckDB 单写者 + 单执行器：并发跑批次只会互相拖慢，直接串行
_SEM = threading.Semaphore(max(1, settings.max_concurrent_runs))


# --------------------------------------------------------------------------
# 用例准备
# --------------------------------------------------------------------------
def _case_payload(case: TestCase) -> dict:
    return {
        "id": case.id,
        "name": case.name,
        "method": (case.method or "GET").upper(),
        "path": case.path or "/",
        "headers": json.loads(case.headers or "{}"),
        "query": json.loads(case.query or "{}"),
        "body": case.body or "",
        "body_type": case.body_type or "json",
        "assertions": json.loads(case.assertions or "[]"),
        "extracts": json.loads(case.extracts or "[]"),
        "priority": case.priority or "P2",
    }


def expand_cases(cases: list[TestCase], datasets: dict[int, Dataset]) -> list[dict]:
    """把用例展开成待执行项：挂了数据集的用例，一行数据一个执行项。"""
    prepared: list[dict] = []
    for case in cases:
        base = _case_payload(case)
        rows: list[dict] = []
        if case.dataset_id and case.dataset_id in datasets:
            try:
                rows = load_rows(datasets[case.dataset_id])
            except DatasetError as exc:
                base["_dataset_error"] = str(exc)
                rows = []
        if not rows:
            item = dict(base, uid=f"{case.id}#0", row={})
            prepared.append(item)
            continue
        for idx, row in enumerate(rows):
            clean = {k: ("" if v is None else v) for k, v in row.items()}
            prepared.append(dict(base, uid=f"{case.id}#{idx}", row=clean))
    return prepared


def build_env_payload(env: Environment | None) -> dict:
    if not env:
        return {"base_url": "", "headers": {}}
    payload: dict[str, Any] = {"base_url": env.base_url or ""}
    payload.update(env.variables_dict)
    payload["headers"] = env.headers_dict
    return payload


# --------------------------------------------------------------------------
# 批次创建与调度
# --------------------------------------------------------------------------
def create_run(
    project_id: int,
    case_ids: list[int],
    environment_id: int = 0,
    suite_id: int = 0,
    name: str = "",
    operator_id: int = 0,
    trigger_type: str = "manual",
) -> int:
    with db_write() as s:
        run = Run(
            project_id=project_id,
            suite_id=suite_id,
            environment_id=environment_id,
            name=name or f"执行 {datetime.now():%m-%d %H:%M:%S}",
            trigger_type=trigger_type,
            status="pending",
            total=len(case_ids),
            case_ids=json.dumps(case_ids),
            operator_id=operator_id,
        )
        s.add(run)
        s.flush()
        run_id = run.id
        run.log_file = str(settings.report_dir / f"run_{run_id}.log")
    logger.info("创建执行批次 run_id=%s, %s 条用例", run_id, len(case_ids))
    return run_id


def dispatch(run_id: int) -> threading.Thread:
    def _worker() -> None:
        with _SEM:
            try:
                _execute(run_id)
            except Exception as exc:  # noqa: BLE001
                logger.exception("执行批次 %s 异常", run_id)
                _fail_run(run_id, f"{type(exc).__name__}: {exc}")

    t = threading.Thread(target=_worker, name=f"run-{run_id}", daemon=True)
    t.start()
    return t


def _fail_run(run_id: int, message: str) -> None:
    with db_write() as s:
        run = s.query(Run).filter(Run.id == run_id).first()
        if run:
            run.status = "error"
            run.error = message
            run.finished_at = datetime.now()
    broker.publish(run_id, {"ev": "run_end", "status": "error", "error": message})
    broker.close(run_id)


# --------------------------------------------------------------------------
# 执行主体
# --------------------------------------------------------------------------
def _execute(run_id: int) -> None:
    t_start = time.perf_counter()

    with db_session() as s:
        run = s.query(Run).filter(Run.id == run_id).first()
        if run is None:
            raise RuntimeError(f"批次不存在: {run_id}")
        project_id = run.project_id
        environment_id = run.environment_id
        case_ids = json.loads(run.case_ids or "[]")
        env_obj = (s.query(Environment).filter(Environment.id == environment_id).first()
                   if environment_id else None)

    if not case_ids:
        _fail_run(run_id, "批次里没有用例")
        return

    with db_session() as s:
        case_map = {c.id: c for c in s.query(TestCase).filter(TestCase.id.in_(case_ids)).all()}
        ordered = [case_map[cid] for cid in case_ids if cid in case_map]

        dataset_ids = {c.dataset_id for c in ordered if c.dataset_id}
        datasets = (
            {d.id: d for d in s.query(Dataset).filter(Dataset.id.in_(dataset_ids)).all()}
            if dataset_ids else {}
        )
        # 提前把 ORM 对象转成纯字典，避免 Session 关闭后触发懒加载
        env_payload = build_env_payload(env_obj)

    prepared = expand_cases(ordered, datasets)
    if not prepared:
        _fail_run(run_id, "没有可执行的用例")
        return

    dataset_errors = [p for p in prepared if p.get("_dataset_error")]
    for item in dataset_errors:
        logger.warning("用例 %s 数据集读取失败: %s", item["id"], item["_dataset_error"])

    config = {"timeout": settings.case_timeout_seconds}
    workspace = renderer.build_workspace(run_id, prepared, env_payload, config)

    with db_write() as s:
        run = s.query(Run).filter(Run.id == run_id).first()
        run.status = "running"
        run.started_at = datetime.now()
        run.total = len(prepared)
        run.snapshot = json.dumps(prepared, ensure_ascii=False, default=str)

    broker.publish(run_id, {
        "ev": "run_start", "run_id": run_id, "total": len(prepared),
        "workspace": str(workspace),
        "message": f"开始执行 {len(prepared)} 条用例",
    })

    results: dict[str, dict] = {}
    order: list[str] = [p["uid"] for p in prepared]
    meta = {p["uid"]: p for p in prepared}

    def on_event(ev: dict) -> None:
        broker.publish(run_id, ev)
        kind = ev.get("ev")
        uid = ev.get("uid")
        if uid and kind in ("case_start", "case_end", "assert"):
            slot = results.setdefault(uid, {"assertions": []})
            if kind == "case_start":
                slot["status"] = "running"
            elif kind == "assert":
                slot["assertions"].append(ev)
            elif kind == "case_end":
                slot.update({
                    "status": ev.get("status", "error"),
                    "duration": ev.get("duration", 0.0),
                    "request": ev.get("request"),
                    "response": ev.get("response"),
                    "assertions": ev.get("assertions") or slot["assertions"],
                    "error": ev.get("error", ""),
                })

    def on_done(code: int) -> None:
        _finalize(run_id, results, order, meta, code, time.perf_counter() - t_start)

    execute_async(
        workspace, on_event, on_done,
        timeout=settings.run_timeout_seconds,
        log_file=settings.report_dir / f"run_{run_id}.log",
        tag=run_id,
    ).join()


def _finalize(
    run_id: int,
    results: dict[str, dict],
    order: list[str],
    meta: dict[str, dict],
    exit_code: int,
    duration: float,
) -> None:
    passed = failed = error = skipped = 0
    rows: list[RunCase] = []

    for uid in order:
        info = meta[uid]
        res = results.get(uid) or {}
        status = res.get("status")
        if status == "running" or status is None:
            status = "error" if exit_code != 0 else "skipped"
        if status == "passed":
            passed += 1
        elif status == "failed":
            failed += 1
        elif status == "skipped":
            skipped += 1
        else:
            error += 1

        rows.append(RunCase(
            run_id=run_id,
            case_id=info.get("id") or 0,
            case_name=info.get("name") or "",
            module_name="",
            status=status,
            method=info.get("method") or "",
            url=str((res.get("request") or {}).get("url") or info.get("path") or ""),
            request=json.dumps(res.get("request") or {}, ensure_ascii=False, default=str),
            response=json.dumps(res.get("response") or {}, ensure_ascii=False, default=str),
            assertions=json.dumps(res.get("assertions") or [], ensure_ascii=False, default=str),
            error=res.get("error") or "",
            duration=float(res.get("duration") or 0.0),
        ))

    canceled = run_id in _CANCELED
    final_status = "canceled" if canceled else ("passed" if failed == 0 and error == 0 else "failed")

    with db_write() as s:
        s.query(RunCase).filter(RunCase.run_id == run_id).delete()
        if rows:
            s.add_all(rows)
        run = s.query(Run).filter(Run.id == run_id).first()
        if run:
            run.status = final_status
            run.passed = passed
            run.failed = failed
            run.skipped = skipped
            run.total = len(rows)
            run.duration = round(duration, 2)
            run.finished_at = datetime.now()
            if error and not failed:
                run.error = f"{error} 条用例执行异常（退出码 {exit_code}）"

    broker.publish(run_id, {
        "ev": "run_end", "run_id": run_id, "status": final_status,
        "total": len(rows), "passed": passed, "failed": failed,
        "skipped": skipped, "error_count": error,
        "duration": round(duration, 2), "exit_code": exit_code,
        "message": f"执行结束：通过 {passed} / 失败 {failed} / 异常 {error}",
    })
    broker.close(run_id)
    logger.info("批次 %s 结束: %s", run_id, final_status)


# --------------------------------------------------------------------------
# 取消
# --------------------------------------------------------------------------
_CANCELED: set[int] = set()


def cancel(run_id: int) -> bool:
    """终止正在执行的批次。返回是否真的杀到了子进程。"""
    from app.engine import executor

    _CANCELED.add(run_id)
    killed = executor.cancel(run_id)
    if not killed:
        # 还没开始跑（排队中）就直接改状态
        with db_write() as s:
            run = s.query(Run).filter(Run.id == run_id).first()
            if run and run.status in ("pending", "running"):
                run.status = "canceled"
                run.finished_at = datetime.now()
    broker.publish(run_id, {"ev": "raw", "message": "!! 已被用户终止"})
    return killed


# --------------------------------------------------------------------------
# 同步执行（测试与定时任务用）
# --------------------------------------------------------------------------
def run_sync(run_id: int) -> None:
    _execute(run_id)
