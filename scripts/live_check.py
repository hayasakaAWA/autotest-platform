"""对着真正跑起来的服务做一次冒烟：登录 → 查用例 → 触发全量执行 → 看结果。

用法：python scripts/live_check.py [--base http://127.0.0.1:8000]
"""
from __future__ import annotations

import argparse
import json
import time

import requests


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    args = ap.parse_args()
    base = args.base.rstrip("/")

    s = requests.Session()
    r = s.post(f"{base}/api/auth/login", json={"username": "admin", "password": "admin123"}, timeout=10)
    r.raise_for_status()
    token = r.json()["token"]
    s.headers["Authorization"] = f"Bearer {token}"
    print("登录成功:", r.json()["user"])

    projects = s.get(f"{base}/api/projects", timeout=10).json()
    if not projects:
        print("没有项目，请先执行 seed_demo.py")
        return 1
    p = projects[0]
    pid = p["id"]
    print(f"项目: {p['name']} (id={pid}, 用例 {p['case_count']} 条)")

    envs = s.get(f"{base}/api/projects/{pid}/environments", timeout=10).json()
    eid = next((e["id"] for e in envs if e["is_default"]), envs[0]["id"] if envs else 0)
    print(f"环境: {[e['name'] + '=' + e['base_url'] for e in envs]}")

    cases = s.get(f"{base}/api/projects/{pid}/cases", params={"size": 100}, timeout=10).json()
    print(f"用例 {cases['total']} 条:")
    for c in cases["items"]:
        print(f"   [{c['priority']}] {c['name']}  {c['method']} {c['path']}"
              + (f"  (数据集 {c['dataset_id']})" if c["dataset_id"] else ""))

    r = s.post(f"{base}/api/runs", json={"project_id": pid, "environment_id": eid,
                                         "name": "冒烟验收"}, timeout=10)
    r.raise_for_status()
    run_id = r.json()["run_id"]
    print(f"\n已触发批次 run_id={run_id}，轮询中 ...")

    status = "pending"
    for _ in range(200):
        d = s.get(f"{base}/api/runs/{run_id}", timeout=10).json()
        status = d["status"]
        if status not in ("pending", "running"):
            break
        time.sleep(0.3)

    print(f"\n批次结果: status={status} total={d['total']} passed={d['passed']} "
          f"failed={d['failed']} duration={d['duration']}s")

    rows = s.get(f"{base}/api/runs/{run_id}/cases", timeout=10).json()
    print("\n用例明细:")
    for x in rows:
        print(f"   [{x['status']:7}] {x['case_name'][:34]:36} {x['duration']:6.3f}s "
              f"{x['error'][:60]}")

    stats = s.get(f"{base}/api/projects/{pid}/stats", timeout=10).json()
    print(f"\n项目概览: 通过率 {stats['pass_rate']}%  近 {len(stats['recent_runs'])} 次执行")

    code = s.get(f"{base}/api/runs/{run_id}/code", timeout=10).json()
    print(f"生成的工程文件: {code['files']}")

    return 0 if status in ("passed", "failed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
