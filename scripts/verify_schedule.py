"""定时任务端到端验证：创建 → 注册到调度器 → 立即执行 → 等真实 cron 触发。

用法（需先启动后端）：python scripts/verify_schedule.py --base http://127.0.0.1:8000
默认会建一个「每分钟」的任务，等约 70 秒验证真实触发。
"""
from __future__ import annotations

import argparse
import time

import requests


def wait_run(base: str, s: requests.Session, run_id: int, timeout: int = 120) -> dict:
    deadline = time.time() + timeout
    d: dict = {}
    while time.time() < deadline:
        d = get_json(s, f"{base}/api/runs/{run_id}")
        if d["status"] not in ("pending", "running"):
            return d
        time.sleep(0.3)
    return d


def get_json(s: requests.Session, url: str, retries: int = 3, **kw):
    """带重试的 GET。

    轮询间隔和服务端 keep-alive 超时撞在一起时，复用的连接可能刚好被服务端关掉，
    报 RemoteDisconnected。这类错误重试即可，不代表服务异常。
    """
    last: Exception | None = None
    for i in range(retries):
        try:
            return s.get(url, timeout=10, **kw).json()
        except (requests.ConnectionError, requests.Timeout) as exc:
            last = exc
            time.sleep(0.5 * (i + 1))
    raise last  # type: ignore[misc]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--skip-cron-wait", action="store_true", help="跳过多等待 70 秒验证真实触发")
    args = ap.parse_args()
    base = args.base.rstrip("/")

    s = requests.Session()
    token = s.post(f"{base}/api/auth/login",
                   json={"username": "admin", "password": "admin123"}, timeout=10).json()["token"]
    s.headers["Authorization"] = f"Bearer {token}"

    pid = get_json(s, f"{base}/api/projects")[0]["id"]
    envs = get_json(s, f"{base}/api/projects/{pid}/environments")
    eid = next(e["id"] for e in envs if e["is_default"])
    suites = get_json(s, f"{base}/api/projects/{pid}/suites")
    smoke = next((x for x in suites if "冒烟" in x["name"]), suites[0])

    print(f"[1] 项目 {pid}，套件「{smoke['name']}」({smoke['case_count']} 条用例)")

    # 先清掉同名旧任务
    for old in get_json(s, f"{base}/api/projects/{pid}/schedules"):
        if old["name"].startswith("验证-"):
            s.delete(f"{base}/api/schedules/{old['id']}", timeout=10)

    r = s.post(f"{base}/api/schedules", json={
        "project_id": pid, "suite_id": smoke["id"], "environment_id": eid,
        "name": "验证-每分钟冒烟", "cron": "* * * * *", "enabled": True,
    }, timeout=10)
    print("[2] 创建定时任务:", r.status_code, r.json().get("next_run_time"))
    sch = r.json()
    sid = sch["id"]

    jobs = get_json(s, f"{base}/api/scheduler/jobs")
    print(f"[3] 调度器内 job: {jobs}")

    print("[4] 立即执行一次 ...")
    r = s.post(f"{base}/api/schedules/{sid}/run", timeout=10)
    run_id = r.json()["run_id"]
    d = wait_run(base, s, run_id)
    print(f"    批次 {run_id}: status={d['status']} total={d['total']} "
          f"passed={d['passed']} failed={d['failed']} trigger={d['trigger_type']}")
    trigger_ok = d["trigger_type"] == "schedule"

    scheds = get_json(s, f"{base}/api/projects/{pid}/schedules")
    cur = next(x for x in scheds if x["id"] == sid)
    print(f"[5] 任务回写: last_run_id={cur['last_run_id']} last_run_at={cur['last_run_at']}")

    real_tick = None
    if not args.skip_cron_wait:
        print("[6] 等待真实的 cron 触发（最多 80 秒）...")
        before = cur["last_run_id"]
        deadline = time.time() + 80
        while time.time() < deadline:
            time.sleep(5)
            cur = next(x for x in get_json(s, f"{base}/api/projects/{pid}/schedules")
                       if x["id"] == sid)
            if cur["last_run_id"] != before:
                real_tick = cur
                break
        if real_tick:
            print(f"    真实触发成功: 新批次 {real_tick['last_run_id']} at {real_tick['last_run_at']}")
        else:
            print("    !! 80 秒内没有触发")

    # 清理
    s.post(f"{base}/api/schedules/{sid}/toggle", timeout=10)
    disabled = next(x for x in get_json(s, f"{base}/api/projects/{pid}/schedules")
                    if x["id"] == sid)
    print(f"[7] 停用后 next_run_time={disabled['next_run_time']}（应为 None）")
    s.delete(f"{base}/api/schedules/{sid}", timeout=10)
    left = get_json(s, f"{base}/api/scheduler/jobs")
    print(f"[8] 删除后调度器剩余 job: {left}")

    ok = (trigger_ok and cur["last_run_id"] and disabled["next_run_time"] is None
          and all(not j["id"].endswith(f"_{sid}") for j in left))
    if not args.skip_cron_wait:
        ok = ok and real_tick is not None

    print("\n" + "=" * 60)
    print("定时任务验证通过 ✅" if ok else "定时任务验证失败 ❌")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
