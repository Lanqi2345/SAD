# TripWise（旅智行）

面向个人自由行游客的智能旅游行程规划与管理系统。用户输入目的地、日期、旅行节奏和兴趣，可直接生成行程，也可先指定景点与固定活动；随后查看地图、编辑或局部重排，并确认正式方案、按需生成详细攻略。

## 功能概览

- **旅行与账号**：浏览器游客身份、个人偏好、旅行管理和景点收藏；后端提供注册、登录与退出接口，普通用户完整账号页面仍待完善。
- **景点发现**：本地目录、高德搜索、按兴趣推荐及按需网络补充；支持必游、可选和固定活动。
- **AI 行程规划**：AI 提出按天行程，高德核实地点与交通，程序排程、校验并对异常日期进行有限修复。
- **地图与调整**：按日期展示活动及相邻路线，支持编辑、锁定、移动和指定范围重排。
- **方案确认**：草稿与正式方案分离，修订检查防止旧任务结果覆盖新修改。
- **详细攻略**：确认行程后主动生成，按天处理和保存，复用有效内容并补生成失败日期。
- **基础后台**：地点与资料维护、来源与复核信息、账号及反馈管理。

## 当前架构与处理流程

```text
旅行需求、指定地点与固定活动
              ↓
AI 提出初步行程
              ↓
高德地点核实 → 相邻交通查询 → 程序按天排程
              ↓
独立约束与体验检查
              ↓
必要事实按需补查，异常日期最多两轮 AI 定向修复并复验
              ↓
有效草稿 / 待核实或局部重排预览 / 失败报告
              ↓
用户编辑、核实并明确确认正式方案
              ↓
按需生成详细攻略，按天保存与重试
```

主流程由 [autonomous.py](backend/app/agents/autonomous.py) 和 [旅行接口](backend/app/api/trips.py) 实现。当前由 AI 自主提出地点后核验，不以本地候选池作为生成前提，也不在失败时用纯规则行程自动替代 AI 结果。AI 输出仍受固定、锁定、时间和交通等程序检查约束。

景点推荐是独立入口：前端分阶段获取数据库、高德及网络结果；优先使用本地与地图检索，兴趣覆盖不足时按需 Tavily 补充，必要时由 AI 从证据中提取名称，再验证地点身份。推荐结果不会自动加入旅行。

### 资料、版本与任务边界

- **本地向量 RAG 已退出主流程**：生成、推荐和攻略无需下载 Embedding 模型或建立向量索引。结构化资料及 SQL 查询继续使用，旧向量模块和表保留兼容用途。
- **检索不等于核实**：地点匹配、网页摘录和 AI 介绍不能自动证明旅行当天开放或允许入场。必要事实不足时显示待核实状态；用户明确确认风险后可保存仍带待核实状态的正式方案，确认不等于平台完成事实认证，硬性冲突不能靠风险确认绕过。
- **草稿与正式方案分离**：生成或重排不自动覆盖正式方案；当前不提供完整历史版本恢复。
- **应用内异步执行**：任务状态保存至 PostgreSQL，前端查询进度。当前单 API 进程最多同时运行两个任务，运行及等待合计最多 12 个；启动时将遗留执行状态标为中断，不自动续跑。实验中的独立 Worker 不是业务系统默认架构。

## 技术栈

| 层次 | 当前实现 |
| --- | --- |
| 前端 | Vue 3、TypeScript、Ant Design Vue、Vite |
| 后端 | Python 3.12、FastAPI、Pydantic、SQLAlchemy、Alembic |
| 数据库 | PostgreSQL 16；pgvector 镜像与扩展兼容历史表结构 |
| 外部服务 | 高德地图 JS / Web 服务、百炼兼容模型接口、Tavily 按需检索 |
| 部署 | Docker Compose、Nginx；也支持本机前后端开发 |
| 验证 | Pytest、响应回放、隔离数据库测试、前端类型检查与构建、PoC 脚本 |

## 项目结构

