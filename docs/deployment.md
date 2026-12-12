# 部署与运行文档

## 1. 环境要求

| 项 | 要求 | 说明 |
|---|---|---|
| 操作系统 | Windows 10/11 或 Linux | 已在 Windows + Python 3.13.5 实测 |
| Python | ≥ 3.10 | 代码使用了 `X \| None` 类型语法 |
| Node.js | ≥ 18（仅打包前端需要） | 开发环境实测 v22.16.0 |
| 磁盘 | ≥ 500MB | 依赖 + 数据库 + 执行工作区 |
| 网络 | 首次装依赖需要 | Excel 扩展首次使用需联网下载一次 |

**不需要**安装 MySQL / Redis / RabbitMQ —— 数据库是单文件 DuckDB，消息靠进程内队列，定时任务跑在应用进程内。

---

## 2. 安装

```powershell
cd autotest-platform

# 方式一：uv（推荐，秒级完成）
uv venv .venv --python python
uv pip install --python .venv\Scripts\python.exe -r requirements.txt

# 方式二：pip
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

前端（可选，仓库里已含可直接用的构建产物时不必重装）：

```powershell
cd frontend
npm install
npm run build      # 产物 frontend/dist，后端会自动托管
```

> npm 若报 `EPERM`（Windows + 某些安全软件/受限环境），先把缓存指到项目内：
> `$env:npm_config_cache='<项目>\.npm-cache'`，再 `npm install`。

---

## 3. 启动

### 3.1 一键脚本（推荐）

```powershell
# 1) 生成演示数据（清库重建）
.venv\Scripts\python.exe scripts\seed_demo.py --reset

# 2) 启动 mock 被测服务(8899) + 后端(8000)
.\start.ps1
```

浏览器打开 <http://127.0.0.1:8000/>，账号 `admin / admin123`（另有 `tester / tester123`）。

### 3.2 手动启动

```powershell
# 终端 1：被测系统
.venv\Scripts\python.exe scripts\mock_server.py --port 8899

# 终端 2：后端（单进程！）
$env:PYTHONPATH = "<项目>\backend"
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### 3.3 前端开发模式

```powershell
cd frontend
npm run dev        # http://127.0.0.1:5173，/api 已代理到 8000
```

---

## 4. 目录与数据

```
data/autotest.duckdb      ← 全部业务数据（单文件）
data/*.duckdb.wal         ← 预写日志，正常关闭后会被合并
uploads/                  ← 上传的 Excel/CSV（数据集直接读这里）
runtime/workspace/run_N/  ← 每次执行的临时 pytest 工程
runtime/reports/run_N.log ← 每次执行的完整日志
.duckdb_ext/              ← DuckDB 扩展（excel 等），可随项目打包离线用
```

**备份**：停服后直接拷贝 `data/` 与 `uploads/` 即可；不停服时先调 `CHECKPOINT`：

```python
from app.db.session import checkpoint
checkpoint()
```

**迁移**：整个项目目录拷走即可在新机器运行（虚拟环境 `.venv` 需重建）。

---

## 5. 配置项

全部通过环境变量覆盖，前缀 `AUTOTEST_`，也可写进项目根目录 `.env`：

| 变量 | 默认值 | 说明 |
|---|---|---|
| `AUTOTEST_DEBUG` | `true` | 调试模式 |
| `AUTOTEST_DB_FILE` | `autotest.duckdb` | 数据库文件名（在 `data/` 下） |
| `AUTOTEST_DATA_DIR` | `./data` | 数据库目录 |
| `AUTOTEST_UPLOAD_DIR` | `./uploads` | 上传目录 |
| `AUTOTEST_RUNTIME_DIR` | `./runtime` | 执行工作区与日志 |
| `AUTOTEST_EXTENSION_DIR` | `./.duckdb_ext` | DuckDB 扩展目录 |
| `AUTOTEST_SECRET_KEY` | 内置默认值 | **生产必须改**，用于签发 token |
| `AUTOTEST_TOKEN_EXPIRE_MINUTES` | `720` | 登录有效期（分钟） |
| `AUTOTEST_MAX_CONCURRENT_RUNS` | `1` | 同时执行的批次数（DuckDB 单写者，建议 1） |
| `AUTOTEST_CASE_TIMEOUT_SECONDS` | `60` | 单条用例的 HTTP 超时 |
| `AUTOTEST_RUN_TIMEOUT_SECONDS` | `3600` | 整个批次超时后强杀 |

