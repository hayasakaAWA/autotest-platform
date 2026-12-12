# 架构设计说明

> 本文用于毕业论文的"系统设计"章节与答辩讲解，重点说明**为什么这样设计**，而不只是罗列模块。

---

## 1. 系统定位

平台解决的是"测试资产的管理与执行调度"问题，不是测试框架本身：

| 层次 | 由谁负责 |
|---|---|
| 一条请求怎么发、断言怎么判 | **pytest + requests**（执行内核） |
| 哪些用例、何时跑、跑完怎么追溯 | **本平台** |

因此平台的设计目标排序是：

1. **执行必须真实**：不能自己发明一套执行语义，必须落到真实 pytest 上；
2. **过程必须可见**：批量执行时用户要看得到进度，而不是等 3 分钟后一个结果；
3. **结果必须可追溯**：每次执行的请求、响应、断言明细永久留痕；
4. **部署必须简单**：毕设/教学场景没有 DBA，不能要求装 MySQL。

---

## 2. 总体架构

```
┌──────────────────────────────────────────────────────────────┐
│                        浏览器 (React SPA)                      │
│   antd 组件 + axios 拦截器 + EventSource(SSE) + ECharts        │
└───────────────┬──────────────────────────────┬───────────────┘
                │ REST /api/**                 │ SSE /api/runs/{id}/stream
┌───────────────▼──────────────────────────────▼───────────────┐
│                     FastAPI 应用（单进程）                      │
│  ┌─────────────┬─────────────┬─────────────┬───────────────┐ │
│  │ 认证        │ 用例/模块    │ 执行/报告    │ 定时任务       │ │
│  │ JWT-like    │ CRUD        │ 触发/查询    │ APScheduler   │ │
│  └─────────────┴─────────────┴─────────────┴───────────────┘ │
│  ┌──────────────────────────────────────────────────────────┐ │
│  │              执行引擎 engine/                             │ │
│  │  renderer  用例JSON → pytest 工程（真实 .py 文件）         │ │
│  │  executor  子进程 + 流式解析 ::AUTOTEST:: 事件             │ │
│  │  runner    展开数据 → 调度 → 汇总入库                      │ │
│  │  broker    内存事件总线 → SSE                             │ │
│  └──────────────────────────────────────────────────────────┘ │
└───────────────┬──────────────────────────────▲───────────────┘
                │ SQLAlchemy                   │ subprocess
┌───────────────▼──────────────┐   ┌───────────┴───────────────┐
│  DuckDB（单文件）             │   │  pytest 进程（每次执行一个）│
│  data/autotest.duckdb        │   │  runtime/workspace/run_N/  │
│  + 直接查询 uploads/*.xlsx   │   │  ├ _autotest_runtime.py    │
└──────────────────────────────┘   │  ├ test_generated.py       │
                                   │  └ pytest.ini              │
                                   └───────────┬───────────────┘
                                               │ HTTP
                                   ┌───────────▼───────────────┐
                                   │  被测系统（本地 mock:8899）│
                                   └───────────────────────────┘
```

---

## 3. 分层职责

| 层 | 目录 | 职责 | 关键约束 |
|---|---|---|---|
| 接入层 | `api/v1/*` | 参数校验、鉴权、序列化 | 不写业务逻辑，不直接拼 SQL |
| 领域层 | `engine/runner.py` | 执行编排：展开用例、调度、汇总 | 唯一的执行入口 |
| 适配层 | `engine/renderer.py` `executor.py` | 用例 ⇄ pytest 的双向翻译 | 与 Web 层完全解耦 |
| 数据层 | `db/models.py` `session.py` | ORM、会话、单写锁 | 所有写操作串行 |
| 表现层 | `frontend/src` | 交互与可视化 | 只通过 REST/SSE 通信 |

分层的关键收益：**执行引擎可以脱离 Web 单独使用**（`runner.run_sync()` 在脚本里直接调），这也是 `verify_engine.py` 能独立验证的原因。

