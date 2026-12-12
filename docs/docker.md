# Docker 部署指南

> **当前状态提醒**：这份配置已写好并通过语法检查，但**没有在本机完成实际构建验证**。
> 原因是这台机器的 Docker 只配了一个镜像加速站 `docker.xuanyuan.me`，拉基础镜像时它返回
> `403 Forbidden：免费节点当前繁忙`，`python:3.13-slim` 和 `node:22-alpine` 都没拉下来。
> 解决镜像源后（见第 2 节）即可正常构建。

---

## 1. 已经准备好的文件

```
autotest-platform/
├── Dockerfile              # 两阶段构建：node 打包前端 → python 跑后端
├── docker-compose.yml      # 编排：platform(8000) + mock(8899)
├── .dockerignore           # 排除 .venv / node_modules / data / runtime
└── docker/
    └── entrypoint.py       # 容器入口：先补种子数据，再启动 uvicorn
```

### 镜像设计要点

| 设计 | 原因 |
|---|---|
| **两阶段构建** | 前端在 `node:22-alpine` 里打包，产物只带 `dist/` 进运行镜像，最终镜像不含 node_modules |
| **依赖单独一层** | `COPY requirements.txt` 后立刻 `pip install`，改业务代码不会触发重装依赖 |
| **单进程启动** | DuckDB 是单写者数据库，多 worker 会争抢文件锁 |
| **entrypoint 用 Python 而非 sh** | 避开 Windows 下 CRLF 换行导致 `/bin/sh: no such file` 的坑 |
| **数据用命名卷** | Windows 的 bind mount 走 virtiofs，DuckDB 的文件锁在上面不可靠 |
| **扩展用独立卷** | DuckDB 扩展是平台相关二进制，宿主机的 `windows_amd64` 版在 Linux 容器里不能用 |

---

## 2. 第一步：解决镜像源（当前唯一的拦路石）

你机器上的 `~/.docker/daemon.json` 只配了一个 mirror，且已失效。两种改法：

### 改法 A：多配几个 mirror（推荐）

Docker Desktop → 右上角齿轮 **Settings** → **Docker Engine**，把 JSON 改成：

```json
{
  "builder": {
    "gc": { "defaultKeepStorage": "20GB", "enabled": true }
  },
  "experimental": false,
  "registry-mirrors": [
    "https://docker.1ms.run",
    "https://docker.m.daocloud.io",
    "https://docker.xuanyuan.me"
  ]
}
```

点 **Apply & Restart**，等引擎重启完成。

### 改法 B：换不了配置就手动拉取再打标签

```powershell
docker pull docker.m.daocloud.io/library/python:3.13-slim
docker tag  docker.m.daocloud.io/library/python:3.13-slim python:3.13-slim

docker pull docker.m.daocloud.io/library/node:22-alpine
docker tag  docker.m.daocloud.io/library/node:22-alpine node:22-alpine

# 基础镜像本地有了之后，构建时不再去远端解析元数据
docker compose build --pull=false
```

可用镜像站（按需替换）：`docker.m.daocloud.io`、`docker.1ms.run`、`dockerpull.org`、`docker.1panel.live`。

> 验证是否修好：`docker pull hello-world` 能成功下载即 OK。

---

## 3. 构建与启动

```powershell
cd autotest-platform

# 构建（第一次会比较久：拉基础镜像 + 装 Python 依赖 + 打包前端）
docker compose build

# 启动
docker compose up -d

# 看状态，等待 STATUS 变成 healthy
docker compose ps
```

启动后会依次发生：

1. `mock` 容器先起，健康检查通过（`/api/ping` 返回 200）；
2. `platform` 容器起，入口脚本先执行 `seed_demo.py` 写入演示数据（`AUTOTEST_SEED=1` 时）；
3. uvicorn 在容器内 `0.0.0.0:8000` 启动；
4. 健康检查通过后 `docker compose ps` 显示 `healthy`。

访问：

| 地址 | 说明 |
|---|---|
| <http://127.0.0.1:8000/> | 平台首页，账号 `admin / admin123` |
| <http://127.0.0.1:8000/docs> | 接口文档 |
| <http://127.0.0.1:8899/api/ping> | 被测系统探活 |

---

## 4. 验证部署是否真的可用

不只是看容器起来了，要确认整套链路通：

```powershell
# 1) 健康检查
curl http://127.0.0.1:8000/api/health

# 2) 登录拿 token
curl -X POST http://127.0.0.1:8000/api/auth/login `
  -H "Content-Type: application/json" `
  -d "{\"username\":\"admin\",\"password\":\"admin123\"}"

# 3) 在页面里点一次「批量执行」，确认 11 个执行项、通过率 90.9%
```

