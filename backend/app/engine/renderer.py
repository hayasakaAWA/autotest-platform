"""把用例字典渲染成一个可以直接跑的 pytest 工程。

产物（每次执行一个独立目录，互不干扰）：

    runtime/workspace/run_12/
    ├── _autotest_runtime.py   执行内核（复制自 assets）
    ├── test_generated.py      平台生成的 pytest 用例，一条用例一个 test 函数
    ├── pytest.ini             固定 pytest 行为，避免受外部配置影响
    └── run.log                完整原始输出
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

from app.core.config import settings

ASSET_DIR = Path(__file__).resolve().parent / "assets"

PYTEST_INI = """[pytest]
addopts = -s -q --tb=short -p no:cacheprovider
testpaths = .
python_files = test_*.py
"""

HEADER = '''"""本文件由测试平台自动生成，请勿手工修改。

生成规则：一条用例对应一个 test_ 函数，用例内容以字面量形式内联，
因此这份代码可以单独拷走、脱离平台直接执行 —— 这也是平台“可脱平台运行”的证明。
"""
from _autotest_runtime import CONTEXT, run_case

CONTEXT["env"] = {env}
CONTEXT["config"] = {config}
'''


def _lit(value) -> str:
    return json.dumps(value, ensure_ascii=False, indent=4)


def _func_name(case: dict, index: int) -> str:
    """函数名必须唯一。

    数据驱动时同一用例会展开成多行，若只用 case_id 命名，后一个函数会覆盖前一个，
    导致前面几行“凭空消失”。所以用 uid（形如 12#0）来保证唯一。
    """
    uid = str(case.get("uid") or case.get("id") or index + 1)
    safe = re.sub(r"[^0-9A-Za-z_]", "_", uid)
    return f"test_case_{safe}"


def render_case_function(case: dict, index: int = 0) -> str:
    """渲染单条用例对应的 test 函数，供前端“查看生成代码”用。"""
    name = (case.get("name") or "").replace('"""', "'''")
    row_hint = ""
    if case.get("row"):
        row_hint = "\n数据行: " + json.dumps(case["row"], ensure_ascii=False)
    return (
        f'def {_func_name(case, index)}():\n'
        f'    """{name}{row_hint}"""\n'
        f"    run_case({_lit(case)}, CONTEXT)\n"
    )


def build_workspace(run_id: int, cases: list[dict], env: dict, config: dict) -> Path:
    """创建本次执行的独立工作区，返回目录路径。"""
    ws = settings.workspace_dir / f"run_{run_id}"
    if ws.exists():
        shutil.rmtree(ws, ignore_errors=True)
    ws.mkdir(parents=True, exist_ok=True)

    # 1. 执行内核
    shutil.copyfile(ASSET_DIR / "_autotest_runtime.py", ws / "_autotest_runtime.py")

    # 2. pytest 配置
    (ws / "pytest.ini").write_text(PYTEST_INI, encoding="utf-8")

    # 3. 生成 pytest 用例文件
    parts = [HEADER.format(env=_lit(env), config=_lit(config))]
    for idx, case in enumerate(cases):
        name = (case.get("name") or "").replace('"""', "'''")
        row_hint = ""
        if case.get("row"):
            row_hint = "\n数据行: " + json.dumps(case["row"], ensure_ascii=False)
        parts.append(
            f'\n\ndef {_func_name(case, idx)}():\n'
            f'    """{name}{row_hint}"""\n'
            f"    run_case({_lit(case)}, CONTEXT)\n"
        )
    (ws / "test_generated.py").write_text("".join(parts), encoding="utf-8")

    return ws