```text
backend/
  app/agents/          自主规划、攻略及兼容算法
  app/api/             账号、旅行、地点与任务接口
  app/services/        约束、交通、推荐、攻略任务及日志
  app/integrations/    高德与模型适配器
  app/models/          数据模型
  alembic/             数据库迁移
  tests/               后端测试与回归样本
frontend/src/          Vue 页面、地图组件与客户端状态
data/                  上海、成都初始景点与资料
scripts/               资料导入、管理员设置与运行检查
experiments/           三项 PoC 的脚本、协议与验证记录
docx/                  项目规划、需求、设计与实现报告
deploy/                Nginx 与 HTTPS 配置
RUN.md                 Windows / PowerShell 本机开发指南
```

## 快速启动：Docker Compose

需要 Docker 与 Docker Compose，以下命令在项目根目录执行。已有环境使用迁移升级，无需清空数据库。

### 1. 配置环境

PowerShell：

```powershell
if (-not (Test-Path -LiteralPath '.env')) {
    Copy-Item -LiteralPath '.env.example' -Destination '.env'
}
```

编辑根目录 `.env`，按 [配置模板](.env.example) 填写：

| 配置 | 用途 |
| --- | --- |
| `POSTGRES_PASSWORD` | 必填；已有数据卷须使用原数据库密码 |
| `AMAP_JS_KEY`、`AMAP_JS_SECURITY_CODE` | 浏览器地图 |
| `AMAP_WEB_SERVICE_KEY` | 地点核实、搜索及交通查询 |
| `DASHSCOPE_API_KEY` | AI 行程、修复与攻略 |
| `DASHSCOPE_BASE_URL`、`DASHSCOPE_MODEL` | 可选；留空使用适配器默认值 |
| `TAVILY_API_KEY`、`TRIPWISE_WEB_HOSTS` | 按需网络补充与允许读取的来源域名 |
| `TRIPWISE_DEBUG_TRACE` | 默认关闭；开启后保存生成调试记录 |

基础页面不要求全部外部配置，完整规划与地图功能需要对应密钥。网络补充未配置或失败时，不能视为已完成在线检索。调用、token、费用与超时配置见模板及 [运行指南](RUN.md)。真实 `.env` 不纳入版本控制。

### 2. 构建并启动

```powershell
docker compose -f compose.yaml up -d --build --wait
```

启动 PostgreSQL、API 和 Web。API 容器启动时自动执行数据库迁移，不会自动导入景点。

### 3. 首次导入基础资料

```powershell
docker compose -f compose.yaml exec -T api python scripts/import_knowledge.py data/chengdu-catalog.json
docker compose -f compose.yaml exec -T api python scripts/import_knowledge.py data/shanghai-catalog.json
```

初始目录包含成都 8 个、上海 9 个地点，为本地发现与参考资料提供起点，不是生成目的地的白名单。其他目的地的效果取决于模型、地图和可用证据。已有环境无需日常重复导入，主流程无需建立向量索引。

### 4. 访问与维护

