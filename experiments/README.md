# TripWise 三项 PoC

从项目根目录执行，路径按本机位置调整。正式结果和报告编号映射见 [结果索引](RESULTS.md)，下文 A/B/C/D 使用脚本编号。脚本复用现有后端，不修改业务代码或业务数据库。
当前协议版本为3，已统一校园地点验证、排除条件和交通评价口径。后续修复配置变化仍需按源码哈希区分批次；正式数据与限制见 [结果索引](RESULTS.md)。
PoC-01/02 默认是 **MOCK_SMOKE 离线验证**：地点、坐标、交通与 AI 响应含模拟数据，token 留空，不是效果或性能实验。
只有显式加 `--live` 才调用真实百炼、高德、Tavily；读取现有 `.env`，不需要把密钥放进命令行。

## 1. 环境与入口

以下命令使用项目根目录的 `.venv-validation`。没有环境时，按 [RUN.md](../RUN.md)创建 Python 3.12 虚拟环境，再安装 `backend/requirements-dev.txt`。PoC-01/02 默认使用目录快照和模拟接口，不需要启动业务数据库；只有 `experiments.snapshot` 导出实际资料时需要数据库连接，LIVE 模式需要相应外部密钥。

```powershell
.\.venv-validation\Scripts\python.exe -m pytest experiments/test_experiments.py -q
.\.venv-validation\Scripts\python.exe -m experiments.recommendation
.\.venv-validation\Scripts\python.exe -m experiments.planning
```

每次运行生成 `output/poc/poc01-时间-PID` 或 `poc02-时间-PID`。
逐次保存 JSON 原始输出/API 证据、results.csv、需求、基础资料和 manifest.json。
manifest 包含源码哈希、Git 修订及 dirty 标记、模型、预算、随机种子；不保存密钥。
统计的 API 次数为实际发出的 HTTP 请求次数，包括失败请求；不是高层函数调用或保守预算。
缺 usage 时 token 留空，完整性字段为 false；模拟数据不编造 token。
按需推荐提取支持生产调用传入的 timeout，同时继续使用同一个任务预算，不绕过调用/token限制。
输出目录被项目 .gitignore 忽略；提交实验材料时需单独打包所选结果目录。

## 2. PoC-01：AI 行程生成架构

| 方案 | 实现 |
|---|---|
| A | 使用生产 PLAN_PROMPT，AI 一次输出 ProposedPlan；不在生成阶段验证或修复 |
| B | 固定本地资料 + 高德/按需网络推荐构建最多 30 个候选，再限制 AI 选点，复用程序验证排程；与 C 使用相同定向修复轮数，默认最多两轮 |
| C | 复用 generate_autonomous：AI 自主规划、地点核实、相邻交通、排程、最多两轮修复与一次按缺口补查 |

B 是受控重建的候选优先基线，**不是历史版本的复现**。B 保留最多一次结构修复，定向修复同样受候选池范围限制。B/C 均继承 `TRIPWISE_AI_REPAIR_ROUNDS`（默认 2）；只有 C 启用规划期间按缺口补查，其他流程保持原有设置。
此前关闭 B 定向修复的结果属于旧配置。修改后应新建完整实验批次，不能使用 `--resume-from` 混入旧配置样本；旧结果保留供对照。
A/C 初始采用同一生产提示，B 在其后增加候选范围约束。A 不设资料、修复步骤，是端到端架构对比；无法把差异归因于某一个因素。
所有方法使用相同 TaskModel/模型及基础 token/call 上限，B 前置推荐调用也计入预算。
C 中高德封装使用实验内存记录，不调用业务写库；不等于对完整 HTTP 生成接口的验收。

预实验（真实调用，6 份结果）：

```powershell
.\.venv-validation\Scripts\python.exe -m experiments.planning --live --cases T1 T3 --repeats 1
```

正式实验（36 份结果）：

```powershell
.\.venv-validation\Scripts\python.exe -m experiments.planning --live --repeats 3
```

T1 成都3天历史文化/轻松；T2 成都5天城市漫步/适中；T3 成都7天茶与美食、大学、历史文化/紧凑；T4 上海3天城市建筑、自然风光/适中。
默认旅行首日 2027-04-05，可通过 `--first-date` 固定其他日期。
实验顺序在每个需求/重复块中随机，种子默认 20261220。各 trial 使用新模型预算、新高德缓存和新推荐缓存；同一 trial 内允许复用，所有方法不共享上一 trial 的缓存。

