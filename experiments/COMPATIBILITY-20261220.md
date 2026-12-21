# 原型更新后的PoC兼容性核对（协议版本2）

## 检查依据

对比第一次试跑保存的源码哈希与当前文件，原型中发生变化的模块有：
agents/autonomous.py、api/trips.py、integrations/providers.py、schemas/__init__.py、
services/constraints.py、services/recommendations.py、services/trips.py。
基线：output/poc/poc01-20261220T072237-23692/manifest.json。
当前应用的 main.py 任务并发与重启中断处理没有相对该基线变化。

## 必须调整

1. **校园类型搜索参数**：Amap.search 新增 keyword-only poi_types；推荐服务对校园需求传入“高等院校”。
   旧 MockMap 不接受该参数，完整离线试跑中T4/T5的A/C共4次失败，而旧5项测试仍通过。
   已让MockMap接受并执行校园类型过滤，增加校园分支测试。
2. **排除条件一致性**：原型rank_results新增exclusions，A/C自动使用，但AI推荐基线B原来没有传入。
   已为B传入同一excluded_terms(request)，避免仅B缺少公共过滤造成不公平比较。
3. **独立交通评价**：原型会对短距离优先尝试步行，并考虑备选方式和行动限制。
   旧评价器只请求trip.mode，可能用公交绕行时间错误判定步行可达方案交通不足。
   已对三组统一使用与当前原型一致的方式顺序；保留独立查询、时间和调用统计，结果不回写生成方案。
4. **按需AI提取兼容性（顺带修正原有潜在问题）**：推荐服务在提取时传timeout=12，生产TaskModel.invoke不接受该关键字。
   新增仅供实验的ExperimentTaskModel，转交timeout并继续使用同一个generation/guide预算。
   不修改原型代码；通过强制进入网络资料提取分支的测试核实该适配。
5. **初步提示与留档**：纯AI方案每日时间窗与生产保持相同HH:MM格式；manifest增加protocol_revision=2。

## 自动继承或无需修改

- PoC-01 B/C继续调用当前generate_autonomous，自动继承新版排程、实际容量/优先级/verified_routes修复上下文及失败处理。
- 当前四组输入不设置人数、预算、住宿或抵离边界。新版Schema自动排除这些历史字段，增加测试保证提示不继续带入。
- PoC-03是独立的任务架构实验，本次原型任务机制未改；保留原脚本，不重新启动Docker或重复故障测试。
- 不能因当前长行程模拟结果从failed变为unverified而宣称真实AI质量提升；模拟AI不是质量实验。

## 修正后验证

- `python -m pytest experiments/test_experiments.py -q`：**10 passed**。
- PoC-02：8类需求×3方案=24次离线试跑，**全部completed**，允许正常空推荐。
  证据：output/poc/poc02-20261220T073925-53184/。
- PoC-01：4类需求×3方案=12次离线试跑；10次unverified、1次invalid、1次generation_failed，**无evaluation_failed**。
  长行程模拟输入含重复地点，记录真实检查结果，不强制改成成功。
  证据：output/poc/poc01-20261220T073928-46124/。
- 无真实百炼/高德/Tavily调用，无业务数据库写入，无业务代码修改。

正式实验应在固定本次原型与协议后重新执行。旧结果保留，按源码哈希及协议版本分开，不直接合并成同一组统计。
`VALIDATION.md`记录的是首次试跑及PoC-03证据，其5项测试数字是当时记录；本次兼容性检查以本页为准。
