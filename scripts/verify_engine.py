"""执行内核端到端验证：mock 服务 + 真实子进程 pytest + 结果入库。

在 backend 目录执行：python ../scripts/verify_engine.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

from openpyxl import Workbook  # noqa: E402

import mock_server  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.db.models import Dataset, Environment, Module, Project, Run, RunCase, TestCase  # noqa: E402
from app.db.session import db_session, db_write, init_schema  # noqa: E402
from app.engine import runner  # noqa: E402

PORT = 8899
BASE = f"http://127.0.0.1:{PORT}"


def make_dataset(project_id: int) -> int:
    """造一个 Excel 数据集：两行登录账号。"""
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    path = settings.upload_dir / "login_cases.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "登录场景"
    ws.append(["user", "pwd", "expect_code"])
    ws.append(["admin", "admin123", "0"])
    ws.append(["admin2", "admin123", "0"])
    wb.save(path)

    with db_write() as s:
        ds = Dataset(project_id=project_id, name="登录数据集", source_type="excel",
                     file_path="login_cases.xlsx", sheet="登录场景")
        s.add(ds)
        s.flush()
        return ds.id


def seed() -> tuple[int, int, list[int]]:
    with db_write() as s:
        p = Project(name="电商系统", code="shop")
        s.add(p)
        s.flush()
        pid = p.id
        m = Module(project_id=pid, name="用户模块")
        s.add(m)
        s.flush()
        mid = m.id
        env = Environment(project_id=pid, name="测试环境", base_url=BASE,
                          is_default=True, headers='{"Content-Type":"application/json"}')
        s.add(env)
        s.flush()
        eid = env.id

    dsid = make_dataset(pid)

    cases = [
        TestCase(project_id=pid, module_id=mid, name="登录成功", method="POST",
                 path="/api/login", body='{"user":"admin","pwd":"admin123"}',
                 assertions=json.dumps([
                     {"type": "status_code", "op": "eq", "value": 200},
                     {"type": "jsonpath", "path": "$.code", "op": "eq", "value": 0},
                     {"type": "jsonpath", "path": "$.data.token", "op": "not_empty"},
                 ], ensure_ascii=False),
                 extracts=json.dumps([{"name": "token", "from": "$.data.token"}], ensure_ascii=False)),
        TestCase(project_id=pid, module_id=mid, name="查询我的信息（依赖登录 token）", method="GET",
                 path="/api/profile", headers='{"Authorization":"Bearer ${var.token}"}',
                 assertions=json.dumps([
                     {"type": "status_code", "op": "eq", "value": 200},
                     {"type": "jsonpath", "path": "$.data.name", "op": "eq", "value": "管理员"},
                 ], ensure_ascii=False)),
        TestCase(project_id=pid, module_id=mid, name="订单列表", method="GET",
                 path="/api/orders", headers='{"Authorization":"Bearer ${var.token}"}',
                 assertions=json.dumps([
                     {"type": "status_code", "op": "eq", "value": 200},
                     {"type": "jsonpath", "path": "$.data[0].id", "op": "eq", "value": 1},
                     {"type": "jsonpath", "path": "$.total", "op": "ge", "value": 1},
                 ], ensure_ascii=False)),
        TestCase(project_id=pid, module_id=mid, name="登录失败（反向用例，应通过）", method="POST",
                 path="/api/login", body='{"user":"admin","pwd":"wrong"}',
                 assertions=json.dumps([
                     {"type": "status_code", "op": "eq", "value": 401},
                     {"type": "jsonpath", "path": "$.code", "op": "eq", "value": 1001},
                 ], ensure_ascii=False)),
        TestCase(project_id=pid, module_id=mid, name="断言故意写错（应失败）", method="GET",
                 path="/api/ping",
                 assertions=json.dumps([
                     {"type": "jsonpath", "path": "$.code", "op": "eq", "value": 999},
                 ], ensure_ascii=False)),
        TestCase(project_id=pid, module_id=mid, name="依赖不存在（应异常）", method="GET",
                 path="/api/nonexistent",
                 assertions=json.dumps([
                     {"type": "status_code", "op": "eq", "value": 200},
                 ], ensure_ascii=False)),
        TestCase(project_id=pid, module_id=mid, name="数据驱动-登录", method="POST",
                 path="/api/login", body='{"user":"${row.user}","pwd":"${row.pwd}"}',
                 dataset_id=dsid,
                 assertions=json.dumps([
                     {"type": "status_code", "op": "eq", "value": 200},
                     {"type": "jsonpath", "path": "$.code", "op": "eq", "value": 0},
                 ], ensure_ascii=False)),
        TestCase(project_id=pid, module_id=mid, name="响应耗时断言", method="GET",
                 path="/api/slow",
                 assertions=json.dumps([
                     {"type": "status_code", "op": "eq", "value": 200},
                     {"type": "response_time", "op": "lt", "value": 5000},
                 ], ensure_ascii=False)),
    ]
    with db_write() as s:
        s.add_all(cases)
        s.flush()
        ids = [c.id for c in cases]
    return pid, eid, ids


def main() -> int:
    srv = mock_server.start(PORT)
    print(f"[0] mock 被测服务已启动 {BASE}")

    if settings.db_path.exists():
        settings.db_path.unlink()
    init_schema()

    pid, eid, case_ids = seed()
    print(f"[1] 种子数据就绪: project={pid} env={eid} 用例 {len(case_ids)} 条（其中 1 条挂 Excel 数据集）")

    run_id = runner.create_run(pid, case_ids, environment_id=eid, name="内核验证")
    print(f"[2] 创建批次 run_id={run_id}，开始同步执行 ...")

    runner.run_sync(run_id)

    with db_session() as s:
        run = s.query(Run).filter(Run.id == run_id).first()
        rows = s.query(RunCase).filter(RunCase.run_id == run_id).all()

    print("\n[3] 批次结果")
    print(f"    status={run.status} total={run.total} passed={run.passed} "
          f"failed={run.failed} duration={run.duration}s")

    print("\n[4] 用例明细")
    for r in sorted(rows, key=lambda x: x.id):
        print(f"    [{r.status:7}] {r.case_name:28} {r.duration:6.3f}s  {r.error[:60]}")

    print("\n[5] 跨用例变量传递检查")
    profile = next((r for r in rows if "我的信息" in r.case_name), None)
    if profile:
        req = json.loads(profile.request or "{}")
        auth = (req.get("headers") or {}).get("Authorization", "")
        ok = auth.startswith("Bearer tk_")
        print(f"    Authorization = {auth[:24]}... -> {'token 传递成功 ✅' if ok else '失败 ❌'}")

    print("\n[6] 生成的 pytest 工程")
    ws = settings.workspace_dir / f"run_{run_id}"
    for f in sorted(ws.iterdir()):
        print(f"    {f.name:24} {f.stat().st_size:>7} bytes")

    print("\n[7] 数据驱动展开情况")
    dd = [r for r in rows if r.case_name == "数据驱动-登录"]
    print(f"    数据集 2 行 -> 展开成 {len(dd)} 个执行项，状态 {[r.status for r in dd]}")

    srv.shutdown()

    # ---- 断言期望 ----
    expect = {
        "登录成功": "passed",
        "查询我的信息（依赖登录 token）": "passed",
        "订单列表": "passed",
        "登录失败（反向用例，应通过）": "passed",
        "断言故意写错（应失败）": "failed",
        "依赖不存在（应异常）": "failed",
        "响应耗时断言": "passed",
    }
    bad = []
    for name, want in expect.items():
        got = next((r.status for r in rows if r.case_name == name), None)
        if got != want:
            bad.append(f"{name}: 期望 {want} 实际 {got}")
    if len(dd) != 2 or any(r.status != "passed" for r in dd):
        bad.append(f"数据驱动用例异常: {[r.status for r in dd]}")

    print("\n" + "=" * 60)
    if bad:
        print("验证未通过:")
        for b in bad:
            print("  ✗", b)
        return 1
    print("执行内核验证全部通过 ✅")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