示例 `.env`：

```ini
AUTOTEST_SECRET_KEY=please-change-this-in-production
AUTOTEST_TOKEN_EXPIRE_MINUTES=1440
```

---

## 6. 生产部署建议

### 6.1 必须只跑一个进程

```bash
# ✅ 正确
uvicorn app.main:app --host 0.0.0.0 --port 8000
# ❌ 错误：DuckDB 单写者，多 worker 会争抢文件锁
uvicorn app.main:app --workers 4
```

需要更高并发时，正确做法是**把执行器拆成独立 worker**（见架构文档"可扩展方向"），而不是加 uvicorn worker。

### 6.2 Nginx 反向代理（注意 SSE）

```nginx
server {
    listen 80;
    server_name autotest.example.com;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }

    # 实时日志：必须关闭缓冲，否则事件会被攒着不发
    location /api/runs/ {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_buffering off;
        proxy_cache off;
        proxy_read_timeout 3600s;
    }
}
```

### 6.3 systemd（Linux）

```ini
[Unit]
Description=Autotest Platform
After=network.target

[Service]
Type=simple
WorkingDirectory=/opt/autotest-platform/backend
Environment=PYTHONPATH=/opt/autotest-platform/backend
Environment=AUTOTEST_SECRET_KEY=change-me
ExecStart=/opt/autotest-platform/.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
```

### 6.4 开机自启（Windows）

`start.ps1` 用"任务计划程序"注册，触发器选"登录时"，操作填 `powershell -ExecutionPolicy Bypass -File <路径>\start.ps1`。

---

## 7. 常见问题

**Q1：上传 `.xls` 报错？**
DuckDB 的 excel 扩展只支持 `.xlsx`。用 Excel 另存为 `.xlsx`。前端上传时会直接拦截并提示。

**Q2：数据集预览报"Excel 扩展加载失败"？**
首次使用需要联网下载扩展。离线环境请把已下载好的 `.duckdb_ext/` 目录一并拷贝过来。

**Q3：换机器后执行全部失败，报连接不上？**
环境配置里的 `base_url` 指向的是旧地址。去「环境配置」改成新地址（演示环境是 `http://127.0.0.1:8899`，记得先启动 `mock_server.py`）。

**Q4：定时任务没触发？**
三个检查点：① 任务是否启用；② 服务端日志里有没有 `已注册定时任务 schedule_N`；③ cron 是标准 5 段（分 时 日 月 周），别写成 6 段带秒。可以调 `GET /api/scheduler/jobs` 看当前注册的 job 和下次执行时间。

**Q5：页面打开是空白？**
检查 `frontend/dist` 是否存在。后端只在启动时检查该目录，重新 `npm run build` 后需要**重启后端**才能挂载。

**Q6：数据乱了想重来？**
`python scripts/seed_demo.py --reset` 会清库重建演示数据（会删除所有业务数据）。

---

## 8. 自检清单

部署完成后依次执行，全部通过即环境正常：

```powershell
.venv\Scripts\python.exe scripts\verify_duckdb.py   # 数据层 + Excel 链路
.venv\Scripts\python.exe scripts\verify_db.py       # ORM + 并发写
.venv\Scripts\python.exe scripts\verify_engine.py   # 执行内核端到端
.venv\Scripts\python.exe scripts\verify_api.py      # 34 项 API 验收
.venv\Scripts\python.exe scripts\live_check.py      # 对着真实服务冒烟
.venv\Scripts\python.exe scripts\verify_sse.py      # 实时日志
.venv\Scripts\python.exe scripts\verify_schedule.py # 定时任务（含真实 cron 触发）
```

> 注意：`verify_engine.py` / `verify_api.py` 会**清空数据库**后重建，跑完记得重新 `seed_demo.py --reset`。
