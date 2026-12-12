"""本地 mock 被测服务。

平台演示不能依赖外网，所以自带一个“被测系统”。它同时被种子数据和验证脚本使用：
  POST /api/login     登录，返回 token
  GET  /api/profile   需要 Authorization，验证跨用例变量传递
  GET  /api/orders    订单列表
  GET  /api/slow      慢接口，验证耗时断言
  GET  /api/boom      故意 500，验证失败用例的表现

单独启动：python scripts/mock_server.py --port 8899
"""
from __future__ import annotations

import argparse
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TOKENS: set[str] = set()

# 演示账号：数据集驱动时会用到多条，方便展示“同一用例跑多组数据”
USERS = {
    "admin": "admin123",
    "admin2": "admin123",
    "guest": "guest123",
}

ORDERS = [
    {"id": 1, "no": "SO20260001", "amount": 199.0, "status": "paid"},
    {"id": 2, "no": "SO20260002", "amount": 88.5, "status": "unpaid"},
]


class Handler(BaseHTTPRequestHandler):
    server_version = "MockShop/1.0"

    def log_message(self, *args) -> None:  # 静音，避免污染 pytest 输出
        pass

    # ---------------------------------------------------------------- utils
    def _json(self, code: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        try:
            return json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return {}

    def _authed(self) -> bool:
        auth = self.headers.get("Authorization") or ""
        token = auth[7:] if auth.lower().startswith("bearer ") else auth
        return token in TOKENS

    @property
    def route(self) -> str:
        return self.path.split("?")[0].rstrip("/") or "/"

    # ---------------------------------------------------------------- POST
    def do_POST(self) -> None:
        route = self.route
        data = self._read_body()

        if route == "/api/login":
            user = str(data.get("user") or "")
            if USERS.get(user) == data.get("pwd"):
                token = f"tk_{int(time.time() * 1000)}"
                TOKENS.add(token)
                return self._json(200, {
                    "code": 0, "msg": "ok",
                    "data": {"token": token, "user": {"id": 1, "name": "管理员"}},
                })
            return self._json(401, {"code": 1001, "msg": "用户名或密码错误", "data": None})

        if route == "/api/orders":
            if not self._authed():
                return self._json(401, {"code": 1002, "msg": "未登录"})
            return self._json(200, {"code": 0, "msg": "ok", "data": {"id": 99, "no": "SO20260099"}})

        return self._json(404, {"code": 404, "msg": f"未找到 {route}"})

    # ---------------------------------------------------------------- GET
    def do_GET(self) -> None:
        route = self.route

        if route == "/api/ping":
            return self._json(200, {"code": 0, "msg": "pong"})

        if route == "/api/profile":
            if not self._authed():
                return self._json(401, {"code": 1002, "msg": "未登录"})
            return self._json(200, {"code": 0, "data": {"id": 1, "name": "管理员", "roles": ["admin"]}})

        if route == "/api/orders":
            if not self._authed():
                return self._json(401, {"code": 1002, "msg": "未登录"})
            return self._json(200, {"code": 0, "msg": "ok", "total": len(ORDERS), "data": ORDERS})

        if route == "/api/slow":
            time.sleep(1.2)
            return self._json(200, {"code": 0, "msg": "slow ok"})

        if route == "/api/boom":
            return self._json(500, {"code": 5000, "msg": "服务器内部错误"})

        return self._json(404, {"code": 404, "msg": f"未找到 {route}"})


def start(port: int = 8899, host: str = "127.0.0.1") -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer((host, port), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8899)
    ap.add_argument("--host", default="127.0.0.1")
    args = ap.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"mock 被测服务已启动: http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()
