# 旅游资料

`chengdu-catalog.json` 提供成都的初始景点、建议停留时长和游览资料。`shanghai-catalog.json` 提供上海的初始景点、建议停留时长和游览资料。

文件为数组，每项包含 `place` 及 `documents`。地点需要稳定 ID、城市、名称、分类和建议停留分钟数。每份资料包含标题、正文、来源、版本和核实状态。同一景点和来源的更正须使用递增版本。

核实的动态资料需要可审查的 HTTPS 来源、适用期起止日期及人工核对。结构化字段如下。

- `facts.hours` 以字符串 `0` 至 `6` 表示周一至周日。值为开放时段数组，字段 `start`、`end` 和可选 `last_entry` 使用午夜起算的分钟。空数组表示该星期几闭馆。缺少星期字段表示未知。
- `facts.closed_dates` 保存适用期内的具体临时闭馆日期。
- `facts.booking_required` 是布尔值或空值；`facts.booking_note` 保存预约说明。
- `facts.tags` 保存兴趣标签。

