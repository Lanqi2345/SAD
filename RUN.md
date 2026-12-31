# TripWise 本地开发与启动指南（Windows / PowerShell）

本文采用当前项目的开发方式：**Docker 只运行 PostgreSQL，本机 Uvicorn 运行后端，本机 Vite 运行前端**。

首次需要安装依赖、迁移数据库、导入初始资料；日常只需启动数据库、后端和前端，不必重复导入。已有数据库不需要清空。

## 1. 环境依赖与目录

| 依赖 | 本项目使用方式 |
| --- | --- |
| Docker Desktop | 启动后使用 Linux 容器，运行 `pgvector/pgvector:pg16` 数据库镜像 |
| Python 3.12 | 与 `backend/Dockerfile` 一致，用于本机后端及初始化脚本 |
| Node.js 22、npm | 与 `frontend/Dockerfile` 一致，用于安装和运行前端 |
| 项目源码 | 包含 `compose.yaml`、`backend/`、`frontend/`、`scripts/` 和 `data/` |

后端依赖来自 `backend/requirements.txt`，包括 FastAPI、Uvicorn、SQLAlchemy、Alembic、psycopg、httpx 等。前端依赖来自 `frontend/package.json` 和 `package-lock.json`，包括 Vue、Vite、Ant Design Vue 和 TypeScript。

**当前行程生成、景点推荐和攻略不依赖本地向量 RAG**，首次运行不需要安装 PyTorch、下载 Embedding 模型或建立向量索引。数据库仍使用 pgvector 镜像，因为已有迁移包含 vector 扩展；这不代表启动时会加载向量模型。

以下命令中的项目根目录，是包含 `compose.yaml` 的目录。本机当前路径为：

```powershell
Set-Location -LiteralPath 'D:\Project\SAD'
```

如果换了电脑或目录，请替换这个路径。本文统一使用已有的 `.venv-validation` 虚拟环境，通过其中的 `python.exe` 运行，不必激活虚拟环境。

可以先检查命令是否可用：

```powershell
py -3.12 --version
node --version
npm.cmd --version
docker compose version
```

> PowerShell 中使用 `npm.cmd` 可避免 `npm.ps1` 执行策略问题；使用虚拟环境的 Python 完整路径，也不需要调整 PowerShell 执行策略。

## 2. 首次安装：配置环境变量

先进入项目根目录，再执行：

```powershell
if (-not (Test-Path -LiteralPath '.env')) { Copy-Item -LiteralPath '.env.example' -Destination '.env' }
notepad .env
```

填写配置并保存，不要将真实密钥提交 Git。

| 配置项 | 作用及填写要求 |
| --- | --- |
| `POSTGRES_PASSWORD` | 必填，自行设置数据库密码。已有数据库应继续使用原密码 |
| `DATABASE_URL` | 当前标准本机方式可留空，由后端按数据库密码、主机等配置拼接连接地址 |
| `COOKIE_SECURE` | 本机 HTTP 开发使用 `false` |
| `AMAP_JS_KEY` | 高德 Web 端 JS API Key，用于地图 |
| `AMAP_JS_SECURITY_CODE` | 与 JS Key 对应的安全密钥 |
| `AMAP_WEB_SERVICE_KEY` | 高德 Web 服务 Key，用于地点搜索、定位与交通路线 |
| `DASHSCOPE_API_KEY` | 百炼模型接口 Key，用于 AI 行程及攻略 |
| `DASHSCOPE_MODEL`、`DASHSCOPE_BASE_URL` | 使用账号可用的模型及兼容接口地址，具体默认值见模板和 `providers.py` |
| `TAVILY_API_KEY`、`TRIPWISE_WEB_HOSTS` | 按需联网补充及攻略资料的配置；缺少时相关辅助功能会降级 |
| `TRIPWISE_DEBUG_TRACE` | 默认 `false`；调试生成过程时设为 `true` |

基础页面和本地景点查询可以不配置全部外部服务；完整的 AI 生成、地图和路线功能需要相应 Key。若自行填写了 `DATABASE_URL`，它优先于 `TRIPWISE_DB_HOST`，必须指向本机可连接的数据库地址，而不是容器内部的 `db` 主机名。

## 3. 首次安装：启动数据库

先打开 Docker Desktop，等待引擎就绪。在项目根目录执行：

```powershell
docker compose -f compose.yaml -f compose.dev.yaml up -d --wait db
docker compose -f compose.yaml -f compose.dev.yaml ps db
```

此命令**只启动数据库服务**，不会构建或启动 Docker 里的前后端。`compose.dev.yaml` 当前仅将数据库端口绑定到 `127.0.0.1:5432`，没有前后端源码挂载或热重载配置。

数据库用户、数据库名均为 `tripwise`，数据保存在 `postgres_data` 命名卷中。后续继续在同一项目目录使用相同 Compose 命令，避免因更换项目名连接到另一份数据卷。

首次创建空数据卷时，PostgreSQL 镜像会创建用户和数据库，**不会自动创建 TripWise 业务表，也不会自动导入景点资料**。

## 4. 首次安装：后端依赖、迁移与初始数据

