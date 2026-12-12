"""验证 SSE 实时日志：触发一个批次，同时打开事件流，确认能收到逐条事件直到 run_end。

用法：python scripts/verify_sse.py [--base http://127.0.0.1:8000]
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
    token = s.post(f"{base}/api/auth/login",
                   json={"username": "admin", "password": "admin123"}, timeout=10).json()["token"]
    s.headers["Authorization"] = f"Bearer {token}"

    pid = s.get(f"{base}/api/projects", timeout=10).json()[0]["id"]
    envs = s.get(f"{base}/api/projects/{pid}/environments", timeout=10).json()
    eid = next(e["id"] for e in envs if e["is_default"])

    run_id = s.post(f"{base}/api/runs", json={"project_id": pid, "environment_id": eid,
                                             "name": "SSE 验证"}, timeout=10).json()["run_id"]
    print(f"已触发批次 run_id={run_id}，立即订阅事件流 ...\n")

    kinds: dict[str, int] = {}
    got_end = False
    started = time.time()

    with requests.get(f"{base}/api/runs/{run_id}/stream", params={"token": token},
                      stream=True, timeout=120) as resp:
        print("HTTP", resp.status_code, resp.headers.get("content-type"))
        for raw in resp.iter_lines(decode_unicode=True):
            if not raw:
                continue
            if raw.startswith(":"):
                continue
            if not raw.startswith("data:"):
                continue
            ev = json.loads(raw[5:].strip())
            kind = ev.get("ev")
            kinds[kind] = kinds.get(kind, 0) + 1

            if kind == "case_end":
                print(f"  [{ev.get('status')}] {ev.get('name')}  {ev.get('duration')}s")
            elif kind == "run_end":
                print(f"  ── 批次结束: {ev.get('message')}  耗时 {ev.get('duration')}s")
                got_end = True
                break

    elapsed = round(time.time() - started, 2)
    print(f"\n事件统计（{elapsed}s）: {kinds}")
    print(f"是否收到 run_end: {got_end}")

    ok = got_end and kinds.get("case_start", 0) > 0 and kinds.get("case_end", 0) > 0
    print("\n" + "=" * 60)
    print("SSE 实时日志验证通过 ✅" if ok else "SSE 验证失败 ❌")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
