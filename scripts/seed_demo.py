"""生成演示数据：一个完整可跑通的「电商系统」项目。

用法：
    python scripts/seed_demo.py           # 已有数据则跳过
    python scripts/seed_demo.py --reset   # 清库重来（推荐演示前执行）
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from openpyxl import Workbook  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.db.models import (  # noqa: E402
    Dataset, Environment, Module, Project, Schedule, Suite, SuiteCase, TestCase,
)
from app.db.session import db_session, db_write, init_schema  # noqa: E402

MOCK_PORT = 8899
# 容器里 mock 服务是另一个容器，必须走服务名而不是 127.0.0.1
BASE = os.getenv("AUTOTEST_MOCK_URL") or f"http://127.0.0.1:{MOCK_PORT}"


def J(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)


def make_excel() -> str:
    """登录数据集：4 组账号，其中 1 组是错误口令（演示正反用例）。"""
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    path = settings.upload_dir / "demo_login_data.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "登录场景"
    ws.append(["user", "pwd", "expect_code", "remark"])
    ws.append(["admin", "admin123", "0", "正常账号"])
    ws.append(["admin2", "admin123", "0", "第二管理员"])
    ws.append(["guest", "guest123", "0", "访客"])
    ws.append(["admin", "wrong123", "1001", "错误口令"])
    ws2 = wb.create_sheet("订单查询")
    ws2.append(["token_source", "expect_total"])
    ws2.append(["var.token", "2"])
    wb.save(path)
    return "demo_login_data.xlsx"


def seed() -> None:
    file_name = make_excel()

    with db_write() as s:
        # ---------------- 项目 ----------------
        p = Project(name="电商系统", code="shop",
                    description="演示项目：覆盖登录、鉴权、订单查询、数据驱动与异常场景")
        s.add(p)
        s.flush()
        pid = p.id

        # ---------------- 模块 ----------------
        m_user = Module(project_id=pid, name="用户模块", sort=1)
        m_order = Module(project_id=pid, name="订单模块", sort=2)
        s.add_all([m_user, m_order])
        s.flush()
        m_login = Module(project_id=pid, parent_id=m_user.id, name="登录鉴权", sort=1)
        s.add(m_login)
        s.flush()

        # ---------------- 环境 ----------------
        env_test = Environment(
            project_id=pid, name="测试环境", base_url=BASE, is_default=True,
            headers=J({"Content-Type": "application/json"}),
            variables=J({"timeout": 30, "app_name": "电商系统"}),
        )
        env_pre = Environment(
            project_id=pid, name="预发环境", base_url="http://127.0.0.1:9999",
            headers=J({"Content-Type": "application/json"}),
            variables=J({"app_name": "电商系统-预发"}),
        )
        s.add_all([env_test, env_pre])
        s.flush()

        # ---------------- 数据集 ----------------
        ds = Dataset(project_id=pid, name="登录账号数据集", source_type="excel",
                     file_path=file_name, sheet="登录场景",
                     remark="Excel 直接当数据源，改完文件下次执行立即生效")
        s.add(ds)
        s.flush()

        # ---------------- 用例 ----------------
        cases = [
            TestCase(
                project_id=pid, module_id=m_login.id, name="登录成功并提取 token",
                method="POST", path="/api/login",
                body=J({"user": "admin", "pwd": "admin123"}),
                assertions=J([
                    {"type": "status_code", "op": "eq", "value": 200},
                    {"type": "jsonpath", "path": "$.code", "op": "eq", "value": 0},
                    {"type": "jsonpath", "path": "$.data.token", "op": "not_empty"},
                ]),
                extracts=J([{"name": "token", "from": "$.data.token"}]),
                priority="P0", tags="冒烟,登录",
                description="正向登录，并把 token 提取到上下文供后续用例使用",
            ),
            TestCase(
                project_id=pid, module_id=m_login.id, name="查询我的信息（依赖上一步 token）",
                method="GET", path="/api/profile",
                headers=J({"Authorization": "Bearer ${var.token}"}),
                assertions=J([
                    {"type": "status_code", "op": "eq", "value": 200},
                    {"type": "jsonpath", "path": "$.data.name", "op": "eq", "value": "管理员"},
                    {"type": "jsonpath", "path": "$.data.roles[0]", "op": "eq", "value": "admin"},
                ]),
                priority="P0", tags="冒烟,鉴权",
                description="演示跨用例变量传递：Authorization 用的是上一条用例提取的 token",
            ),
            TestCase(
                project_id=pid, module_id=m_login.id, name="未带 token 访问应 401",
                method="GET", path="/api/profile", headers=J({}),
                assertions=J([
                    {"type": "status_code", "op": "eq", "value": 401},
                    {"type": "jsonpath", "path": "$.code", "op": "eq", "value": 1002},
                ]),
                priority="P1", tags="鉴权,反向",
                description="反向用例：没有凭证时必须被拒绝",
            ),
            TestCase(
                project_id=pid, module_id=m_order.id, name="订单列表返回正常",
                method="GET", path="/api/orders",
                headers=J({"Authorization": "Bearer ${var.token}"}),
                assertions=J([
                    {"type": "status_code", "op": "eq", "value": 200},
                    {"type": "jsonpath", "path": "$.code", "op": "eq", "value": 0},
                    {"type": "jsonpath", "path": "$.total", "op": "eq", "value": 2},
                    {"type": "jsonpath", "path": "$.data[0].no", "op": "startswith", "value": "SO"},
                ]),
                priority="P1", tags="订单",
            ),
            TestCase(
                project_id=pid, module_id=m_order.id, name="创建订单返回单号",
                method="POST", path="/api/orders",
                headers=J({"Authorization": "Bearer ${var.token}"}),
                body=J({"sku": "A001", "qty": 2}),
                assertions=J([
                    {"type": "status_code", "op": "eq", "value": 200},
                    {"type": "jsonpath", "path": "$.data.no", "op": "startswith", "value": "SO"},
                ]),
                priority="P2", tags="订单",
            ),
            TestCase(
                project_id=pid, module_id=m_order.id, name="响应耗时可接受",
                method="GET", path="/api/slow",
                assertions=J([
                    {"type": "status_code", "op": "eq", "value": 200},
                    {"type": "response_time", "op": "lt", "value": 5000},
                ]),
                priority="P3", tags="性能",
                description="演示耗时类断言：慢接口只要没超阈值就算通过",
            ),
            TestCase(
                project_id=pid, module_id=m_login.id, name="数据驱动-多组账号登录",
                method="POST", path="/api/login",
                body=J({"user": "${row.user}", "pwd": "${row.pwd}"}),
                dataset_id=ds.id,
                assertions=J([
                    {"type": "jsonpath", "path": "$.code", "op": "eq", "value": "${row.expect_code}"},
                ]),
                priority="P1", tags="数据驱动",
                description="一条用例 + 4 行 Excel 数据 = 4 个执行项，覆盖正常与错误口令",
            ),
            TestCase(
                project_id=pid, module_id=m_order.id, name="【已知缺陷】订单金额精度不一致",
                method="GET", path="/api/orders",
                headers=J({"Authorization": "Bearer ${var.token}"}),
                assertions=J([
                    {"type": "jsonpath", "path": "$.data[0].amount", "op": "eq", "value": 199.99},
                    {"type": "jsonpath", "path": "$.data[0].status", "op": "eq", "value": "paid"},
                ]),
                priority="P2", tags="缺陷",
                description="故意留一条会失败的用例，用来演示失败定位与趋势统计",
            ),
        ]
        s.add_all(cases)
        s.flush()

        # ---------------- 套件 ----------------
        smoke = Suite(project_id=pid, name="冒烟测试",
                      description="每次提测必跑的核心链路：登录 → 鉴权 → 订单")
        s.add(smoke)
        s.flush()
        for idx, c in enumerate(cases[:5]):
            s.add(SuiteCase(suite_id=smoke.id, case_id=c.id, sort=idx))

        full = Suite(project_id=pid, name="全量回归",
                     description="包含数据驱动与已知缺陷用例")
        s.add(full)
        s.flush()
        for idx, c in enumerate(cases):
            s.add(SuiteCase(suite_id=full.id, case_id=c.id, sort=idx))

        # ---------------- 定时任务 ----------------
        s.add(Schedule(project_id=pid, suite_id=smoke.id, environment_id=env_test.id,
                       name="每日 9 点冒烟", cron="0 9 * * *", enabled=False))

    print(f"演示数据已生成：项目「电商系统」")
    print(f"  - 模块 3 个，环境 2 个，用例 {len(cases)} 条，套件 2 个，定时任务 1 个")
    print(f"  - Excel 数据集: {settings.upload_dir / file_name}")
    print(f"  - 测试环境地址: {BASE}（需要先启动 mock 服务）")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true", help="清空数据库后重建")
    args = ap.parse_args()

    if args.reset and settings.db_path.exists():
        settings.db_path.unlink()
        print("已清空旧数据库")

    init_schema()

    with db_session() as s:
        exists = s.query(Project).filter(Project.code == "shop").first()
    if exists:
        print("演示项目已存在，跳过。需要重建请加 --reset")
        return 0

    seed()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