仍在项目根目录执行：

```powershell
if (-not (Test-Path -LiteralPath '.venv-validation\Scripts\python.exe')) { py -3.12 -m venv .venv-validation }
.\.venv-validation\Scripts\python.exe -m pip install --upgrade pip
.\.venv-validation\Scripts\python.exe -m pip install -r backend/requirements.txt

$env:TRIPWISE_DB_HOST = '127.0.0.1'
.\.venv-validation\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head

.\.venv-validation\Scripts\python.exe scripts/import_knowledge.py data/chengdu-catalog.json
.\.venv-validation\Scripts\python.exe scripts/import_knowledge.py data/shanghai-catalog.json
```

如果没有 `py` 启动器，可在确认 `python --version` 是 Python 3.12 后，用 `python -m venv .venv-validation` 创建环境。

初始化的实际职责：

- **Alembic**：按 `backend/alembic/versions/` 的迁移创建或升级业务表及扩展。
- **导入脚本**：读取项目内 JSON，写入景点和结构化知识资料，不添加 `--index` 就不会构建向量索引。
- **初始数据**：成都 **8个景点＋8份资料**，上海 **9个景点＋9份资料**，合计 **17个景点＋17份资料**。
- **Uvicorn 启动**：不会自动执行上述迁移或导入。容器 API 的 Dockerfile 启动命令会先迁移，这与本机直接运行 Uvicorn 不同。

已有环境只需补执行尚未完成的步骤。导入脚本按地点 ID、来源和资料版本检查已有记录，不需要日常重复运行；同版本资料内容被改动时可能报版本冲突，应检查数据文件，不要清库处理。

### 验证初始化

```powershell
.\.venv-validation\Scripts\python.exe -m alembic -c backend/alembic.ini current

docker compose -f compose.yaml -f compose.dev.yaml exec -T db psql -U tripwise -d tripwise -c "SELECT city, COUNT(*) AS place_count FROM places GROUP BY city ORDER BY city; SELECT COUNT(*) AS document_count FROM knowledge_documents;"
```

在全新且只导入初始目录的数据库中，应看到成都8条、上海9条景点，知识资料总计17条。已有在线缓存或其他资料时，总数会更多，不能据此认定初始化失败。

## 5. 首次安装：前端依赖

在项目根目录执行：

```powershell
Set-Location frontend
npm.cmd ci
Set-Location ..
```

依赖安装完成后，按下一节启动前后端即可。不需要额外安装前端全局工具。

## 6. 日后每次启动：三个 PowerShell 终端

### 终端一：确保数据库运行

先打开 Docker Desktop，再执行：

```powershell
Set-Location -LiteralPath 'D:\Project\SAD'
docker compose -f compose.yaml -f compose.dev.yaml up -d --wait db
```

数据库已运行时可以跳过，重复执行不会清空数据。关机后第一次启动后端前，先确保这一步完成。

### 终端二：启动后端

```powershell
Set-Location -LiteralPath 'D:\Project\SAD'
$env:TRIPWISE_DB_HOST = '127.0.0.1'
.\.venv-validation\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8000
```

健康检查地址：`http://127.0.0.1:8000/api/health`。后端启动时会把之前未完成的生成任务标记为中断，不会自动恢复这些任务。

当前规划与攻略共享每个 API 进程的两个执行名额，运行和等待合计最多 12 个任务。默认规划执行超时为 360 秒，攻略为 300 秒；计时从取得执行名额后开始，不包含此前的排队等待。两者是停止执行的上限，不是实际完成耗时或 P95 达标证明。模型、地图调用及 token 预算还会独立限制任务。

### 终端三：启动前端

