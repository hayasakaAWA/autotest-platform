"""子进程执行器：启动 pytest，逐行读取输出并解析成结构化事件。

为什么不直接用 pytest 的 json 报告插件？
  - 插件给的是“结束后”的结果，拿不到实时性；
  - 这里的实时日志是平台的核心体验，必须在用例执行过程中就推给前端。
所以用例运行时自己往 stdout 打 `::AUTOTEST::` 前缀的 JSON 行，执行器实时解析。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable

from app.engine.assets_loader import EVENT_PREFIX

EventCallback = Callable[[dict], None]

# 正在运行的子进程，按批次 id 登记，供“终止执行”使用
_ACTIVE: dict[int, subprocess.Popen] = {}
_ACTIVE_LOCK = threading.Lock()


def cancel(tag: int) -> bool:
    """终止指定批次的子进程。返回是否真的终止了。"""
    with _ACTIVE_LOCK:
        proc = _ACTIVE.pop(tag, None)
    if proc is None:
        return False
    try:
        proc.kill()
        return True
    except OSError:
        return False


def _build_cmd(workspace: Path) -> list[str]:
    return [
        sys.executable, "-m", "pytest",
        "test_generated.py",
        "-s", "-q", "--tb=short", "-p", "no:cacheprovider",
    ]


def execute(
    workspace: Path,
    on_event: EventCallback,
    timeout: int = 3600,
    log_file: Path | None = None,
    tag: int | None = None,
) -> int:
    """执行工作区里的 pytest 工程，返回 pytest 退出码。"""
    env = os.environ.copy()
    env["PYTHONPATH"] = str(workspace) + os.pathsep + env.get("PYTHONPATH", "")
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    env["NO_COLOR"] = "1"

    proc = subprocess.Popen(
        _build_cmd(workspace),
        cwd=str(workspace),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        env=env,
    )
    if tag is not None:
        with _ACTIVE_LOCK:
            _ACTIVE[tag] = proc

    log_fh = None
    if log_file:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        log_fh = open(log_file, "a", encoding="utf-8")

    deadline = time.time() + timeout
    timed_out = False

    try:
        assert proc.stdout is not None
        for raw in proc.stdout:
            line = raw.rstrip("\n")
            if log_fh:
                log_fh.write(line + "\n")
                log_fh.flush()

            # 注意：pytest 的进度点号（. / F）是无换行直接写到 stdout 的，
            # 会和我们的事件行粘在一起，变成 ".::AUTOTEST::{...}"。
            # 所以不能用 startswith 判断，必须定位前缀出现的位置，把前面的噪声剥掉。
            idx = line.rfind(EVENT_PREFIX)
            if idx >= 0:
                noise = line[:idx].strip()
                if noise:
                    on_event({"ev": "raw", "message": noise})
                payload = line[idx + len(EVENT_PREFIX):]
                try:
                    on_event(json.loads(payload))
                except json.JSONDecodeError:
                    on_event({"ev": "raw", "message": line})
            elif line.strip():
                on_event({"ev": "raw", "message": line})

            if time.time() > deadline:
                timed_out = True
                break
    finally:
        if timed_out:
            try:
                proc.kill()
            except OSError:
                pass
        code = proc.wait()
        if log_fh:
            log_fh.close()
        if tag is not None:
            with _ACTIVE_LOCK:
                _ACTIVE.pop(tag, None)

    if timed_out:
        on_event({"ev": "raw", "message": f"!! 执行超时（{timeout}s），已强制终止"})
        return 124
    return code


def execute_async(
    workspace: Path,
    on_event: EventCallback,
    on_done: Callable[[int], None],
    timeout: int = 3600,
    log_file: Path | None = None,
    tag: int | None = None,
) -> threading.Thread:
    def _target() -> None:
        try:
            code = execute(workspace, on_event, timeout=timeout, log_file=log_file, tag=tag)
        except Exception as exc:  # noqa: BLE001
            on_event({"ev": "raw", "message": f"!! 执行器异常: {type(exc).__name__}: {exc}"})
            code = -1
        on_done(code)

    t = threading.Thread(target=_target, daemon=True)
    t.start()
    return t
