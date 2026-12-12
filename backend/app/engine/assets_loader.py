"""执行内核资源定位。

刻意不用 import 的方式加载 _autotest_runtime.py：它要被复制到独立工作区里运行，
在平台进程里 import 出来只会平白增加一份 requests.Session 和副作用。
这里只读取文件路径与常量。
"""
from __future__ import annotations

import re
from pathlib import Path

ASSETS_DIR = Path(__file__).resolve().parent / "assets"
RUNTIME_FILENAME = "_autotest_runtime.py"


def _read_prefix() -> str:
    src = (ASSETS_DIR / RUNTIME_FILENAME).read_text(encoding="utf-8")
    m = re.search(r'^EVENT_PREFIX\s*=\s*"([^"]+)"', src, re.MULTILINE)
    if not m:
        raise RuntimeError("执行内核里找不到 EVENT_PREFIX 定义")
    return m.group(1)


# 单一来源：直接从内核源码里读，避免两边改动不同步
EVENT_PREFIX = _read_prefix()


def runtime_source() -> str:
    return (ASSETS_DIR / RUNTIME_FILENAME).read_text(encoding="utf-8")
