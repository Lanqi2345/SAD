# 2026-12-20 初步验证记录

## 已完成

- `python -m pytest experiments/test_experiments.py -q`：5项通过。覆盖统一评价、未知事实、不可执行判定、AI推荐相关性边界、失败统计分母。
- PoC-01：4需求×3方案各1次离线试跑；长行程模拟数据包含重复地点，记录 invalid / generation_failed，未伪装全部成功。
- PoC-02：8需求×3方案各1次离线试跑，24次均完成，包含空推荐；已生成匿名人工评分文件。
- PoC-03 SQLite smoke：真实本地HTTP子进程；A/B正常负载、进程终止恢复、回滚、ID去重和fenced write检查通过。
- PoC-03 PostgreSQL试跑：新独立Docker项目，A/B/D，每任务2秒，负载1/5/10，1轮，共48个测量任务，全部成功；预热不计入48个。
- PoC-03故障试跑：每场景8任务、每任务6秒、观察超时60秒，A/B/D的API故障及D的Worker故障完成，errors.json为空。

## PostgreSQL正常负载示例（10个并发提交）

|方案|提交响应P95|平均服务端完成时间|成功数|
|---|---:|---:|---:|
|A 请求内执行|4473.304 ms|3271.230 ms|10/10|
|B 应用内异步|122.411 ms|3317.082 ms|10/10|
|D PostgreSQL独立Worker|102.116 ms|3325.678 ms|10/10|

该次观察中异步更快返回，但任务完成时间接近。仅2秒模拟任务、单轮，不能外推正式AI生成表现或宣称D稳定优于B。

## 故障观察

|方案与故障|提交获确认|最终成功|明确中断/失败|重试次数>1|
|---|---:|---:|---:|---:|
|A API终止|0/8|0/8|8/8|0|
|B API终止|8/8|3/8|5/8|0|
|D API终止|8/8|8/8|0/8|0|
|D Worker终止|8/8|8/8|0/8|5|

A请求尚未响应时终止，8个任务均未获得成功提交响应，不能据此称“8个已确认任务丢失”。
B的5个运行中任务中断，3个待执行任务完成；D Worker重启后有5个任务被再次领取。
领取次数增加不等于产生重复业务结果，更不能保证外部API无重复开销。
故障发生前的running/pending比例见原始CSV；不同组达到故障条件的时刻不同。
记录建立与调度间故障注入后，A/B保留pending，D事务回滚无记录；重复ID测试最终仅一次正常执行。

## 证据位置

- PoC-01：`output/poc/poc01-*` 中 manifest 标明 MOCK_SMOKE；以最新一次为准。
- PoC-02：`output/poc/poc02-*` 中 manifest 标明 MOCK_SMOKE；以最新一次为准。
- PostgreSQL性能：`output/poc/poc03-postgres-quick/`。
- PostgreSQL恢复：`output/poc/poc03-postgres-recovery/`。
- SQLite smoke：`experiments/task_execution/results/local_smoke/`。

源码、配置及协议位于 experiments；输出目录不自动加入Git。原独立PoC工程及业务服务未改动。
未执行百炼/高德/Tavily真实调用，未进行36份真实行程与72次真实推荐的正式实验。
未执行20秒任务、1/5/10/20/50负载三轮正式实验，未执行stack整体故障；人工兴趣评分待完成。
该记录是功能与小规模实测证据，不能作为三个PoC的最终架构结论。
