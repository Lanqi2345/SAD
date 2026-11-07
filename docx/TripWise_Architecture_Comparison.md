# TripWise 架构图版本对照

原版与简化版分别保存，设计报告正文仍引用原版。本对照页供选择，不改变系统的功能范围或关键约束。

| 视图 | 原版重点 | 简化版重点 |
| --- | --- | --- |
| 逻辑架构 | 入口、具体服务、适配器及较完整的依赖 | 六组核心职责，省略类名和次要依赖 |
| 技术架构 | 角色、技术依赖、详细通信与职责 | 前端、后端、数据库和外部服务的主要技术 |
| 部署架构 | 多层节点、密钥注入、详细网络与持久化 | 单主机、Web 入口、API、数据库与主要连接 |

简化版适合整体介绍；原版适合解释实现细节。两版不重复在每个框中标注 Component 或 Container，元素类别由图标题、边界和图例说明。


## 逻辑架构

| 原版 | 简化版 |
| --- | --- |
| ![逻辑架构原版](./assets/tripwise-c4-component.png) | ![逻辑架构简化版](./assets/tripwise-c4-component-simple.png) |

[原版 PNG](./assets/tripwise-c4-component.png) · [原版 SVG](./assets/tripwise-c4-component.svg) · [简化版 PNG](./assets/tripwise-c4-component-simple.png) · [简化版 SVG](./assets/tripwise-c4-component-simple.svg)


## 技术架构

| 原版 | 简化版 |
| --- | --- |
| ![技术架构原版](./assets/tripwise-c4-container.png) | ![技术架构简化版](./assets/tripwise-c4-container-simple.png) |

[原版 PNG](./assets/tripwise-c4-container.png) · [原版 SVG](./assets/tripwise-c4-container.svg) · [简化版 PNG](./assets/tripwise-c4-container-simple.png) · [简化版 SVG](./assets/tripwise-c4-container-simple.svg)


## 部署架构

| 原版 | 简化版 |
| --- | --- |
| ![部署架构原版](./assets/tripwise-c4-deployment.png) | ![部署架构简化版](./assets/tripwise-c4-deployment-simple.png) |

[原版 PNG](./assets/tripwise-c4-deployment.png) · [原版 SVG](./assets/tripwise-c4-deployment.svg) · [简化版 PNG](./assets/tripwise-c4-deployment-simple.png) · [简化版 SVG](./assets/tripwise-c4-deployment-simple.svg)


## 简化范围说明

- 逻辑图的“外部服务集成”仅将地图和模型适配器分组，不引入新的部署服务。
- 图中连线表达主要依赖，不代表生成、校验和保存的执行先后；具体次序仍以设计报告时序图为准。
- 前端地图展示调用在简化技术图与部署图中省略，其实际接口和受限凭据机制保持不变。
- 部署图的密钥、备份与隔离细节改为图下注释；API 与数据库不直接发布公网端口。
- 交通、开放时间、候选白名单、锁定及正式确认规则未因简化而放宽。