三种结果都经过同一独立 evaluator，重新核实地点、交通和约束，**不修复结果**。
generation_seconds 包含方案自身执行成本；evaluation_seconds 与 evaluation_* 调用额外报告。
不应把 A 的事后评价成本算成其生成成本，也不应从 C 生成时间中扣除验证。
未知交通不按零计；无开放证据标为 unverified；executable 只对完全通过验证的非空行程为 true。
basic_constraints_pass 表示已知基本约束通过且全部地点匹配，不代表当天开放可进入。
独立评价对A/B/C统一采用当前原型的交通方式策略：允许的备选方式、近距离步行优先及用户行动限制；不只查询默认公交。
该策略的评价调用仍单独统计，不回写或修复原始行程。当前四组需求不涉及已取消的人数、预算、住宿和抵离时间设置。
interest_coverage_proxy 是规则代理指标，需人工补评，不作为真实兴趣覆盖答案。
blind_itineraries.json 与 human_ratings.csv 提供匿名行程评价；blind_mapping.private.json 不交给评价者。
兴趣/节奏按1–5分评分：1明显不符、3基本满足、5非常符合；不可展示的行程留空，另报告失败数，不把空白计零分。

默认基础资料使用仓库 seed catalog。需要 PostgreSQL 快照时，先用只读导出：

```powershell
.\.venv-validation\Scripts\python.exe -m experiments.snapshot
.\.venv-validation\Scripts\python.exe -m experiments.planning --live --snapshot output/poc/places_snapshot.json --cases T1
```

可选 `--evidence 文件.json` 导入实验前独立收集的开放事实，三方案及评价器共用同一快照。
格式为数组，每项包含 city/name/source(HTTPS)/checked_at/valid_from/valid_to/verified(true)/version/facts。
facts 使用现有 Facts Schema（hours 的键为周一0至周日6，时间为分钟，closed_dates、booking_required 等）。
人工必须核对来源、适用日期和身份；该开关不是自动官方认证。不得将 AI 猜测或普通搜索摘要标为 verified。
缺少证据时 fully executable 可能全部为零，应重点解释已知约束通过率和待核实数，不能据此宣称生产可执行率。

## 3. PoC-02：个性化推荐

| 方案 | 实现 |
|---|---|
| A | 当前推荐服务 phase=map：本地结构化快照与关键词高德检索；不使用网页或 AI |
| B | AI 直接给出最多10个地点，再高德核实身份 |
| C | 当前推荐服务 phase=all：按兴趣覆盖缺口联网，必要时一次 AI 提取 |

三组共用质量、景区归并和热门景点去重规则；B 不以关键词相关度过滤 AI 推荐，相关性由人工判断。
三组也共用当前原型的显式排除规则。校园关键词搜索支持高德 poi_types 类型限制，离线适配器执行相同参数约定。
AI基线B在明确校园需求时，采用高校类型搜索与完整校区名称身份匹配，不再用通用旅游类别把高校全部排除。
名称匹配仅去除括号符号与空白，保留校区内容；同名多POI不擅自选第一项。校园入校/预约限制仍须另行核实。
单项匹配失败与异常记录在原始JSON的output.verification中，便于区分无地点、歧义与后续公共筛选。
先运行 T1、T4、T8 检查普通、校园、体验类需求，然后固定代码运行正式 8×3×3=72 次。

```powershell
.\.venv-validation\Scripts\python.exe -m experiments.recommendation --live --cases T1 T4 T8
.\.venv-validation\Scripts\python.exe -m experiments.recommendation --live --repeats 3 --limit 10
```

同样可传 `--snapshot`，默认成都，可传 `--city 上海`。C 可能完全不调用 AI，这是实际结果，不补造调用。
valid_places 为通过统一 POI/质量筛选的数量；no_result 包含失败造成的空结果，同时报告 status，避免混淆无推荐与服务失败。

人工评分文件 human_ratings.csv 已去掉方法名称、运行顺序和机器兴趣判断。两人先独立评分，再讨论：

