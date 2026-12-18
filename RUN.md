# TripWise 本地运行指南

TripWise 可以浏览成都、上海的景点，收藏喜欢的地方，并生成可编辑的旅行行程和 AI 攻略。

## 1. 准备环境

Windows 用户安装并启动 [Docker Desktop（Windows 安装说明）](https://docs.docker.com/desktop/setup/install/windows-install/)，使用 WSL 2 和 Linux 容器。Docker 会运行前端、后端和 PostgreSQL，因此本机可以只装 Docker。用 VS Code 打开项目后，在 PowerShell 终端进入含有 `compose.yaml` 的目录。首次构建需要联网下载安装镜像和依赖。

## 2. 第一次填写配置

在终端逐行运行：

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
```

在记事本里把值写在对应的等号后面，按 Ctrl+S 保存。

| 配置项 | 填什么 | 用途 |
| --- | --- | --- |
| `POSTGRES_PASSWORD` | 自己设一个数据库密码 | **必填。** 第一次初始化数据库时使用 |
| `AMAP_JS_KEY` | 高德「Web 端（JS API）」Key | 显示网页地图 |
| `AMAP_JS_SECURITY_CODE` | 与 JS Key 配套的安全密钥 | 和 JS Key 一起填写 |
| `AMAP_WEB_SERVICE_KEY` | 高德「Web 服务」Key | 搜索景点、定位、查询交通路线 |
| `DASHSCOPE_API_KEY` | 阿里云百炼 API Key | AI 推荐、行程规划和攻略 |
| `DASHSCOPE_MODEL`、`DASHSCOPE_BASE_URL` | 百炼账号可用的模型名与兼容接口地址 | 项目默认使用中国内地兼容接口和 `qwen4-35b-a3b`。如果你的账号或地域配置不同，按百炼控制台填写 |
| `TAVILY_API_KEY`、`TRIPWISE_WEB_HOSTS` | Tavily API Key 和用英文逗号分隔的允许访问的站点主机名 | 选填，用于补充网页资料 |

只看本地景点和管理旅行时，可以先填数据库密码。要完整体验地图和 AI 规划，再补齐高德和百炼配置。其他项目保留模板值即可。本地用 HTTP，`COOKIE_SECURE` 保持 `false`。把自己的密钥留在本机 `.env`。

申请说明见 [高德 JS API](https://lbs.amap.com/api/javascript-api-v2/prerequisites)、[高德 Web 服务](https://lbs.amap.com/api/webservice/summary) 和 [阿里云百炼 API Key](https://help.aliyun.com/zh/model-studio/get-api-key/)。

启用网络资料检索时，从 [Tavily 控制台](https://app.tavily.com/) 获取自己的 API Key，填入 `TAVILY_API_KEY`。模板中的 `TRIPWISE_WEB_HOSTS` 已提供一组参考站点，可按需要补充其他景点官网的主机名。系统在行程规划和攻略生成时自动检索网页资料，并与本地知识库结果合并。网页资料保留来源和检索时间，开放与预约信息仍需要核实。

## 3. 首次启动并导入景点

```powershell
docker compose up -d --build --wait
docker compose exec -T api python scripts/import_knowledge.py data/shanghai-catalog.json
docker compose exec -T api python scripts/import_knowledge.py data/chengdu-catalog.json
```

打开 [TripWise](http://localhost:8080)。先通过「发现景点」确认能看到景点，再去「我的旅行」创建旅行。初始资料包含游览参考，开放时间和预约以景点最新公告为准。

### 可选：启用本地资料语义检索

使用默认的 `.model-cache` 目录时，在同一终端执行以下命令。首次下载模型需要联网。如果在 `.env` 里自定义了 `MODEL_CACHE`，把第二行的路径改为那里填写的本机目录。

```powershell
New-Item -ItemType Directory -Force .model-cache | Out-Null
$modelPath = (Resolve-Path .model-cache).Path
docker compose run --rm --no-deps -v "${modelPath}:/model-download" -e MODEL_CACHE=/model-download api python scripts/import_knowledge.py --download-model
docker compose exec -T api python scripts/import_knowledge.py data/shanghai-catalog.json --index
docker compose exec -T api python scripts/import_knowledge.py data/chengdu-catalog.json --index
```

## 4. 以后每天怎么开和关

打开 Docker Desktop，在项目目录启动：

```powershell
docker compose up -d --no-build --pull never --wait
```

用完后停止：

```powershell
docker compose stop
```

已保存的行程、攻略和收藏会留在数据库卷里。日常关闭用 `stop`，`docker compose down -v` 会连数据库卷一起删除。

修改 `.env` 后重新运行启动命令，Compose 会应用变更。修改前后端代码后，用首次启动的构建命令更新镜像。景点目录有新增时，重新运行对应的导入命令即可。

如果第一次构建提示镜像下载超时，先检查 Docker Desktop 的网络或代理设置，再重试构建。可用 `docker compose ps` 查看服务状态，用 `docker compose logs --tail 50 api` 查看后端报错。

正式版使用 `frontend/`、`backend/` 和 `data/`。旧原型已移出项目，初始景点目录随正式版提供。更多信息见 [景点资料格式](data/README.md)。


## 行程生成优化版本升级

更新后执行 docker compose up -d --build --wait，API 启动时自动执行 0002_place_details 迁移，为地点增加原始 POI 与旅游知识详情。沿用现有 API Key，无需重新导入历史数据。未配置 Tavily 时使用本地数据降级。最多两轮定向补充，首末日可用时间、住宿和每日主题已接入页面。测试命令、接口和限制见 [行程生成优化说明](./docx/Design/行程生成优化.md)。已有行程需重新生成后应用新流程。
