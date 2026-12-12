# Python 自动化测试用例管理与批量执行平台

[![CI](https://github.com/USERNAME/autotest-platform/actions/workflows/ci.yml/badge.svg)](https://github.com/USERNAME/autotest-platform/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.10%2B-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-0.168-009688)
![React](https://img.shields.io/badge/React-18-61dafb)
![DuckDB](https://img.shields.io/badge/DuckDB-2.0-fff000)
![License](https://img.shields.io/badge/License-MIT-green)

一个**零部署、可视化**的接口自动化测试平台：用例在网页上配置，点一下批量执行，执行过程实时滚动日志，跑完自动出报告和趋势图。

底层执行器是 **pytest**（生成真实的 pytest 工程在子进程里跑），数据库用 **DuckDB**（单文件、免安装、可以直接把本地 Excel 当数据源）。

## 目录

- [一、这个平台解决什么问题](#一这个平台解决什么问题)
- [二、功能一览](#二功能一览)
- [三、技术栈](#三技术栈)
- [四、快速开始](#四快速开始)
- [五、目录结构](#五目录结构)
- [六、核心设计](#六核心设计)
- [七、验证结果](#七验证结果)
- [八、接口一览](#八接口一览)
- [九、已知限制](#九已知限制)
- [十、后续可扩展](#十后续可扩展)
- [文档](#文档)
- [许可证](#许可证)

---

## 一、这个平台解决什么问题

大多数人做接口自动化的现状：脚本散在几十个文件里、靠 Excel 记录测哪些、每跑一次全靠人盯屏幕、失败了截图贴群里、人一走脚本就废。

平台把这一套收进一个 Web 系统：

| 痛点 | 平台做法 |
|---|---|
| 用例散落、无法复用 | 用例存库，按「项目 → 模块树 → 用例」组织，可打标签/优先级 |
| 非开发人员跑不了 | 表单化配置请求和断言，勾选后点「批量执行」 |
| 跑起来不知道进度 | SSE 实时日志，边跑边看每条用例的请求、响应、断言结果 |
| 失败原因靠猜 | 每条用例记录请求报文、响应报文、逐条断言对比（期望 vs 实际） |
| 没有历史可追溯 | 每次执行永久入库，出通过率趋势、失败排行 |
| 改了 Excel 数据要重新导入 | DuckDB 直接查询 `.xlsx`，改完保存下次执行就生效 |

---

## 二、功能一览

**用例资产**
- 项目 / 模块树 / 用例三级组织，支持子模块、未分类聚合
- 接口用例：方法、路径、请求头、Query、请求体（JSON / Form / Raw）
- 断言：状态码、JSON 路径、响应头、响应文本、响应耗时；操作符 12 种
- 变量提取：把响应里的值存成变量，供后续用例使用（链路测试）
- 数据驱动：一条用例挂一个 Excel/CSV 数据集，每行数据跑一次
- 优先级 P0~P3、标签、启用开关、用例说明
- **查看平台为这条用例生成的 pytest 代码**

**执行**
- 按勾选用例批量执行，或按套件执行
- 单条调试（不选环境也能跑，用默认环境）
- 子进程隔离 + 独立临时工作区 + 超时强杀 + 手动终止
- SSE 实时日志 + 完整日志落盘
- 失败用例自动重跑（预留 `--reruns` 位）

**报告**
- 批次详情：通过率、耗时、每条用例的请求/响应/断言明细
- 项目概览：用例数、执行次数、累计通过率、今日执行
- 通过率趋势（按天聚合）、通过/失败占比、失败最多的用例

**数据与环境**
- 环境：base_url、全局请求头、环境变量、默认环境互斥
- 数据集：上传 Excel/CSV、预览前 N 行、直接当参数源

**定时任务**
- 按标准 cron（分 时 日 月 周）定时跑套件，支持常用预设
- 可启用/停用、查看下次执行时间、立即执行一次
- 触发后走与手动执行完全相同的链路，结果进同一套报告

**文档**
- [使用手册](docs/usage.md)
- [架构设计说明](docs/architecture.md)
- [部署与运行文档](docs/deployment.md)
- [Docker 部署指南](docs/docker.md)

---

## 三、技术栈

| 层 | 选型 | 说明 |
|---|---|---|
| 后端框架 | FastAPI 0.168 | 异步、自带 OpenAPI 文档 |
| ORM | SQLAlchemy 2.1 + duckdb-engine | 用 `Sequences` 显式自增（duckdb 不支持 SERIAL） |
| 数据库 | **DuckDB 2.0** | 单文件、免安装、列存、原生读 Excel |
| 执行内核 | **pytest 9** + requests | 用例渲染成 pytest 工程，子进程执行 |
| 实时推送 | SSE (`EventSource`) | 单向推送足够，比 WebSocket 简单且自带重连 |
| 前端 | React 18.3 + TypeScript + Vite 6 | Vite 构建，非多页应用 |
| UI | Ant Design 5.29 | Table / Tree / Form.List / Descriptions 正好对口 |
| 图表 | ECharts 5 | 趋势折线 + 占比环形 |
| 状态 | Zustand | 只存登录态，够用不啰嗦 |

---

## 四、快速开始

### 1. 后端

```bash
cd autotest-platform

# 推荐用 uv（比 pip 快很多）
uv venv .venv --python python
uv pip install --python .venv/Scripts/python.exe -r requirements.txt

# 或者传统方式
# python -m venv .venv && .venv\Scripts\activate && pip install -r requirements.txt
```

### 2. 造演示数据 + 启动

```powershell
# 生成演示项目（电商系统，8 条用例，含 Excel 数据集）
.venv\Scripts\python.exe scripts\seed_demo.py --reset

# 启动 mock 被测服务（8899）和后端（8000）
.\start.ps1
```

浏览器打开 <http://127.0.0.1:8000/>，账号 `admin / admin123`。

> 后端已经会托管 `frontend/dist`，所以打包过前端就只需要一个端口。

### 3. 前端开发（可选）

```bash
cd frontend
npm install
npm run dev          # http://127.0.0.1:5173，/api 已代理到 8000
npm run build        # 产物进 dist/，后端自动托管
```

### 4. Docker 部署

```bash
docker compose build
docker compose up -d
docker compose ps          # 等两个服务都 healthy
```

浏览器打开 <http://127.0.0.1:8000/>。数据存放在命名卷里，`docker compose down` 不会丢。
详细步骤与踩坑说明见 [docs/docker.md](docs/docker.md)。

---

## 五、目录结构

```
autotest-platform/
├── backend/
│   └── app/
│       ├── api/
│       │   ├── deps.py            # 认证依赖（Header / query 取 token）
│       │   ├── serializers.py     # ORM → JSON
│       │   └── v1/
│       │       ├── auth.py        # 登录
│       │       ├── projects.py    # 项目 / 模块树 / 环境
│       │       ├── cases.py       # 用例 / 数据集（含上传与预览）
│       │       ├── runs.py        # 套件 / 执行 / SSE / 报告
│       │       └── schedules.py   # 定时任务
│       ├── core/
│       │   ├── config.py          # 全局配置（路径全部落在项目内）
│       │   └── security.py        # PBKDF2 口令 + HMAC token
│       ├── db/
│       │   ├── models.py          # 11 张表
│       │   └── session.py         # DuckDB 单写锁 + 幂等建表
│       ├── engine/                # ★ 执行内核
│       │   ├── assets/
│       │   │   └── _autotest_runtime.py   # 跑在工作区里的运行时
│       │   ├── renderer.py        # 用例 → pytest 工程
│       │   ├── executor.py        # 子进程 + 流式解析事件
│       │   ├── runner.py          # 编排：展开 → 执行 → 汇总入库
│       │   ├── broker.py          # 事件总线（SSE）
│       │   ├── dataset_reader.py  # Excel/CSV → DuckDB 查询
│       │   └── scheduler.py       # APScheduler 定时调度
│       ├── schemas.py             # Pydantic 请求模型
│       └── main.py                # 应用入口 + 静态托管
├── frontend/
│   └── src/
│       ├── api/                   # axios + 类型
│       ├── components/            # CaseDrawer / Chart
│       ├── layouts/MainLayout.tsx
│       ├── pages/                 # 登录 项目 用例 套件 执行 定时 报告 数据集 环境
│       └── stores/auth.ts
├── scripts/
│   ├── mock_server.py             # 本地被测系统（6 个接口）
│   ├── seed_demo.py               # 演示数据
│   ├── verify_duckdb.py           # 数据层技术验证
│   ├── verify_db.py               # ORM + 并发写验证
│   ├── verify_engine.py           # 执行内核端到端验证
│   ├── verify_api.py              # 接口层验收（34 项）
│   ├── verify_sse.py              # 实时日志验证
│   ├── verify_schedule.py         # 定时任务验证
│   └── live_check.py              # 对着真实服务冒烟
├── docs/                          # 使用手册 / 架构设计 / 部署 / Docker
├── docker/entrypoint.py           # 容器入口
├── .github/workflows/ci.yml       # GitHub Actions：后端验证 + 前端构建
├── Dockerfile · docker-compose.yml · .dockerignore
├── requirements.txt · start.ps1 · .env.example · LICENSE
├── data/                          # 运行后生成：DuckDB 数据库
├── runtime/                       # 运行后生成：执行工作区与日志
├── uploads/                       # 运行后生成：上传的 Excel/CSV
└── .duckdb_ext/                   # 运行后生成：DuckDB 扩展缓存
```

> `data/`、`runtime/`、`uploads/`、`.duckdb_ext/` 都是运行产物，已在 `.gitignore` 中忽略，
> 首次启动时由程序自动创建，不需要手动准备。

---

## 六、核心设计

### 6.1 执行内核：用例是数据，pytest 是执行器

```
用例(JSON)  ──渲染──►  runtime/workspace/run_12/
                          ├── _autotest_runtime.py   执行内核副本
                          ├── test_generated.py      一个用例一个 test 函数
                          └── pytest.ini
                                │
                                ▼  subprocess: python -m pytest -s
                           stdout 每行 ::AUTOTEST::{json}
                                │
                    ┌───────────┴────────────┐
                    ▼                        ▼
              broker.publish → SSE      解析 → run_case 入库
```

关键点：
- **生成的是真代码**。把 `runtime/workspace/run_N/` 整个目录拷走，`pytest` 一样能跑通——平台不是黑盒。
- **内核零依赖平台**。`_autotest_runtime.py` 只依赖 `requests`，不 import 平台任何模块，所以能在独立进程里自给自足。
- **事件走 stdout 而不是等结束后读报告**。这是「实时日志」的实现基础，pytest 的 json 报告插件拿不到实时性。

### 6.2 变量体系（三层）

| 写法 | 来源 | 用途 |
|---|---|---|
| `${env.base_url}` | 环境配置 | 换环境不用改用例 |
| `${var.token}` | 上一条用例 extract 出来的 | 登录 → 带 token 查订单 |
| `${row.username}` | 数据集当前行 | 数据驱动 |

整体只有一个占位符时**保留原始类型**（`{"qty": "${row.qty}"}` 得到数字而不是字符串）；断言里的期望值同样支持变量。

### 6.3 数据驱动

一条用例 + N 行 Excel = N 个执行项。函数名用 `uid`（`12#0`、`12#1`）保证唯一——**这是踩过的坑**：一开始只用 case_id 命名，后一个函数把前一个覆盖了，第一行数据凭空消失。

### 6.4 DuckDB 的三个约束与对策

| 约束 | 对策 |
|---|---|
| 单文件只允许一个写进程 | 固定单进程 uvicorn；执行器串行（信号量=1） |
| 扩展默认装到 `~/.duckdb`，可能无权限 | 显式 `extension_directory` 指到项目内，顺带支持离线打包 |
| 读 Excel 数字默认 DOUBLE（`200` → `200.0`） | 读数据集时 `all_varchar=true`，比对用宽松相等 |

另外：**不建物理外键**（OLAP 定位，分析查询无收益），**JSON 一律存 TEXT**（跨方言稳、可直接 grep 排查），**主键用显式 Sequence**（duckdb 不支持 SERIAL）。

### 6.5 数据库表

`sys_user` `project` `module` `environment` `dataset` `test_case` `suite` `suite_case` `run` `run_case` `schedule`

`run` 存批次汇总与用例快照，`run_case` 存逐条结果（请求/响应/断言/错误）。

---

## 七、验证结果

| 脚本 | 验证内容 | 结果 |
|---|---|---|
| `verify_duckdb.py` | 建表/聚合/读 Excel/Excel 建视图/导出 xlsx/ORM | 全部通过 |
| `verify_db.py` | 11 张表写入 + **6 线程并发写 62 行零冲突** | 全部通过 |
| `verify_engine.py` | 8 用例 → 9 执行项，覆盖正向/反向/失败/异常/token 传递/数据驱动/耗时断言 | 全部通过 |
| `verify_api.py` | 认证/项目/模块/环境/用例/执行/报告/套件/健康检查共 34 项 | 全部通过 |
| `live_check.py` | 真实服务：8 用例 → 11 执行项，通过率 90.9% | 通过 |
| `verify_sse.py` | 实时日志事件流：`case_start:11 / assert:22 / case_end:11 / run_end:1` | 通过 |
| `verify_schedule.py` | 定时任务：立即执行、**真实 cron 触发**、停用后清空 next_run_time | 通过 |

跑法：

```powershell
.venv\Scripts\python.exe scripts\verify_engine.py
.venv\Scripts\python.exe scripts\verify_api.py
```

---

## 八、接口一览

共 **41 条路径 / 54 个操作**，完整定义见在线文档 <http://127.0.0.1:8000/docs>。

| 分组 | 接口 |
|---|---|
| 认证 | `POST /auth/login`、`GET /auth/me` |
| 项目 | `GET/POST /projects`、`GET/PUT/DELETE /projects/{id}`、`GET /projects/{id}/modules` |
| 模块 | `POST /modules`、`PUT/DELETE /modules/{id}` |
| 环境 | `GET /projects/{id}/environments`、`POST /environments`、`PUT/DELETE /environments/{id}` |
| 用例 | `GET /projects/{id}/cases`、`POST /cases`、`GET/PUT/DELETE /cases/{id}`、`POST /cases/batch-delete`、`GET /cases/{id}/preview-code`、`POST /cases/{id}/debug` |
| 数据集 | `GET/POST /datasets`、`PUT/DELETE /datasets/{id}`、`POST /datasets/upload`、`GET /datasets/{id}/preview` |
| 套件 | `GET/POST /projects/{id}/suites`、`GET/PUT/DELETE /suites/{id}` |
| 执行 | `POST /runs`、`GET /runs`、`GET /runs/{id}`、`GET /runs/{id}/cases`、`GET /runs/{id}/stream`(SSE)、`GET /runs/{id}/log`、`GET /runs/{id}/code`、`POST /runs/{id}/cancel`、`DELETE /runs/{id}` |
| 定时任务 | `GET /projects/{id}/schedules`、`POST /schedules`、`PUT/DELETE /schedules/{id}`、`POST /schedules/{id}/run`、`POST /schedules/{id}/toggle`、`GET /scheduler/jobs` |
| 报告 | `GET /projects/{id}/stats`、`GET /projects/{id}/trend`、`GET /projects/{id}/top-failures` |
| 系统 | `GET /health` |

---

## 九、已知限制

1. **只支持 `.xlsx` / `.csv`**。DuckDB 的 excel 扩展不支持老式 `.xls`，请另存为 `.xlsx`。
2. **Excel 扩展首次使用需要联网下载**。之后缓存在 `.duckdb_ext/`，可随项目一起打包离线使用。
3. **后端必须单进程**（`uvicorn` 不要加 `--workers`）。DuckDB 单写者，多进程会文件锁冲突。
4. 未做用户注册与权限分级（预置 `admin` / `tester` 两个账号）。
5. 执行器为单机串行（`max_concurrent_runs=1`），未做分布式执行。
6. Docker 镜像配置已写好，但作者本机镜像源不可用，未完成实际构建验证（见 `docs/docker.md` 顶部说明）。

---

## 十、后续可扩展

- 导入 Postman Collection / OpenAPI，自动生成用例
- 导出为可进 CI 的 pytest 工程或 newman 命令
- 失败用例自动重跑 + 钉钉/企微通知
- 多执行机（把执行器抽成独立 worker，DB 换 MySQL）

---

## 文档

| 文档 | 内容 |
|---|---|
| [使用手册](docs/usage.md) | 从登录到建用例、批量执行、看报告、配定时任务，15 节可逐步跟随 |
| [架构设计](docs/architecture.md) | 分层架构、执行时序、关键设计决策与权衡、数据模型、风险与缓解 |
| [部署运行](docs/deployment.md) | 环境要求、安装启动、配置项、Nginx/SSE、systemd、常见问题 |
| [Docker 部署](docs/docker.md) | 镜像设计、构建启动、命名卷、七个常见问题 |

---

## 许可证

[MIT](LICENSE) © 2026 autotest-platform contributors