页面里跑通一次批量执行，且日志实时滚动，就说明：

- 前端静态资源挂载正常
- 数据库读写正常
- 子进程 pytest 能在容器内正常启动
- SSE 实时链路正常

> 如果执行全部失败、报连不上 `http://mock:8899`，说明 mock 容器没起来或不在同一网络，先 `docker compose logs mock`。

---

## 5. 常用命令

```powershell
docker compose up -d               # 启动
docker compose down                # 停止并删除容器（命名卷保留，数据不丢）
docker compose down -v             # 停止并连数据一起删（谨慎，会清空数据库）
docker compose restart platform    # 只重启平台
docker compose logs -f platform    # 跟踪日志
docker compose ps                  # 查看状态
docker compose build --no-cache    # 彻底重建镜像
```

### 看数据（命名卷里的文件）

```powershell
# 进容器看
docker compose exec platform ls -lh /app/data

# 把数据库拷出来
docker cp autotest-platform:/app/data/autotest.duckdb .\backup.duckdb

# 把上传的 Excel 拷出来
docker cp autotest-platform:/app/uploads ./uploads-backup
```

### 重置演示数据

```powershell
docker compose down -v
docker compose up -d
```

---

## 6. 生产环境要改的三处

```yaml
environment:
  AUTOTEST_SECRET_KEY: "换成随机长字符串"   # ① 必须改，否则 token 可被伪造
  AUTOTEST_SEED: "0"                      # ② 关掉自动种子数据
```

③ **接真实被测系统**：删掉 `mock` 服务，进平台「环境配置」把 base_url 改成真实地址。

`.env` 文件方式（compose 会自动读取同目录 `.env`）：

```ini
AUTOTEST_SECRET_KEY=9f2a7c1e4b8d6a3f5e0c2b7d9a1f8e6c
AUTOTEST_SEED=0
```

### Nginx 反代（注意 SSE 必须关缓冲）

```nginx
server {
    listen 80;
    server_name autotest.example.com;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
    }

    # 实时日志：不关缓冲的话事件会被攒着，页面看不到滚动
    location /api/runs/ {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_buffering off;
        proxy_read_timeout 3600s;
    }
}
```

---

## 7. 常见问题

**Q1：`failed to resolve source metadata ... 403 Forbidden`**
镜像加速站挂了。见第 2 节换 mirror 或手动 pull + tag。

**Q2：容器起来了但页面 404 / 空白**
检查前端产物是否正确进入镜像：

```powershell
docker compose exec platform ls /app/frontend/dist
```

应该有 `index.html` 和 `assets/`。若为空，说明多阶段构建的 `COPY --from=frontend` 没生效，重新 `docker compose build --no-cache`。

**Q3：执行用例全部失败，报连不上 base_url**
容器里 `127.0.0.1` 指的是容器自己。演示数据里已用 `AUTOTEST_MOCK_URL=http://mock:8899` 写成服务名；如果你手动改过环境配置，注意别写回 `127.0.0.1`。

**Q4：`Could not set lock on file ... .duckdb`**
说明有两个进程在写同一个库。常见原因：① 你改了 compose 加 `--workers`；② 把宿主机已有服务也在跑，同时容器也挂同一个库。确认只有 `platform` 一个写者。

**Q5：读 Excel 报「Excel 扩展加载失败」**
容器首次使用需要联网下载 `excel` 扩展，下载后存在 `autotest-ext` 卷里。若构建/运行环境完全离线，需要在有网环境先跑一次，再 `docker save` 整个镜像 + 导出 ext 卷。

**Q6：镜像太大**
当前约 500MB（python-slim + 依赖 + 前端产物）。想再小可以换 `python:3.13-alpine`，但 alpine 下 duckdb 的 wheel 需要自己验证兼容性，不建议。

**Q7：端口被占用**
`docker compose ps` 看映射，或改 `ports: "8001:8000"`。注意平台内部端口固定 8000，只改宿主机侧。

---

## 8. 不用 Compose 也能跑（单容器）

```powershell
docker build -t autotest-platform:1.0 .

docker run -d --name autotest-platform `
  -p 8000:8000 `
  -e AUTOTEST_SECRET_KEY=change-me `
  -e AUTOTEST_SEED=1 `
  -v autotest-data:/app/data `
  -v autotest-uploads:/app/uploads `
  -v autotest-runtime:/app/runtime `
  -v autotest-ext:/app/.duckdb_ext `
  autotest-platform:1.0
```

单容器模式下没有 mock 服务，演示数据里的 base_url 会指向 `http://mock:8899`（解析不到）。
要么改成宿主机的 `http://127.0.0.1:8899` 并在宿主机跑 `scripts/mock_server.py`，要么直接用 compose。
