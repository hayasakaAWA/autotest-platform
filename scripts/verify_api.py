"""API 层端到端验证：登录 → 建项目/环境/用例 → 触发批量执行 → 查询报告。

在 backend 目录执行：python ../scripts/verify_api.py
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

import mock_server  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.db.session import init_schema  # noqa: E402
from app.main import app  # noqa: E402

PORT = 8899
FAILED: list[str] = []


def check(name: str, cond: bool, extra: str = "") -> None:
    print(f"  {'✓' if cond else '✗'} {name}{('  ' + extra) if extra else ''}")
    if not cond:
        FAILED.append(name)


def main() -> int:
    srv = mock_server.start(PORT)
    if settings.db_path.exists():
        settings.db_path.unlink()
    init_schema()

    with TestClient(app) as c:
        print("[1] 认证")
        r = c.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
        check("登录成功", r.status_code == 200, f"status={r.status_code}")
        token = r.json()["token"]
        H = {"Authorization": f"Bearer {token}"}

        r = c.post("/api/auth/login", json={"username": "admin", "password": "wrong"})
        check("错误口令被拒", r.status_code == 401)

        r = c.get("/api/projects")
        check("无令牌访问被拒", r.status_code == 401)

        r = c.get("/api/auth/me", headers=H)
        check("获取当前用户", r.json().get("username") == "admin")

        print("[2] 项目 / 模块 / 环境")
        r = c.post("/api/projects", json={"name": "电商系统", "code": "shop"}, headers=H)
        pid = r.json()["id"]
        check("创建项目", r.status_code == 201, f"id={pid}")

        r = c.post("/api/modules", json={"project_id": pid, "name": "用户模块"}, headers=H)
        mid = r.json()["id"]
        check("创建模块", r.status_code == 201)

        r = c.post("/api/modules", json={"project_id": pid, "parent_id": mid, "name": "登录子模块"}, headers=H)
        check("创建子模块", r.status_code == 201)

        r = c.get(f"/api/projects/{pid}/modules", headers=H)
        tree = r.json()
        check("模块树结构", len(tree) >= 1 and len(tree[0].get("children", [])) == 1,
              f"根节点 {len(tree)} 个")

        r = c.post("/api/environments", json={
            "project_id": pid, "name": "测试环境",
            "base_url": f"http://127.0.0.1:{PORT}", "is_default": True,
            "headers": {"Content-Type": "application/json"},
        }, headers=H)
        eid = r.json()["id"]
        check("创建环境", r.status_code == 201, f"id={eid}")

        print("[3] 用例")
        cases_def = [
            {"name": "登录成功", "method": "POST", "path": "/api/login",
             "body": '{"user":"admin","pwd":"admin123"}',
             "assertions": [
                 {"type": "status_code", "op": "eq", "value": 200},
                 {"type": "jsonpath", "path": "$.code", "op": "eq", "value": 0},
             ],
             "extracts": [{"name": "token", "from": "$.data.token"}]},
            {"name": "我的信息", "method": "GET", "path": "/api/profile",
             "headers": {"Authorization": "Bearer ${var.token}"},
             "assertions": [
                 {"type": "status_code", "op": "eq", "value": 200},
                 {"type": "jsonpath", "path": "$.data.name", "op": "eq", "value": "管理员"},
             ]},
            {"name": "订单列表", "method": "GET", "path": "/api/orders",
             "headers": {"Authorization": "Bearer ${var.token}"},
             "assertions": [
                 {"type": "status_code", "op": "eq", "value": 200},
                 {"type": "jsonpath", "path": "$.total", "op": "ge", "value": 1},
             ]},
            {"name": "故意失败", "method": "GET", "path": "/api/ping",
             "assertions": [{"type": "jsonpath", "path": "$.code", "op": "eq", "value": 999}]},
        ]
        case_ids = []
        for item in cases_def:
            payload = {"project_id": pid, "module_id": mid, "priority": "P1", **item}
            r = c.post("/api/cases", json=payload, headers=H)
            case_ids.append(r.json()["id"])
        check("批量创建 4 条用例", len(case_ids) == 4, f"ids={case_ids}")

        r = c.get(f"/api/projects/{pid}/cases", headers=H, params={"page": 1, "size": 10})
        check("用例分页列表", r.json()["total"] == 4)

        r = c.get(f"/api/projects/{pid}/cases", headers=H, params={"keyword": "登录"})
        check("按关键字筛选", r.json()["total"] == 1)

        r = c.get(f"/api/cases/{case_ids[0]}/preview-code", headers=H)
        code = r.json()["code"]
        check("查看生成的 pytest 代码", "def test_case_" in code and "run_case(" in code)

        print("[4] 批量执行")
        r = c.post("/api/runs", json={
            "project_id": pid, "case_ids": case_ids,
            "environment_id": eid, "name": "冒烟回归",
        }, headers=H)
        run_id = r.json()["run_id"]
        check("触发批次", r.status_code == 201, f"run_id={run_id}")

        # 轮询到结束
        status = "pending"
        for _ in range(120):
            r = c.get(f"/api/runs/{run_id}", headers=H)
            status = r.json()["status"]
            if status not in ("pending", "running"):
                break
            time.sleep(0.25)
        detail = r.json()
        check("批次执行完成", status in ("passed", "failed"), f"status={status}")
        check("统计数字正确", detail["passed"] == 3 and detail["failed"] == 1,
              f"passed={detail['passed']} failed={detail['failed']}")

        r = c.get(f"/api/runs/{run_id}/cases", headers=H)
        rows = r.json()
        by_name = {x["case_name"]: x for x in rows}
        check("用例结果明细", len(rows) == 4)
        check("跨用例 token 传递",
              by_name["我的信息"]["status"] == "passed",
              by_name["我的信息"]["error"][:60])
        check("失败用例被标记", by_name["故意失败"]["status"] == "failed")
        check("失败断言有期望/实际值",
              "999" in by_name["故意失败"]["error"], by_name["故意失败"]["error"][:50])
        check("请求/响应被完整记录",
              by_name["登录成功"]["response"].get("status_code") == 200)

        r = c.get(f"/api/runs/{run_id}/code", headers=H)
        check("可查看本次生成的工程", "test_generated.py" in r.json()["files"])

        r = c.get(f"/api/runs/{run_id}/log", headers=H)
        check("执行日志落盘", r.json()["exists"] and len(r.json()["content"]) > 0)

        print("[5] 报告统计")
        r = c.get(f"/api/projects/{pid}/stats", headers=H)
        st = r.json()
        check("项目概览", st["case_total"] == 4 and st["run_total"] == 1,
              f"通过率 {st['pass_rate']}%")

        r = c.get(f"/api/projects/{pid}/trend", headers=H)
        check("趋势数据", len(r.json()["points"]) >= 1)

        r = c.get(f"/api/projects/{pid}/top-failures", headers=H)
        check("失败排行", len(r.json()) >= 1, str(r.json()[:1]))

        print("[6] 套件")
        r = c.post("/api/suites", json={"project_id": pid, "name": "冒烟套件",
                                        "case_ids": case_ids[:2]}, headers=H)
        sid = r.json()["id"]
        check("创建套件", r.status_code == 201)
        r = c.get(f"/api/suites/{sid}", headers=H)
        check("套件内含用例", len(r.json()["cases"]) == 2)

        r = c.post("/api/runs", json={"project_id": pid, "suite_id": sid,
                                      "environment_id": eid}, headers=H)
        check("按套件触发执行", r.status_code == 201, f"total={r.json()['total']}")

        print("[7] 健康检查")
        r = c.get("/api/health")
        check("健康检查", r.json()["status"] == "ok")

    srv.shutdown()
    print("\n" + "=" * 60)
    if FAILED:
        print(f"存在 {len(FAILED)} 项未通过: {FAILED}")
        return 1
    print("API 层验证全部通过 ✅")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