---

## 4. 核心流程：一次批量执行

```
用户点「批量执行」
   │
   ├─ POST /api/runs  {project_id, case_ids[], environment_id}
   │      └─ runner.create_run()      写 run 表，status=pending
   │      └─ runner.dispatch()        起后台线程，信号量保证同一时刻只跑一个批次
   │
   └─ 前端 navigate 到 /runs/{id}，立刻建立 SSE 连接
          │
          ▼
   runner._execute(run_id)
       ├─ 读用例 + 环境 + 数据集
       ├─ expand_cases()   数据驱动：一行数据 = 一个执行项（uid=12#0）
       ├─ renderer.build_workspace()
       │      runtime/workspace/run_N/
       │        _autotest_runtime.py     ← 内核副本
       │        test_generated.py        ← 一个用例一个 test 函数
       │        pytest.ini
       ├─ executor.execute_async()
       │      python -m pytest -s -q
       │          │
       │          ├─ 每行 stdout：::AUTOTEST::{"ev":"case_start",...}
       │          ├─ 解析 → broker.publish → SSE → 前端滚动日志
       │          └─ 同时写 runtime/reports/run_N.log
       └─ _finalize()      汇总 passed/failed，写 run_case 明细，更新 run 统计
```

**为什么不用 pytest-json-report 之类的插件？**
因为它只能在执行结束后给出结果，拿不到实时性。实时日志是平台的核心体验，必须让用例在执行过程中主动上报事件。

---

## 5. 关键设计决策

### 5.1 用例存 JSON，执行时渲染成代码（而非纯代码或纯配置）

| 方案 | 优点 | 缺点 |
|---|---|---|
| 只存 Python 代码 | 灵活 | 非开发人员无法使用，无法审计 |
| 只存表单配置 + 自研执行器 | 简单 | 脱离生态，断言/重试/并发都要自己造 |
| **存 JSON，渲染成 pytest**（本方案） | 两者兼得，且产物可脱离平台运行 | 渲染层要处理转义与命名 |

渲染产物是真实可运行的工程，拷走 `pytest` 照样跑，这既证明了"平台不是黑盒"，也让平台有能力把用例"降级导出"到 CI。

### 5.2 实时日志走 stdout 事件流（而非 WebSocket/轮询数据库）

- 走 **stdout NDJSON**：pytest 与执行器天然共用一个管道，无需额外端口与协议；
- 传输用 **SSE**：单向推送足够，浏览器自带重连，比 WebSocket 少一层握手与心跳；
- **日志不进数据库**：DuckDB 是单写者，每来一条日志写库会把整个批次卡死；过程数据落文件、结果数据入库，职责清晰。

> 踩坑记录：pytest 的进度点号（`.`）是不换行直接写 stdout 的，会与事件行粘成 `.::AUTOTEST::{...}`。因此解析时不能 `startswith`，必须定位前缀位置并剥离噪声——否则 11 条 `case_start` 会丢 10 条。

### 5.3 三层变量体系

| 语法 | 来源 | 解决什么 |
|---|---|---|
| `${env.base_url}` | 环境配置 | 一套用例跑多环境 |
| `${var.token}` | 前序用例 extract | 登录态传递（链路测试） |
| `${row.user}` | 数据集当前行 | 数据驱动 |

实现要点：
- 整体只有一个占位符时**保留原始类型**（`"%{row.qty}"` 得到数字而非字符串）；
- 断言里的期望值也参与替换，否则数据驱动无法按行校验；
- 未解析成功的占位符原样保留，避免静默变成空串掩盖问题。

### 5.4 DuckDB 的三条约束及对策

