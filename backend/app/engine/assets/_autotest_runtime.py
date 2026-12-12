"""平台执行内核：被复制到每个执行的临时工作区，由生成的 pytest 用例调用。

它做三件事：
1. 把用例里的变量占位符（${env.base_url} / ${var.token} / ${row.username}）解析成真实值；
2. 把 HTTP 请求真正发出去，并把每一步以 `::AUTOTEST::` 前缀的 JSON 行打到 stdout，
   供平台实时采集（这就是“边跑边看日志”的数据来源）；
3. 逐条求值断言，失败时抛 AssertionError，让 pytest 正常判定用例失败。

注意：这个文件不要 import 平台的任何模块，它必须在独立进程里自给自足。
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import traceback

import requests

EVENT_PREFIX = "::AUTOTEST::"

# 同一个批次内共享，用于跨用例传参（登录拿 token 给后续用例用）
CONTEXT: dict = {"env": {}, "var": {}, "row": {}, "config": {}}
SESSION = requests.Session()

MAX_BODY_CHARS = 4000


# --------------------------------------------------------------------------
# 事件输出
# --------------------------------------------------------------------------
def emit(event: dict) -> None:
    event.setdefault("ts", round(time.time(), 3))
    line = EVENT_PREFIX + json.dumps(event, ensure_ascii=False, default=str)
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


# --------------------------------------------------------------------------
# 变量解析
# --------------------------------------------------------------------------
_VAR_RE = re.compile(r"\$\{([^{}]+)\}")


class VariableNotFound(KeyError):
    pass


def _walk(obj, dotted: str):
    cur = obj
    for token in dotted.split("."):
        if not token:
            continue
        if isinstance(cur, dict):
            if token not in cur:
                raise VariableNotFound(token)
            cur = cur[token]
        elif isinstance(cur, list):
            cur = cur[int(token)]
        else:
            raise VariableNotFound(token)
    return cur


def _lookup(name: str, ctx: dict):
    name = name.strip()
    head, _, rest = name.partition(".")
    if head in ("env", "var", "row", "config") and rest:
        return _walk(ctx.get(head, {}), rest)
    if head in ("env", "var", "row", "config") and not rest:
        return ""
    for layer in ("row", "var", "env", "config"):
        layer_data = ctx.get(layer) or {}
        if isinstance(layer_data, dict) and name in layer_data:
            return layer_data[name]
    raise VariableNotFound(name)


def resolve(value, ctx: dict):
    """递归替换字符串里的 ${...}；整体只有一个占位符时保留原始类型。"""
    if isinstance(value, str):
        whole = _VAR_RE.fullmatch(value.strip())
        if whole:
            try:
                return _lookup(whole.group(1), ctx)
            except VariableNotFound:
                return value
        def _sub(m):
            try:
                return str(_lookup(m.group(1), ctx))
            except VariableNotFound:
                return m.group(0)
        return _VAR_RE.sub(_sub, value)
    if isinstance(value, dict):
        return {k: resolve(v, ctx) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve(v, ctx) for v in value]
    return value


# --------------------------------------------------------------------------
# JSON 路径
# --------------------------------------------------------------------------
_PATH_RE = re.compile(r"[^.\[\]]+|\[\d+\]")


def get_path(data, path: str):
    if path in ("", "$", None):
        return data
    p = path.strip()
    if p.startswith("$"):
        p = p[1:]
    p = p.lstrip(".")
    cur = data
    for token in _PATH_RE.findall(p):
        if token.startswith("["):
            cur = cur[int(token[1:-1])]
        elif isinstance(cur, dict):
            if token not in cur:
                raise KeyError(f"路径不存在: {token}")
            cur = cur[token]
        elif isinstance(cur, list):
            cur = cur[int(token)]
        else:
            raise KeyError(f"无法在 {type(cur).__name__} 上取值 {token}")
    return cur


# --------------------------------------------------------------------------
# 断言
# --------------------------------------------------------------------------
def _as_text(v) -> str:
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False)
    return str(v)


def _loose_eq(actual, expected) -> bool:
    if actual == expected:
        return True
    return _as_text(actual) == _as_text(expected)


def _eval_assertion(rule: dict, resp: requests.Response, body, elapsed_ms: float) -> dict:
    a_type = (rule.get("type") or "status_code").lower()
    op = (rule.get("op") or "eq").lower()
    expected = rule.get("value")
    path = rule.get("path") or ""

    if a_type == "status_code":
        actual = resp.status_code
        label = "状态码"
    elif a_type in ("jsonpath", "json", "body_json"):
        actual = get_path(body, path)
        label = f"JSON {path}"
    elif a_type in ("text", "body", "body_contains"):
        actual = resp.text
        label = "响应体"
    elif a_type == "header":
        actual = resp.headers.get(path)
        label = f"响应头 {path}"
    elif a_type == "response_time":
        actual = round(elapsed_ms, 1)
        label = "响应耗时(ms)"
    else:
        raise ValueError(f"不支持的断言类型: {a_type}")

    ok, detail = _compare(actual, expected, op)
    return {
        "type": a_type,
        "label": label,
        "path": path,
        "op": op,
        "expected": expected,
        "actual": actual if not isinstance(actual, str) or len(actual) <= 500 else actual[:500] + "...",
        "passed": ok,
        "detail": detail,
    }


def _compare(actual, expected, op: str):
    try:
        if op == "eq":
            return _loose_eq(actual, expected), "相等"
        if op == "ne":
            return not _loose_eq(actual, expected), "不相等"
        if op == "contains":
            return _as_text(expected) in _as_text(actual), "包含"
        if op == "not_contains":
            return _as_text(expected) not in _as_text(actual), "不包含"
        if op == "regex":
            return re.search(_as_text(expected), _as_text(actual)) is not None, "正则匹配"
        if op == "startswith":
            return _as_text(actual).startswith(_as_text(expected)), "前缀"
        if op == "endswith":
            return _as_text(actual).endswith(_as_text(expected)), "后缀"
        if op == "len_eq":
            return len(actual) == int(expected), "长度相等"
        if op in ("gt", "ge", "lt", "le"):
            a, e = float(actual), float(expected)
            return {"gt": a > e, "ge": a >= e, "lt": a < e, "le": a <= e}[op], op
        if op == "not_empty":
            return bool(actual) or actual == 0, "非空"
        if op == "is_empty":
            return not actual, "为空"
        if op == "in":
            return _as_text(actual) in [_as_text(x) for x in (expected or [])], "在集合中"
        return False, f"未知操作符 {op}"
    except (TypeError, ValueError) as exc:
        return False, f"比较异常: {exc}"


# --------------------------------------------------------------------------
# 主流程
# --------------------------------------------------------------------------
def _build_url(case: dict, ctx: dict) -> str:
    path = case.get("path") or "/"
    if path.startswith("http://") or path.startswith("https://"):
        return resolve(path, ctx)
    base = ""
    try:
        base = _lookup("env.base_url", ctx) or ""
    except VariableNotFound:
        base = ctx.get("env", {}).get("base_url", "")
    base = str(base).rstrip("/")
    if not base:
        raise RuntimeError("环境未配置 base_url，无法拼接请求地址")
    return base + resolve(path, ctx)


def run_case(case: dict, ctx: dict) -> None:
    """执行一条用例。返回即通过；断言失败抛 AssertionError。"""
    case_id = case.get("id")
    case_name = case.get("name") or f"case-{case_id}"
    # uid 用来区分“同一条用例的多行数据”，事件里带上它，平台才能精确归位
    uid = case.get("uid") or case_id

    ctx.setdefault("env", {})
    ctx.setdefault("var", {})
    # 数据驱动：每个 test 函数跑之前，把本行数据放进上下文
    ctx["row"] = case.get("row") or {}

    def out(ev: dict) -> None:
        ev["case_id"] = case_id
        ev["uid"] = uid
        emit(ev)

    out({"ev": "case_start", "case_id": case_id, "name": case_name,
          "method": case.get("method"), "path": case.get("path")})

    started = time.perf_counter()
    request_repr: dict = {}
    response_repr: dict = {}
    assertion_results: list[dict] = []
    error_text = ""

    try:
        method = (case.get("method") or "GET").upper()
        url = _build_url(case, ctx)
        query = resolve(case.get("query") or {}, ctx)

        headers = {}
        headers.update(ctx.get("env", {}).get("headers") or {})
        headers.update(resolve(case.get("headers") or {}, ctx))

        body_type = (case.get("body_type") or "json").lower()
        raw_body = case.get("body") or ""
        data = None
        json_body = None
        if body_type in ("json", "form") and raw_body:
            parsed = raw_body if isinstance(raw_body, (dict, list)) else json.loads(raw_body)
            parsed = resolve(parsed, ctx)
            if body_type == "json":
                json_body = parsed
            else:
                data = parsed
        elif body_type == "raw" and raw_body:
            data = resolve(raw_body, ctx)

        timeout = float(ctx.get("config", {}).get("timeout") or 30)

        request_repr = {
            "method": method, "url": url,
            "params": query, "headers": headers,
            "body": json_body if json_body is not None else data,
        }
        out({"ev": "log", "case_id": case_id, "level": "info",
              "message": f"→ {method} {url}"})
        if query:
            out({"ev": "log", "case_id": case_id, "level": "gray",
                  "message": f"  query: {json.dumps(query, ensure_ascii=False)}"})

        t0 = time.perf_counter()
        resp = SESSION.request(method, url, params=query or None, headers=headers,
                               json=json_body, data=data, timeout=timeout)
        elapsed_ms = (time.perf_counter() - t0) * 1000

        try:
            body = resp.json()
        except ValueError:
            body = None

        text = resp.text
        response_repr = {
            "status_code": resp.status_code,
            "elapsed_ms": round(elapsed_ms, 1),
            "headers": dict(resp.headers),
            "body": body if body is not None else (text[:MAX_BODY_CHARS] + ("..." if len(text) > MAX_BODY_CHARS else "")),
        }
        out({"ev": "log", "case_id": case_id, "level": "info",
              "message": f"← {resp.status_code} {round(elapsed_ms, 1)}ms"})

        # ---- 断言 ----
        failures = []
        for raw_rule in case.get("assertions") or []:
            # 断言里的期望值也支持变量，例如数据驱动时 "value": "${row.expect_code}"
            rule = resolve(raw_rule, ctx) if isinstance(raw_rule, dict) else raw_rule
            try:
                res = _eval_assertion(rule, resp, body, elapsed_ms)
            except Exception as exc:  # noqa: BLE001
                res = {"type": rule.get("type"), "label": str(rule.get("type")),
                       "op": rule.get("op"), "expected": rule.get("value"),
                       "actual": None, "passed": False,
                       "detail": f"断言执行异常: {type(exc).__name__}: {exc}"}
            assertion_results.append(res)
            flag = "✓" if res["passed"] else "✗"
            out({"ev": "assert", "case_id": case_id, "passed": res["passed"],
                  "message": f"  {flag} {res.get('label')} {res.get('op')} "
                             f"期望={res.get('expected')!r} 实际={res.get('actual')!r}"})
            if not res["passed"]:
                failures.append(res)

        # ---- 变量提取（失败也提，方便后续排查）----
        for ext in case.get("extracts") or []:
            name = ext.get("name")
            from_path = ext.get("from") or ""
            try:
                value = get_path(body if body is not None else resp.text, from_path)
                ctx["var"][name] = value
                out({"ev": "log", "case_id": case_id, "level": "gray",
                      "message": f"  提取变量 ${{{name}}} = {_as_text(value)[:120]}"})
            except Exception as exc:  # noqa: BLE001
                out({"ev": "log", "case_id": case_id, "level": "warn",
                      "message": f"  提取变量 {name} 失败: {exc}"})

        duration = round(time.perf_counter() - started, 3)

        if failures:
            error_text = "; ".join(
                f"{f.get('label')} 期望 {f.get('expected')!r} 实际 {f.get('actual')!r}"
                for f in failures
            )
            out({"ev": "case_end", "case_id": case_id, "name": case_name,
                  "status": "failed", "duration": duration,
                  "request": request_repr, "response": response_repr,
                  "assertions": assertion_results, "error": error_text})
            raise AssertionError(f"[{case_name}] 断言失败: {error_text}")

        out({"ev": "case_end", "case_id": case_id, "name": case_name,
              "status": "passed", "duration": duration,
              "request": request_repr, "response": response_repr,
              "assertions": assertion_results, "error": ""})

    except AssertionError:
        raise
    except Exception as exc:  # noqa: BLE001
        duration = round(time.perf_counter() - started, 3)
        error_text = f"{type(exc).__name__}: {exc}"
        out({"ev": "log", "case_id": case_id, "level": "error",
              "message": traceback.format_exc(limit=3)})
        out({"ev": "case_end", "case_id": case_id, "name": case_name,
              "status": "error", "duration": duration,
              "request": request_repr, "response": response_repr,
              "assertions": assertion_results, "error": error_text})
        raise
