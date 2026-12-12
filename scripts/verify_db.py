"""验证数据层：建表、所有表写入、查询、锁与多线程读写。

在 backend 目录下执行：  python ../scripts/verify_db.py
"""
from __future__ import annotations

import sys
import threading

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1] / "backend"))

from app.core.config import settings  # noqa: E402
from app.db.models import (  # noqa: E402
    Dataset, Environment, Module, Project, Run, RunCase, Schedule,
    Suite, SuiteCase, TestCase, User,
)
from app.db.session import db_session, db_write, init_schema  # noqa: E402


def main() -> int:
    # 每次验证从干净库开始
    if settings.db_path.exists():
        settings.db_path.unlink()
    init_schema()
    print("[1] 建表 + 预置账号完成:", settings.db_path)

    with db_write() as s:
        users = s.query(User).all()
        print("    预置用户:", [(u.id, u.username, u.role) for u in users])

    with db_write() as s:
        p = Project(name="电商系统", code="shop", description="演示项目")
        s.add(p)
        s.flush()
        pid = p.id
        m = Module(project_id=pid, parent_id=0, name="用户模块")
        s.add(m)
        s.flush()
        mid = m.id
        env = Environment(project_id=pid, name="测试环境", base_url="http://127.0.0.1:8899", is_default=True)
        s.add(env)
        s.flush()
        eid = env.id

    print("[2] 项目/模块/环境写入成功: project=%s module=%s env=%s" % (pid, mid, eid))

    with db_write() as s:
        c1 = TestCase(
            project_id=pid, module_id=mid, name="登录成功", method="POST",
            path="/api/login", body='{"user":"admin","pwd":"admin123"}',
            assertions='[{"type":"status_code","op":"eq","value":200}]',
            extracts='[{"name":"token","from":"$.data.token"}]',
        )
        c2 = TestCase(
            project_id=pid, module_id=mid, name="查询订单", method="GET",
            path="/api/orders", assertions='[{"type":"jsonpath","path":"$.code","op":"eq","value":0}]',
        )
        s.add_all([c1, c2])
        s.flush()
        cid1, cid2 = c1.id, c2.id
        su = Suite(project_id=pid, name="冒烟测试")
        s.add(su)
        s.flush()
        s.add_all([SuiteCase(suite_id=su.id, case_id=cid1, sort=1),
                   SuiteCase(suite_id=su.id, case_id=cid2, sort=2)])
        s.add(Dataset(project_id=pid, name="登录数据集", source_type="excel",
                      file_path="datasets/login.xlsx", sheet="登录场景"))
        s.add(Schedule(project_id=pid, suite_id=su.id, environment_id=eid,
                       name="每日冒烟", cron="0 9 * * *"))
        suid = su.id

    print("[3] 用例/套件/数据集/定时任务写入成功: cases=%s,%s suite=%s" % (cid1, cid2, suid))

    with db_write() as s:
        r = Run(project_id=pid, suite_id=suid, environment_id=eid, name="手动执行 #1",
                status="running", total=2, case_ids=f"[{cid1},{cid2}]")
        s.add(r)
        s.flush()
        rid = r.id
        s.add_all([
            RunCase(run_id=rid, case_id=cid1, case_name="登录成功", status="passed",
                    method="POST", url="/api/login", duration=0.12),
            RunCase(run_id=rid, case_id=cid2, case_name="查询订单", status="failed",
                    method="GET", url="/api/orders", error="status_code 期望 200 实际 401",
                    duration=0.31),
        ])

    print("[4] 执行批次与结果写入成功: run=%s" % rid)

    with db_session() as s:
        rows = s.query(RunCase).filter(RunCase.run_id == rid).all()

        print("[5] 结果查询:", [(x.case_name, x.status, x.duration) for x in rows])

    # ---- 多线程读写，验证锁是否真的挡住了并发写 ----
    errors: list[str] = []

    def worker(idx: int) -> None:
        try:
            for k in range(10):
                with db_write() as s:
                    s.add(RunCase(run_id=rid, case_id=900 + idx, case_name=f"并发用例{idx}-{k}",
                                  status="passed", duration=0.01))
        except Exception as exc:  # noqa: BLE001
            errors.append(f"worker{idx}: {type(exc).__name__}: {exc}")

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    with db_session() as s:
        total = s.query(RunCase).filter(RunCase.run_id == rid).count()
    print(f"[6] 6 线程 x 10 次并发写 -> 总行数 {total} (期望 62), 错误 {len(errors)} 个")
    for e in errors[:3]:
        print("    !!", e)
    if total != 62 or errors:
        print("    并发写未通过")
        return 1

    print("\n数据层验证通过 ✅")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
