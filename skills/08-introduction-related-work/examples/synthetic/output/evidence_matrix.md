# 论断—证据矩阵

类型仅区分文献事实、作者判断、本文方法/结果和待补证据；摘录匹配不等于语义支持已由机器证明。

| claim_id | 章节 | 类型 | 具体论断 | 引文键 | 来源定位与摘录 | 支持说明 |
|---|---|---|---|---|---|---|
| C-BG1 | background | literature_fact | 合成文献甲只在单条件数据上评价路由方法 | synth-a-2022 | materials/literature.md#source-synth-a-2022: 本合成工作研究单条件路由，仅报告单条件数据上的评价，未评价跨条件场景。 | 摘录明确限定单条件数据上的评价。 |
| C-RW1 | related_work | literature_fact | 合成文献甲将评价限定在单条件数据，未报告跨条件场景 | synth-a-2022 | materials/literature.md#source-synth-a-2022: 本合成工作研究单条件路由，仅报告单条件数据上的评价，未评价跨条件场景。 | 原文同时给出单条件评价和未评价跨条件场景。 |
| C-RW2 | related_work | literature_fact | 合成文献乙虽然使用多条件输入，但其评价仍未覆盖跨条件场景 | synth-b-2023 | materials/literature.md#source-synth-b-2023: 本合成工作使用多条件输入，但实验仅评价同一条件内的数据，未评价跨条件场景。 | 原文说明多条件输入与同条件内评价，并明确未评价跨条件场景。 |
| C-RW3 | related_work | author_judgment | [作者判断] 路线甲与路线乙的共同评价边界是均未覆盖跨条件场景，二者不能据此推断实际跨条件性能 | synth-a-2022; synth-b-2023 |  | 这是对 C-RW1 与 C-RW2 的并置判断，不是文献原句。 |
| C-GAP1 | gap | author_judgment | [作者判断] 上述评价范围共同留下跨条件评价这一待验证问题；本合成示例只检验该场景，不主张解决其他路由问题 | synth-a-2022; synth-b-2023 |  | 空白推导仅覆盖评价场景，不外推到实际性能。 |
| C-CON1 | contributions | own_method | 本合成稿实现双条件路由模块，其结构由图1给出 |  | materials/own-paper.md#method: 本合成稿实现双条件路由模块，其结构由图1给出。 | 本文方法段和图1给出相同模块。 |
| C-CON2 | contributions | own_result | 在合成数据上，表1记录双条件方法的误差为0.30，单条件基线为0.40 |  | materials/own-paper.md#table-1: 表1：在人工构造数据上，双条件方法的误差为0.30，单条件基线为0.40。 | 表1原文包含相同条件下的两个数值。 |
