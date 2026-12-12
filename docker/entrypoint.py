"""容器启动入口：先确保演示数据存在，再启动服务。

放在 Python 里而不是 shell 脚本，是为了避开 Windows 下 CRLF 换行导致
`/bin/sh: no such file or directory` 的坑。

环境变量：
  AUTOTEST_SEED=0        跳过种子数据（生产环境建议设 0）
  AUTOTEST_MOCK_URL      seed 时写入环境的 base_url，容器内应设为 http://mock:8899
"""
from __future__ import annotations

import os
import subprocess
import sys

SEED = os.getenv("AUTOTEST_SEED", "1") not in ("0", "false", "False")


def main() -> int:
    if SEED:
        print("[entrypoint] 准备演示数据 ...", flush=True)
        # 失败不致命：比如数据库已存在，seed 会自行跳过
        subprocess.run([sys.executable, "scripts/seed_demo.py"], check=False)
    else:
        print("[entrypoint] 已跳过种子数据 (AUTOTEST_SEED=0)", flush=True)

    cmd = [
        sys.executable, "-m", "uvicorn", "app.main:app",
        "--host", "0.0.0.0", "--port", os.getenv("AUTOTEST_PORT", "8000"),
    ]
    print(f"[entrypoint] 启动: {' '.join(cmd)}", flush=True)
    os.execv(sys.executable, cmd)
    return 0


if __name__ == "__main__":
    sys.exit(main())