| 约束 | 影响 | 对策 |
|---|---|---|
| 单文件只允许一个写进程 | 多 worker 部署必然冲突 | 固定单进程 + 进程内全局可重入锁串行所有会话 |
| 扩展默认装 `~/.duckdb` | 无权限环境直接报错 | 显式配置 `extension_directory` 到项目内，顺带支持离线打包 |
| Excel 数值默认推断为 DOUBLE | `200` 读成 `200.0`，断言假失败 | 读数据集时 `all_varchar=true`，比较用宽松相等 |

### 5.5 表结构取舍

- **不建物理外键**：DuckDB 面向分析，外键对查询无收益，反而给批量插入带来顺序依赖；关联由应用层保证，ER 图照常标注。
- **JSON 一律存 TEXT**：跨方言稳定，且出问题时可以直接 grep 日志/库里内容排查。
- **主键显式 Sequence**：duckdb-engine 不支持 `SERIAL`，必须 `Column(Integer, Sequence("x_id_seq"), primary_key=True)`。
- **结果表只追加**：`run_case` 不更新，符合列存追加友好的特性。

---

## 6. 数据模型

```
project ─┬─< module (parent_id 自关联，树)
         ├─< environment
         ├─< dataset  ──────► uploads/*.xlsx（DuckDB read_xlsx 直接读）
         ├─< test_case ──► dataset_id（数据驱动）
         ├─< suite ─< suite_case >─ test_case
         ├─< schedule（cron → suite）
         └─< run ─< run_case
```

| 表 | 说明 | 关键字段 |
|---|---|---|
| `sys_user` | 用户 | `password_hash`(PBKDF2) |
| `project` | 项目 | `code` |
| `module` | 模块树 | `parent_id`（0=根） |
| `environment` | 环境 | `base_url` `headers` `variables` `is_default` |
| `dataset` | 数据集 | `source_type` `file_path` `sheet` |
| `test_case` | 用例 | `method` `path` `body` `assertions` `extracts` `dataset_id` |
| `suite` / `suite_case` | 套件与关联 | `sort`（执行顺序） |
| `schedule` | 定时任务 | `cron` `last_run_id` |
| `run` | 执行批次 | `status` `passed/failed` `case_ids` `snapshot` |
| `run_case` | 用例结果 | `status` `request` `response` `assertions` `error` |

`run.snapshot` 保存本次执行时的用例快照：**即使用例后来被改了，历史报告依然可以还原当时的配置**。

---

## 7. 技术风险与缓解

| 风险 | 缓解措施 | 验证方式 |
|---|---|---|
| DuckDB 并发写冲突 | 全局锁串行 + 单执行器信号量 | `verify_db.py`：6 线程 × 10 次并发写，62 行零错误 |
| 子进程失控/卡死 | 批次超时（默认 3600s）强杀 + 手动终止 | `executor.cancel()` 按批次登记进程句柄 |
| Excel 扩展离线不可用 | 扩展目录随项目打包 | `.duckdb_ext/` 可整体拷贝 |
| 数据驱动展开重名 | 函数名用 `uid`（`12#0`）保证唯一 | `verify_engine.py`：2 行数据 → 2 个通过项 |
| 事件丢失（点号污染） | 定位前缀切片而非 `startswith` | `verify_sse.py`：`case_start:11 / case_end:11` |
| 定时任务重复注册 | job id 固定为 `schedule_{id}`，改动先 remove 再 add | `verify_schedule.py`：停用后 `next_run_time=None` |

---

## 8. 可扩展方向

| 方向 | 改动面 | 说明 |
|---|---|---|
| 分布式执行 | 把 `executor` 抽成独立 worker，DB 换 MySQL | 引擎已与 Web 解耦，改动集中在 `runner` |
| 导入 Postman / OpenAPI | 新增 `importers/`，产出用例 JSON | 与 Postman 从"竞品"变"上游" |
| UI 自动化 | 新增一种 `case_type`，渲染出 Selenium 用例 | 渲染器是策略模式，扩展成本低 |
| 权限分级 | `sys_user.role` 已有，补依赖注入即可 | |