- relevant：1 符合至少一项正向兴趣，0 不符合，空白为无法判断。
- excluded：1 明确违反排除要求，0 没有发现，空白为无法判断。
- covered_interests：逐项填实际满足的兴趣，不能仅抄模型推荐理由。
- evidence：记录支持相关性或排除判断的资料。
- final_relevant：讨论后的最终判断。没有证据时保持空白，不能补为0。

blind_mapping.private.json 是揭盲映射，不交给评价者。每方案同时报告返回数量、已评分数量、未知数、相关率和排除违反数。
相关率=判为相关数量/有明确相关性判断数量，并披露未评分比例；兴趣覆盖率需依据逐项人工标签计算。

## 4. PoC-03：任务执行

复用原 `D:/Project/TripWise-PoC/poc03`，来源与隔离说明见 [PROVENANCE.md](task_execution/PROVENANCE.md)。
本副本新建 Compose 项目 tripwise-poc03-sad，端口8201/8202/8204，与原工程810x和业务8080隔离。

```powershell
Set-Location experiments/task_execution
docker compose up -d --build postgres api-a api-b api-d worker-d
Set-Location ../..
.\.venv-validation\Scripts\python.exe experiments/task_execution/benchmark.py --modes a b d --levels 1 5 10 --rounds 1 --duration 2 --output output/poc/poc03-postgres-quick
```

正式运行，20秒、五种负载、三轮（通常数十分钟）：

```powershell
.\.venv-validation\Scripts\python.exe experiments/task_execution/benchmark.py --modes a b d --levels 1 5 10 20 50 --rounds 3 --duration 20 --output output/poc/poc03-formal
```

故障试跑（会强制终止并重启独立实验容器；不要与性能实验并发）：

```powershell
.\.venv-validation\Scripts\python.exe experiments/task_execution/recovery.py --modes a b d --faults api worker --tasks 8 --duration 6 --timeout 60 --output output/poc/poc03-postgres-recovery
```

正式故障实验可将 duration 改20，增加 `--faults api worker stack`，用不同输出目录重复三轮。
测试恢复的只是在 API/Worker 故障下对模拟任务的处理；不证明外部付费 API 不重复调用。
B 对 Pending 自动重排、Running 标记中断，比当前业务实现更强，应明确是同类架构基线。
SQLite smoke 另见 [tests/smoke.py](task_execution/tests/smoke.py)，仅用于本地功能和 fencing 检查，不与 PostgreSQL 结果混用。`--modes a b d` 是本说明实际启动的组；脚本不带该参数时默认包括 C，需要另行启动 Redis、api-c 和 worker-c。故障实验固定使用本副本的默认 820x 端口，不支持通过 `POC_PORT_BASE` 改为其他端口。

资源占用不以完成后的单次截图作为峰值；如需比较，逐组采样 docker stats。
停止本副本服务且保留数据卷：在 experiments/task_execution 目录执行 `docker compose stop`。

## 5. 汇总与报告

```powershell
.\.venv-validation\Scripts\python.exe -m experiments.summarize output/poc/实际poc01或poc02目录
```

生成 summary.csv，保留所有尝试的分母，显示每列有效样本数、均值、中位数与范围。
失败行不静默丢弃；token 缺失不当作0。PoC-03 自带 performance_summary.csv 与 recovery_summary.csv。
若PoC-01因账户欠费中断，可在充值后使用 `--resume-from 原结果目录`，脚本仅重试原始响应明确为Arrearage及缺失样本。
先附加 `--dry-run` 检查选择；不加该参数才真实调用。其他invalid/unverified或正常生成失败保留。
续跑恢复原输入、轮数、基础资料及证据，校验原型依赖和预算未变；新目录合并保留样本与重试结果，原目录不修改。
新目录的resume.json记录原批次和补跑样本；报告中说明账户欠费中断及补跑，不把欠费误记为规划策略失败。
同一案例三次重复适合探索性比较，不能据此声称统计显著或普遍最优。
报告顺序：研究问题 → 对比方案 → 环境/指标 → 实际结果 → 局限 → 保留/修改/后续演进决策。
本机已存在正式 LIVE 批次，见 [结果索引](RESULTS.md)。新环境若尚未真实运行，应写作“实验准备完成、待实测”，不把历史数字当作本机新测量结果，也不填预期胜者。
原型或评价协议改变后应重新生成正式样本；旧结果保留作历史记录，按 manifest 的源码哈希和 protocol_revision 区分，不跨版本直接合并。