```powershell
Set-Location -LiteralPath 'D:\Project\SAD\frontend'
npm.cmd run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

浏览器打开 **http://127.0.0.1:5173**。Vite 将 `/api` 和地图代理请求转发到本机8000端口，不需要同时启动 Docker 中的 `api` 和 `web`。

日常启动不需要重新建虚拟环境、安装依赖、导入资料、重建索引或构建 Docker 镜像。

## 7. 修改代码后、重启及关闭

| 修改内容 | 需要做什么 |
| --- | --- |
| 后端 Python 代码 | `--reload` 通常自动重载；没有生效时按 Ctrl+C 后重跑后端命令 |
| 前端 Vue / CSS / TypeScript | Vite 通常热更新，必要时刷新页面 |
| `.env` | 停止并重新启动对应前后端进程；后端读取项目根目录 `.env` |
| 后端依赖文件 | 停止后端，重新执行对应 `pip install -r ...`，再启动 |
| 前端依赖或锁文件 | 停止前端，进入 `frontend` 执行 `npm.cmd ci`，再启动 |
| 新增数据库迁移 | 数据库保持运行，停止后端，执行 `alembic ... upgrade head` 后再启动 |
| 已保存的旧行程 | 代码更新不会自动重排，按需要重新生成、重排或保存 |

停止前端、后端：分别在对应终端按 **Ctrl+C**。

需要停止数据库时，在项目根目录执行：

```powershell
docker compose -f compose.yaml -f compose.dev.yaml stop db
```

`stop db` 保留数据。不要把删除数据卷作为日常关闭或更新步骤。

## 8. 常见启动问题与日志

**后端报 `localhost:5432 connection refused`**：先检查 Docker Desktop 和数据库容器，而不是重新导入数据：

```powershell
docker compose -f compose.yaml -f compose.dev.yaml ps db
docker compose -f compose.yaml -f compose.dev.yaml logs --tail 40 db
Test-NetConnection 127.0.0.1 -Port 5432
```

**密码认证失败**：核对 `.env` 与已有数据库密码。仅修改 `.env` 不会修改数据卷中已经初始化的 PostgreSQL 用户密码。

**提示业务表不存在**：确认连接到了正确数据库，然后执行第4节的 Alembic 迁移命令。

**8000或5173端口被占用**：先检查是否已有同一服务的旧终端，停止旧进程后再启动，不要重复开启多个后端。

**生成过程需要调试**：在项目根目录 `.env` 设置 `TRIPWISE_DEBUG_TRACE=true`，重启后端，重新生成一次。日志位于 `logs/generation/<UTC时间_任务ID>/events.jsonl`；关闭开关不会删除已有日志。日志生成失败不应阻断业务。

在项目根目录查看最新任务日志：

```powershell
$latestTrace = Get-ChildItem -LiteralPath './logs/generation' -Directory | Sort-Object Name -Descending | Select-Object -First 1
if ($latestTrace) {
    Get-Content -LiteralPath (Join-Path $latestTrace.FullName 'events.jsonl') -Encoding utf8 -Wait
}
```

目录尚不存在时，先启用日志并执行任务；多任务并发时按提交返回的任务 ID 查找目录。Mock 或历史日志只对应其运行版本，不能据此推断当前真实外部接口表现。记录会尽量脱敏，但自由文本仍需人工检查，分享前移除私人行程与凭据信息。

## 9. tests 目录是什么，什么时候运行

`backend/tests/` 是后端自动化测试，不是启动程序。日常浏览或生成行程不会自动执行这些文件。

| 文件 / 分组 | 主要检查内容 |
| --- | --- |
| `test_autonomous_flow.py`、`test_simplified_core.py` | AI优先调用顺序、简化需求、统一排程及有限取舍 |
| `test_constraints.py`、`test_experience_windows.py` | 时间范围、重叠、锁定、建议体验时段与时间预留 |
| `test_scoped_edit_and_meals.py`、`test_optional_meals_and_preview.py` | 当前未保存草稿重排、锁定保护、用餐、范围外日期不变 |
| `test_external_and_agents.py`、`test_route_identity_consistency.py` | 模拟高德/AI接口、路线选择与缓存一致性、阻断错误禁止保存 |
| `test_latest_identity_regression.py`、`test_pending_itinerary_regression.py`、`test_pending_confirmation_and_transport.py` | 历史真实响应回放、景点身份匹配、pending及确认机制 |
| `test_actual_street_duplicates.py`、`test_candidate_regressions.py` | 同一体验去重、景区归并及地理分组 |
| `test_recommendation_stages.py` | 多兴趣推荐、本地与高德优先、按需联网及缓存 |
| `test_confirmed_daily_guides.py`、`test_guide_schedule_and_park_identity.py` | 确认后攻略、按天保存重试、版本隔离、攻略与实际时间一致 |
| `test_initial_response_regression.py`、`test_planning_quality_policy.py` | 原始AI响应解析、修复范围、token预算及异常分类 |
| `test_pool_and_day_coverage.py`、`test_travel_pipeline.py` | 候选质量、覆盖和体验评估，包含部分旧实现兼容检查 |
| `test_generation_trace.py` | 调试日志开关、实际请求记录及敏感信息脱敏 |
| `test_api_postgres.py` | 需要独立测试数据库的接口集成测试；部分用例涉及旧向量功能 |
| `fixtures/`、`tripwise_fixtures.py` | 固定响应、历史样本和公共测试数据，供测试复用 |
| `__pycache__/` | Python自动生成的缓存，不需要手动编辑 |

大多数测试使用 Mock / 固定数据，不调用真实高德、百炼或Tavily。通过测试表示覆盖的代码行为符合预期，不代表真实外部接口已验证。部分文件保留旧行为检查，不能将其当作当前主流程说明。

需要运行某个测试文件时，先安装测试依赖，然后在项目根目录指定文件运行：

```powershell
.\.venv-validation\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
$env:PYTHONPATH = (Join-Path (Get-Location).Path 'backend')
.\.venv-validation\Scripts\python.exe -m pytest backend/tests/test_route_identity_consistency.py -q
```

不要将业务数据库地址填入 `TRIPWISE_TEST_DATABASE_URL`。`test_api_postgres.py` 仅适合已经迁移完成的独立、可丢弃测试库；未配置时自动跳过。仅旧向量测试需要额外的可选RAG依赖和模型，普通开发不需要为此安装。

当前架构、状态及确认边界见 [项目说明](README.md)；实验结果与版本边界见 [PoC 结果索引](experiments/RESULTS.md)。