- 网站：[http://127.0.0.1:8080](http://127.0.0.1:8080)
- 健康检查：[http://127.0.0.1:8080/api/health](http://127.0.0.1:8080/api/health)

```powershell
docker compose -f compose.yaml ps
docker compose -f compose.yaml logs --tail 100 api
docker compose -f compose.yaml stop
```

`stop` 保留数据库卷。修改代码后重新构建对应镜像。正式 HTTPS 部署还需准备证书、域名和 `compose.prod.yaml` 配置；默认启动仅绑定本机 8080 端口。

## 本机开发

Windows 开发方式为 **Docker 仅运行数据库，本机 Uvicorn + Vite**，需要 Python 3.12、Node.js 22 和 npm。依赖安装、数据库迁移、首次导入及排错见 [RUN.md](RUN.md)，其中示例绝对路径请替换为实际项目目录。

完成首次安装后，在三个终端分别运行：

```powershell
# 终端一：项目根目录，启动数据库
docker compose -f compose.yaml -f compose.dev.yaml up -d --wait db
```

```powershell
# 终端二：项目根目录，启动后端
$env:TRIPWISE_DB_HOST = '127.0.0.1'
.\.venv-validation\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8000
```

```powershell
# 终端三：项目根目录，启动前端
Set-Location frontend
npm.cmd run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

访问 [http://127.0.0.1:5173](http://127.0.0.1:5173)，Vite 代理后端请求至 8000 端口。接口文档为 [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)。此方式无需同时启动容器中的 API 和 Web。本机 Uvicorn 不自动迁移数据库，首次运行或有新迁移时须先按 RUN.md 执行迁移。

## 测试与日志

安装 `backend/requirements-dev.txt` 后，在项目根目录执行针对性测试：

```powershell
$env:PYTHONPATH = (Join-Path (Get-Location).Path 'backend')
.\.venv-validation\Scripts\python.exe -m pytest backend/tests/test_autonomous_flow.py backend/tests/test_confirmed_daily_guides.py -q
.\.venv-validation\Scripts\python.exe -m pytest experiments/test_experiments.py -q
```

前端类型检查与构建在 `frontend/` 执行 `npm.cmd run build`。数据库接口测试需要独立、可丢弃的 `TRIPWISE_TEST_DATABASE_URL`，不使用业务数据库。测试分组及旧功能兼容说明见 [RUN.md](RUN.md)。Mock 测试与构建通过不能替代真实地图、模型和浏览器流程验收。

开启 `TRIPWISE_DEBUG_TRACE=true` 并重启后端后，记录写入 `logs/generation/<时间_任务ID>/events.jsonl`。日志、备份和实验输出默认被 Git 忽略；分享前检查内容并脱敏。详见 [生成日志说明](docx/Design/行程生成调试日志.md)。

## PoC 实验

| 实验 | 对比内容 |
| --- | --- |
| PoC-01：行程生成 | AI 一次生成、候选范围内规划、AI 自主规划后核验修复 |
| PoC-02：景点推荐 | 本地与高德关键词检索、AI 直接推荐、混合检索与按需联网 |
| PoC-03：任务执行 | 同步请求、应用内异步、独立 Worker；包含 Redis/Celery 与 PostgreSQL 队列实验实现，具体运行组以协议及结果为准 |

入口、控制变量、正式运行命令、匿名评分与结果汇总见 [实验指南](experiments/README.md)。PoC-01/02 默认离线 `MOCK_SMOKE`，仅显式 `--live` 调用真实服务；PoC-03 使用独立实验服务。离线检查、小规模试跑和正式实测分别报告，不将实验基线等同于业务系统实现。课程汇总见第三阶段报告，数据应核对对应原始结果和协议版本。

## 文档导航

| 内容 | 文档 |
| --- | --- |
| 项目规划 | [中文](docx/0/TripWise.md) · [English](docx/0/TripWise_EN.md) |
| 精简项目规划 | [中文](docx/0/TripWise_Simple.md) · [English](docx/0/TripWise_Simple_EN.md) |
| 需求规格 | [中文](docx/SRS/TripWise_SRS.md) · [English](docx/SRS/TripWise_SRS_EN.md) |
| 第二阶段设计基线及修订 | [中文](docx/Design/TripWise_Design.md) · [English](docx/Design/TripWise_Design_EN.md) |
| 第三阶段实现与评估报告 | [中文](docx/Implementation/Report_CH.md) · [English](docx/Implementation/Report_EN.md) |
| AI 自主规划重构 | [流程、模块与兼容边界](docx/Design/Current_Architecture.md) |
| 文档版本与实验结果 | [文档索引](docx/README.md) · [PoC 结果索引](experiments/RESULTS.md) |
| 运行与资料维护 | [RUN.md](RUN.md) · [初始资料说明](data/README.md) |
| PoC | [实验指南](experiments/README.md) · [兼容性记录](experiments/COMPATIBILITY-20261220.md) |

## 当前限制与后续方向

- 地点、路线、开放及预约信息依赖第三方服务和资料质量，未核实信息需要提示与人工核对。
- 长行程、复杂兴趣、同名地点、交通时段及编辑后的攻略有效性仍需持续验收，不能保证所有行程都可执行。
- 应用内任务不具备独立 Worker 的资源隔离与自动续跑能力，单主机 Compose 不提供高可用。
- 仍需完善真实性能分位数、移动端体验、备份恢复及生产部署验证。
- 机票、酒店和门票购买、费用预算管理、多人协作、攻略公开分享及复杂全局最优路线不在当前核心范围内。

