# 来源与实验隔离

代码复用自本机 `D:/Project/TripWise-PoC/poc03`，2026-12-20 导入。
保留 A（请求内执行）、B（应用内异步）、C（Celery/Redis）、D（PostgreSQL 队列）的实现。
此次需求优先比较 A/B/D；C 可选。

本副本 Compose 名称为 `tripwise-poc03-sad`，端口为 8201–8204，具有独立数据卷。
不会覆盖原工程文件，也不会启动、停止原 `tripwise-poc03` 或业务 `sad` 容器。
SQLite smoke 使用本副本启动的子进程，运行前检查端口空闲。

主要本地修改：端口隔离；smoke 拒绝占用端口；性能脚本校验参数并提前记录环境。
导入时未复制原工程的性能及恢复结果。本副本后续独立运行的正式批次见 [结果索引](../RESULTS.md)，不能把来源工程的结果当作本副本测量。

独立故障实验：`recovery.py` 会 kill 本副本的容器，然后恢复；只在本目录启动的独立实验服务上执行。
性能脚本可通过 `POC_PORT_BASE` 改变客户端端口，但必须同步匹配 Compose 映射；故障脚本 `recovery.py` 只允许默认基数 8200，非默认值会被拒绝。
禁止将 recovery 指向原服务或业务系统。它会重启共享实验 PostgreSQL，故障组不得并行运行。

限制：B 的 pending 任务可在重启后重新入队，running 标记 interrupted；这比当前 TripWise 的统一中断策略更强。
所以 B 是同类架构的实验实现，不是对当前业务代码恢复行为的直接验证。
D 使用租约、心跳、原子领取与 fenced write；不能据此宣称外部 API exactly-once。
架构复杂度采用组件数、配置项、恢复机制和人工说明记录，不使用预设胜者的加权总分。
